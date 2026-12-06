"""Regressions for the team's recorded freeze-beat decision."""
from copy import deepcopy
import unittest

import island
import island_engine
from test_island import fixture, private_fixture, NAMES


def late_conversation(mode, people=("Villain", "Loyalist")):
    state = private_fixture(mode=mode)
    state["clock"] = state["settings"]["beats"] - 2
    convo = island.start(state, *people)
    return state, convo


def finish_actions(state):
    if not island.is_freeze_beat(state):
        for person in state["players"]:
            if person not in state["_island"]["actions"]:
                island.stay(state, person)


def two_lines(state, convo):
    for _ in range(2):
        island.conversation_line(state, convo, island.next_speaker(convo), "A private line.", NAMES)


class WrapUpTests(unittest.TestCase):
    def setUp(self):
        # These pin the beat mechanics with the old two-lines-per-hour pacing, which the code
        # still supports. Live games use island.LINES_PER_BEAT = 4 (see OneHourChatTests).
        old = island.LINES_PER_BEAT
        island.LINES_PER_BEAT = 2
        self.addCleanup(setattr, island, "LINES_PER_BEAT", old)

    def test_penultimate_start_finishes_four_lines_at_the_deadline(self):
        for mode in ("quick", "standard"):
            with self.subTest(mode=mode):
                state, convo = late_conversation(mode)
                two_lines(state, convo)
                self.assertEqual(convo["lines_left"], 2)
                finish_actions(state)
                island.advance_beat(state)
                self.assertTrue(island.is_freeze_beat(state))
                self.assertEqual(state["_island"]["actions"], [])
                two_lines(state, convo)
                self.assertEqual(state["convos"], [])
                self.assertEqual(len(state["private_log"][0]["lines"]), 4)
                self.assertEqual(len(state["dialogue_log"]), 4)
                island.advance_beat(state)
                self.assertEqual(state["clock"], state["settings"]["beats"])
                self.assertFalse(any(row["kind"] == "time_up" for row in state["action_notices"]))
                self.assertNotIn("A private line.", "\n".join(state["transcript"]))

    def test_freeze_rejects_every_direct_action_without_mutation(self):
        for mode in ("quick", "standard"):
            state, convo = late_conversation(mode, ("You", "Villain"))
            two_lines(state, convo)
            finish_actions(state)
            island.advance_beat(state)
            callbacks = [lambda: island.stay(state, "You"),
                         lambda: island.submit_action(state, "You", {"kind": "move", "room": "Kitchen"}, NAMES),
                         lambda: island.move(state, "You", "Kitchen"),
                         lambda: island.leave(state, "You"),
                         lambda: island.start(state, "Charmer", "Observer"),
                         lambda: island.room_line(state, "You", "New speech.", NAMES)]
            for callback in callbacks:
                before = deepcopy(state)
                with self.assertRaisesRegex(ValueError, "freeze beat"):
                    callback()
                self.assertEqual(state, before)
            self.assertEqual(island.action_options(state, "You"),
                             {"stay": False, "move_to": [], "start_with": [], "leave": False, "speak": False})

    def test_both_ai_and_human_dialogue_obey_two_line_limit(self):
        for people in (("Villain", "Loyalist"), ("You", "Villain"), ("Villain", "You")):
            state, convo = late_conversation("quick", people)
            island.conversation_line(state, convo, people[0], "First.", NAMES)
            finish_actions(state)
            with self.assertRaisesRegex(ValueError, "two lines"):
                island.advance_beat(state)
            with self.assertRaisesRegex(ValueError, "alternate"):
                island.conversation_line(state, convo, people[0], "Wrong speaker.", NAMES)
            island.conversation_line(state, convo, people[1], "Second.", NAMES)
            before = deepcopy(state)
            with self.assertRaisesRegex(ValueError, "two lines"):
                island.conversation_line(state, convo, people[0], "Too early.", NAMES)
            self.assertEqual(state, before)
            island.advance_beat(state)
            two_lines(state, convo)
            self.assertEqual(len(convo["lines"]), 4)

    def test_scheduler_never_requests_final_beat_actions(self):
        for mode in ("quick", "standard"):
            state = fixture(mode=mode)
            action_clocks = []
            for _ in range(100):
                request = island.next_request(state)
                if request["kind"] == "action":
                    action_clocks.append(state["clock"])
                    island.submit_action(state, request["actor"], {"kind": "stay"}, NAMES)
                elif request["kind"] == "reflection":
                    island.submit_reflection(state, request["actor"], {"opinions": {}, "note": "My memory."})
                else:
                    self.assertEqual(request["kind"], "done")
                    break
            else:
                self.fail("Scheduler did not finish.")
            beats = state["settings"]["beats"]
            self.assertEqual(len(action_clocks), len(state["players"]) * (beats - 1))
            self.assertEqual(max(action_clocks), beats - 2)
            self.assertEqual(state["clock"], beats)
            self.assertEqual(len(state["opinion_history"]), 1)

    def test_freeze_scheduler_only_requests_remaining_lines_then_reflection(self):
        state, convo = late_conversation("standard")
        two_lines(state, convo)
        finish_actions(state)
        island.advance_beat(state)
        for actor in ("Villain", "Loyalist"):
            self.assertEqual(island.next_request(state), {"kind": "line", "actor": actor, "convo_id": convo["id"]})
            island.submit_line(state, actor, "Finishing.", NAMES)
        self.assertEqual(island.next_request(state)["kind"], "reflection")
        self.assertEqual(state["clock"], state["settings"]["beats"])

    def test_human_can_reply_in_freeze_without_receiving_an_action_prompt(self):
        state, convo = late_conversation("quick", ("Villain", "You"))
        two_lines(state, convo)
        finish_actions(state)
        island.advance_beat(state)
        services = {"names": NAMES, "team_private_visibility": "participants",
                    "island_line": lambda *args: "Final AI line."}
        state["_island"]["quota_policy"] = "starter"
        island_engine.advance(state, services, None, False)
        self.assertEqual(state["events"][-1], "Selena: Final AI line.")
        island_engine.advance(state, services, None, False)
        self.assertEqual(state["waiting_for"], "island_line")
        self.assertEqual(len(convo["lines"]), 3)
        island_engine.advance(state, services, "My final reply.", True)
        self.assertEqual(len(convo["lines"]), 4)
        self.assertIsNone(state["waiting_for"])
        self.assertEqual(state["convos"], [])

    def test_all_simultaneous_conversations_finish_before_reflections(self):
        state = private_fixture()
        state["clock"] = state["settings"]["beats"] - 2
        convos = [island.start(state, "You", "Charmer"),
                  island.start(state, "Villain", "Loyalist"),
                  island.start(state, "Observer", "Chaos Agent")]
        for convo in convos:
            two_lines(state, convo)
        finish_actions(state)
        island.advance_beat(state)
        for convo in convos:
            for _ in range(2):
                request = island.next_request(state)
                self.assertEqual(request["convo_id"], convo["id"])
                island.submit_line(state, request["actor"], "Final exchange.", NAMES)
        self.assertEqual(island.next_request(state)["kind"], "reflection")
        self.assertEqual(len(state["private_log"]), 3)
        self.assertTrue(all(len(convo["lines"]) == 4 for convo in state["private_log"]))

    def test_fire_pit_still_allows_public_speech_before_freeze(self):
        state = fixture()
        self.assertEqual(island.action_options(state, "Villain")["start_with"], [])
        self.assertTrue(island.action_options(state, "Villain")["speak"])
        island.room_line(state, "Villain", "Public speech.", NAMES)
        self.assertIn("Selena: Public speech.", state["transcript"])
        self.assertTrue(all("Selena: Public speech." in state["_heard"][actor] for actor in state["players"]))


class OneHourChatTests(unittest.TestCase):
    """Sunday playtest: a private chat split over two hours felt cut off ("only one line with
    Zayn"). Live games now play all four lines in the hour the chat starts."""

    def test_live_pacing_is_four_lines_an_hour(self):
        self.assertEqual(island.LINES_PER_BEAT, 4)

    def test_whole_chat_happens_in_one_hour_and_the_hour_can_end(self):
        for people in (("Villain", "Loyalist"), ("You", "Villain")):
            state = private_fixture(mode="standard")
            convo = island.start(state, *people)
            clock = state["clock"]
            finish_actions(state)
            for _ in range(4):
                island.conversation_line(state, convo, island.next_speaker(convo), "A private line.", NAMES)
            self.assertEqual(state["convos"], [])  # finished and archived
            self.assertEqual(len(state["private_log"][-1]["lines"]), 4)
            island.advance_beat(state)
            self.assertEqual(state["clock"], clock + 1)

    def test_scheduler_asks_for_all_four_lines_before_the_next_hour(self):
        state = private_fixture(mode="standard")
        convo = island.start(state, "Villain", "Loyalist")
        finish_actions(state)
        state["_island"].update(stage="lines", line_ids=[convo["id"]], line_index=0)  # actions done
        requests = []
        while True:
            request = island.next_request(state)
            if request["kind"] != "line":
                break
            requests.append(request["actor"])
            island.conversation_line(state, convo, request["actor"], "Line.", NAMES)
        self.assertEqual(requests, ["Villain", "Loyalist", "Villain", "Loyalist"])
        self.assertEqual(state["clock"], 1)

    def test_last_call_has_no_chat_left_over(self):
        state, convo = late_conversation("quick")
        finish_actions(state)
        for _ in range(4):
            island.conversation_line(state, convo, island.next_speaker(convo), "A private line.", NAMES)
        island.advance_beat(state)
        self.assertTrue(island.is_freeze_beat(state))
        self.assertEqual(state["convos"], [])
