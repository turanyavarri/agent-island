"""Offline tests for the agreed rules and explicit, unconfirmed policy options."""

from copy import deepcopy
import unittest

import game
import island


NAMES = {"Charmer": "Abel", "Villain": "Selena", "Loyalist": "Dylan",
         "Observer": "Zayn", "Chaos Agent": "Hailey"}


def fixture(mode="standard", visibility="participants", quota="both"):
    state = game.new_game()
    state.update(round=1, pairs=[("You", "Charmer"), ("Villain", "Loyalist"),
                                 ("Observer", "Chaos Agent")])
    island.prepare(state, mode, private_visibility=visibility, quota_policy=quota)
    return state


def next_beat(state):
    if not island.is_freeze_beat(state):
        for person in state["players"]:
            if person not in state["_island"]["actions"]:
                island.stay(state, person)
    island.advance_beat(state)


def private_fixture(**kwargs):
    """Place the test roster in a private room without consuming tested budgets."""
    state = fixture(**kwargs)
    state["rooms"]["Beach"] = state["rooms"]["Fire Pit"]
    state["rooms"]["Fire Pit"] = []
    return state


def beach_conversation(visibility="participants"):
    state = fixture(visibility=visibility)
    for name in ("You", "Villain", "Loyalist"):
        island.move(state, name, "Beach")
    next_beat(state)
    convo = island.start(state, "Villain", "Loyalist")
    return state, convo


class IslandTests(unittest.TestCase):
    def setUp(self):
        # These pin the beat mechanics with the old two-lines-per-hour pacing, which the code
        # still supports. Live games use island.LINES_PER_BEAT = 4 (see OneHourChatTests).
        old = island.LINES_PER_BEAT
        island.LINES_PER_BEAT = 2
        self.addCleanup(setattr, island, "LINES_PER_BEAT", old)

    def test_eliminated_human_does_not_break_later_conversations(self):
        state = fixture()
        state["players"] = [name for name in state["players"] if name not in ("You", "Charmer")]
        state["pairs"] = state["pairs"][1:]
        island.prepare(state, "standard", private_visibility="participants", quota_policy="both")
        state["rooms"]["Beach"] = state["rooms"]["Fire Pit"]
        state["rooms"]["Fire Pit"] = []
        convo = island.start(state, "Villain", "Loyalist")
        self.assertFalse(convo["visible_to_player"])
        from island_engine import _show_line
        state["events"] = []
        _show_line(state, "Selena: Still playing.", "Fire Pit")
        self.assertEqual(state["events"], ["Selena: Still playing."])

    def test_final_week_lengths_and_clock(self):
        for mode, beats, end in (("quick", 4, "4 pm"), ("standard", 6, "6 pm")):
            state = fixture(mode)
            self.assertEqual(island.clock_text(state), "12 pm")
            for _ in range(beats):
                next_beat(state)
            self.assertEqual(island.clock_text(state), end)
            with self.assertRaises(ValueError):
                island.stay(state, "You")
        with self.assertRaises(ValueError):
            fixture("long")

    def test_all_four_rooms_and_partner_opinions(self):
        state = fixture()
        self.assertEqual(tuple(state["rooms"]), island.ROOMS)
        self.assertCountEqual(state["rooms"]["Fire Pit"], state["players"])  # shuffled order
        self.assertEqual(state["opinions"]["Charmer"]["You"], 2)
        self.assertEqual(state["opinions"]["Charmer"]["Villain"], 0)
        self.assertNotIn("You", state["opinions"])

    def test_one_action_per_person_per_beat(self):
        state = fixture()
        island.stay(state, "You")
        before = deepcopy(state)
        with self.assertRaises(ValueError):
            island.move(state, "You", "Beach")
        self.assertEqual(state, before)

    def test_move_limits_and_invalid_destination(self):
        state = fixture("quick")
        island.move(state, "You", "Beach")
        self.assertEqual(island.room_of(state, "You"), "Beach")
        self.assertEqual(state["moves_left"]["You"], 0)
        next_beat(state)
        for destination in ("Kitchen", "Not a room"):
            with self.assertRaises(ValueError):
                island.move(state, "You", destination)

    def test_unresolved_quota_is_not_guessed(self):
        state = private_fixture(quota=None)
        before = deepcopy(state)
        with self.assertRaises(island.MissingAgreement):
            island.start(state, "You", "Villain")
        self.assertEqual(state, before)

    def test_explicit_quota_variants(self):
        for policy, expected in (("both", 1), ("starter", 2)):
            state = private_fixture(quota=policy)
            island.start(state, "You", "Villain")
            self.assertEqual(state["convos_left"]["You"], 1)
            self.assertEqual(state["convos_left"]["Villain"], expected)
            self.assertEqual(state["opinions"]["Villain"]["You"], 1)

    def test_busy_people_cannot_start_another_conversation(self):
        state = private_fixture()
        island.start(state, "You", "Villain")
        with self.assertRaises(ValueError):
            island.start(state, "Observer", "Villain")

    def test_strict_alternation_and_human_immediate_reply(self):
        state = private_fixture()
        convo = island.start(state, "You", "Villain")
        island.conversation_line(state, convo, "You", "Hello.", NAMES)
        self.assertEqual(island.next_speaker(convo), "Villain")
        with self.assertRaises(ValueError):
            island.conversation_line(state, convo, "You", "Again.", NAMES)
        island.conversation_line(state, convo, "Villain", "Hello back.", NAMES)
        with self.assertRaises(ValueError):
            island.conversation_line(state, convo, "You", "Too soon.", NAMES)
        next_beat(state)
        island.conversation_line(state, convo, "You", "Second line.", NAMES)
        island.conversation_line(state, convo, "Villain", "Second reply.", NAMES)
        self.assertNotIn(convo, state["convos"])
        self.assertEqual(len(convo["lines"]), 4)

    def test_cooldown_covers_next_beat_and_same_pair_cannot_repeat(self):
        state = private_fixture()
        convo = island.start(state, "You", "Villain")
        for turn in range(2):
            island.conversation_line(state, convo, "You", "Human line.", NAMES)
            island.conversation_line(state, convo, "Villain", "AI line.", NAMES)
            next_beat(state)
        self.assertEqual(state["cooldown"]["You"], 1)
        with self.assertRaises(ValueError):
            island.start(state, "You", "Observer")
        next_beat(state)
        self.assertEqual(state["cooldown"]["You"], 0)
        with self.assertRaises(ValueError):
            island.start(state, "You", "Villain")
        island.start(state, "You", "Observer")

    def test_leaving_keeps_room_and_nudges_partner(self):
        state = private_fixture()
        convo = island.start(state, "Villain", "Loyalist")
        island.leave(state, "Loyalist")
        self.assertEqual(island.room_of(state, "Loyalist"), "Beach")
        self.assertNotIn(convo, state["convos"])
        self.assertEqual(state["opinions"]["Villain"]["Loyalist"], 1)

    def test_moving_ends_conversation(self):
        state = private_fixture()
        island.start(state, "Villain", "Loyalist")
        island.move(state, "Loyalist", "Kitchen")
        self.assertEqual(state["convos"], [])
        self.assertEqual(state["opinions"]["Villain"]["Loyalist"], 1)

    def test_unresolved_visibility_does_not_write_or_leak(self):
        state, convo = beach_conversation(None)
        before = deepcopy(state)
        with self.assertRaises(island.MissingAgreement):
            island.conversation_line(state, convo, "Villain", "SECRET", NAMES)
        self.assertEqual(state, before)
        self.assertEqual(island.agent_view(state, "You")["convos"], [])

    def test_participants_only_privacy(self):
        state, convo = beach_conversation()
        island.conversation_line(state, convo, "Villain", "SECRET", NAMES)
        self.assertNotIn("Selena: SECRET", state["transcript"])
        self.assertNotIn("Selena: SECRET", island.agent_view(state, "You")["transcript"])
        self.assertIn("Selena: SECRET", island.agent_view(state, "Loyalist")["transcript"])
        self.assertFalse(convo["visible_to_player"])

    def test_legacy_room_setting_cannot_enable_eavesdropping(self):
        state, convo = beach_conversation("room")
        island.conversation_line(state, convo, "Villain", "ROOM-SECRET", NAMES)
        self.assertNotIn("Selena: ROOM-SECRET", island.agent_view(state, "You")["transcript"])
        self.assertNotIn("Selena: ROOM-SECRET", island.agent_view(state, "Observer")["transcript"])
        self.assertFalse(convo["visible_to_player"])

    def test_fire_pit_speech_only_heard_by_present_people(self):
        state = fixture()
        island.move(state, "You", "Beach")
        island.room_line(state, "Charmer", "PUBLIC-AT-FIRE-PIT", NAMES)
        self.assertIn("Abel: PUBLIC-AT-FIRE-PIT", state["transcript"])
        self.assertNotIn("Abel: PUBLIC-AT-FIRE-PIT", island.agent_view(state, "You")["transcript"])
        with self.assertRaises(ValueError):
            island.room_line(state, "You", "Invalid room speech.", NAMES)

    def test_fire_pit_one_to_one_is_rejected_without_mutation(self):
        state = fixture()
        self.assertEqual(island.action_options(state, "Villain")["start_with"], [])
        before = deepcopy(state)
        with self.assertRaisesRegex(ValueError, "private rooms"):
            island.start(state, "Villain", "Loyalist")
        self.assertEqual(state, before)

    def test_agent_view_contains_only_own_private_data_and_is_a_copy(self):
        state = fixture()
        state["notes"] = {"Villain": ["OWN"], "Observer": ["OTHER"]}
        state["confessionals"] = {"Villain": "OWN-CONFESSION", "Observer": "OTHER-CONFESSION"}
        view = island.agent_view(state, "Villain")
        self.assertEqual(set(view["opinions"]), {"Villain"})
        self.assertEqual(view["notes"], {"Villain": ["OWN"]})
        self.assertEqual(view["confessionals"], {"Villain": "OWN-CONFESSION"})
        view["notes"]["Villain"].append("MUTATION")
        self.assertEqual(state["notes"]["Villain"], ["OWN"])

    def test_beats_require_actions_and_conversation_lines(self):
        state = private_fixture()
        with self.assertRaises(ValueError):
            island.advance_beat(state)
        convo = island.start(state, "Villain", "Loyalist")
        for name in state["players"]:
            if name not in state["_island"]["actions"]:
                island.stay(state, name)
        with self.assertRaises(ValueError):
            island.advance_beat(state)
        island.conversation_line(state, convo, "Villain", "A line.", NAMES)
        with self.assertRaises(ValueError):
            island.advance_beat(state)
        island.conversation_line(state, convo, "Loyalist", "A reply.", NAMES)
        island.advance_beat(state)
        self.assertEqual(state["clock"], 1)

    def test_opinions_clamp_and_valid_reflection_is_limited(self):
        state = fixture("quick")
        island.nudge(state, "Villain", "You", 100, "test")
        self.assertEqual(state["opinions"]["Villain"]["You"], 5)
        island.nudge(state, "Villain", "You", -100, "test")
        self.assertEqual(state["opinions"]["Villain"]["You"], -5)
        for _ in range(4):
            next_beat(state)
        island.apply_reflection(state, "Villain", {"opinions": {"You": 99}, "note": "Remember this."})
        self.assertEqual(state["opinions"]["Villain"]["You"], -3)
        self.assertEqual(state["notes"]["Villain"], ["Remember this."])
        with self.assertRaises(ValueError):
            island.apply_reflection(state, "Villain", {"opinions": {}, "note": "Again."})

    def test_bad_reflection_is_atomic(self):
        state = fixture("quick")
        for _ in range(4):
            next_beat(state)
        before = deepcopy(state)
        for result in ({"opinions": {"You": True}, "note": "Bad."},
                       {"opinions": {"Nobody": 1}, "note": "Bad."},
                       {"opinions": {"You": 1}, "note": ""}, "not JSON"):
            with self.assertRaises(ValueError):
                island.apply_reflection(state, "Villain", result)
            self.assertEqual(state, before)

    def test_snapshot_is_independent_and_cannot_duplicate_round(self):
        state = fixture("quick")
        for _ in range(4):
            next_beat(state)
        island.snapshot_opinions(state)
        original = state["opinion_history"][0]["opinions"]["Villain"]["You"]
        island.nudge(state, "Villain", "You", 1, "test")
        self.assertEqual(state["opinion_history"][0]["opinions"]["Villain"]["You"], original)
        with self.assertRaises(ValueError):
            island.snapshot_opinions(state)

    def test_private_conversations_are_archived_at_hour_end(self):
        state, convo = beach_conversation()
        while state["clock"] < state["settings"]["beats"]:
            if convo in state["convos"]:
                for _ in range(2):
                    speaker = island.next_speaker(convo)
                    island.conversation_line(state, convo, speaker, "PRIVATE-LINE", NAMES)
            next_beat(state)
        self.assertEqual(state["convos"], [])
        self.assertEqual(len(state["private_log"]), 1)
        self.assertNotIn("PRIVATE-LINE", "\n".join(state["transcript"]))

    def test_line_context_is_short_and_does_not_include_other_private_history(self):
        state = private_fixture()
        state["notes"]["Villain"] = ["Old note.", "Recent one.", "Recent two."]
        state["_heard"]["Villain"].extend(["Old private exchange."] * 20)
        convo = island.start(state, "Villain", "Loyalist")
        island.conversation_line(state, convo, "Villain", "Current conversation.", NAMES)
        view = island.dialogue_view(state, "Loyalist", convo)
        self.assertEqual(view["transcript"], ["Selena: Current conversation."])
        own_view = island.dialogue_view(state, "Villain", convo)
        self.assertEqual(own_view["notes"]["Villain"], ["Recent one.", "Recent two."])


if __name__ == "__main__":
    unittest.main(verbosity=2)