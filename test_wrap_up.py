"""Island Time through the game bridge (island_engine.advance), the path the app uses.

The human is asked for exactly three kinds of input: a turn, an answer to a late invitation,
and messages (or PASS / END). The last hour is announced once and is a normal hour, and every
conversation is finished before the end-of-Island-Time reflections.
"""
import unittest

import island
import island_engine
import show_words
import test_engine
import test_island
from test_island import NAMES


def bridge(state, adapters, respond, limit=400):
    """Drive Island Time through the bridge; respond(waiting_for, state) answers the human."""
    asked = []
    value, provided = None, False
    for _ in range(limit):
        island_engine.advance(state, adapters, value, provided)
        assert not state.get("blocked_reason"), state["blocked_reason"]
        if state["phase"] != "island_hour":
            return asked
        kind = state.get("waiting_for")
        if kind:
            asked.append((state["clock"], kind))
            value, provided = respond(kind, state), True
        else:
            value, provided = None, False
    raise AssertionError("Island Time never ended.")


def setup(mode="quick", ai_action=None):
    state = test_island.fixture(mode)
    state.update(phase="island_hour", events=[], dialogue_log=[])
    adapters = test_engine.full_island_services()
    adapters["names"] = dict(NAMES)
    adapters["island_action"] = ai_action or (lambda actor, view: {"kind": "stay"})
    adapters["island_offscreen"] = lambda convo, shared: [  # a hidden chat, in the engine's speaking order
        {"speaker": who, "text": "Hidden line."} for who in convo["slots"][convo["slot_index"]:]]
    adapters["decode_island_offscreen"] = lambda value: value
    return state, adapters


class BridgeTests(unittest.TestCase):
    def test_a_late_invitation_asks_the_human_to_answer_then_to_talk(self):
        state, adapters = setup(ai_action=lambda actor, view: (
            {"kind": "start", "target": "You"} if view["clock"] == 0 and actor == "Villain" else {"kind": "stay"}))
        test_island.place(state, Hammocks=["You", "Villain"])
        test_island.order(state, "You", "Villain")
        replies = iter(["My first message.", "My second message."])
        def respond(kind, state):
            if kind == "island_action":
                return {"kind": "stay"}
            if kind == "island_answer":
                return True
            return next(replies)
        asked = bridge(state, adapters, respond)
        hour_zero = [kind for clock, kind in asked if clock == 0]
        self.assertEqual(hour_zero, ["island_action", "island_answer", "island_line", "island_line"])
        chat = state["private_log"][0]
        self.assertEqual(chat["people"], ["Villain", "You"])
        self.assertEqual(chat["lines"], ["Selena: Visible test line.", "You: My first message.",
                                         "Selena: Visible test line.", "You: My second message."])
        self.assertEqual(state["convos_left"]["You"], 1)  # saying yes never uses your own invitation
        self.assertIn("You: My first message.", state["events"])  # the human saw the chat as it happened

    def test_passing_and_walking_out_through_the_bridge(self):
        state, adapters = setup(ai_action=lambda actor, view: (
            {"kind": "start", "target": "You"} if view["clock"] == 0 and actor == "Villain" else {"kind": "stay"}))
        test_island.place(state, Hammocks=["You", "Villain"])
        test_island.order(state, "Villain", "You")
        replies = iter([island.PASS, island.END])
        def respond(kind, state):
            if kind == "island_action":
                return {"kind": "stay"}  # Stay in conversation
            return next(replies) if kind == "island_line" else True
        bridge(state, adapters, respond)
        chat = state["private_log"][0]
        self.assertEqual(chat["lines"], ["Selena: Visible test line.", "Selena: Visible test line."])
        self.assertEqual(chat["sent"], {"Villain": 2, "You": 0})
        self.assertTrue(any(n["kind"] == "leave" and n["people"][0] == "You" for n in state["action_notices"]))

    def test_the_last_hour_is_announced_once_and_the_human_still_takes_a_turn(self):
        for mode, last in (("quick", 3), ("standard", 5)):
            state, adapters = setup(mode)
            asked = bridge(state, adapters, lambda kind, state: {"kind": "stay"} if kind == "island_action" else "Hello.")
            calls = [line for line in state["transcript"] if any(text in line for text in show_words.CAESAR_LINES["last_call"])]
            self.assertEqual(len(calls), 1, mode)
            self.assertIn((last, "island_action"), asked)
            self.assertEqual(state["clock"], last + 1)
            final_talk = [row for row in state["dialogue_log"] if row["clock"] == last and row["scope"] == "room"]
            self.assertTrue(final_talk, mode)  # the Fire Pit still talks in the final hour
            self.assertIn((last, "island_line"), asked)  # and the human can speak in it

    def test_every_conversation_is_finished_before_the_reflections(self):
        state, adapters = setup("standard", ai_action=lambda actor, view: (
            {"kind": "start", "target": view["action_options"]["start_with"][0]}
            if view["action_options"]["start_with"] else {"kind": "stay"}))
        test_island.place(state, Hammocks=["Villain", "Loyalist", "Observer", "Chaos Agent"], Fire_Pit=["You", "Charmer"])
        reflected = []
        original = adapters["island_reflect"]
        def reflect(actor, view):
            reflected.append((actor, list(state["convos"])))
            return original(actor, view)
        adapters["island_reflect"] = reflect
        bridge(state, adapters, lambda kind, state: {"kind": "stay"} if kind == "island_action" else "Hi.")
        self.assertTrue(reflected)
        self.assertTrue(all(convos == [] for _, convos in reflected))
        self.assertTrue(state["private_log"])
        self.assertTrue(all(len(c["lines"]) == 4 for c in state["private_log"]))
        self.assertEqual(state["phase"], "confessionals")


if __name__ == "__main__":
    unittest.main(verbosity=2)


class HiddenChatsLineByLineTests(unittest.TestCase):
    """With the game's own hooks (no batch writer), a chat the human can't hear is written one line at
    a time, and each speaker gets their own memory only, the same as in a chat the human is in."""

    def test_each_hidden_speaker_gets_only_their_own_memory(self):
        import adapters as real_adapters
        self.assertIsNone(real_adapters.island_hooks()["island_offscreen"])
        state, adapters = setup(ai_action=lambda actor, view: (
            {"kind": "start", "target": "Loyalist"} if view["clock"] == 0 and actor == "Villain" else {"kind": "stay"}))
        adapters["island_offscreen"] = None
        adapters["decode_island_offscreen"] = None
        test_island.place(state, Beach=["Villain", "Loyalist"], Hammocks=["You"])
        test_island.order(state, "Villain", "Loyalist", "You")
        state["_heard"]["Villain"].append("Abel: A secret only Selena heard.")
        calls = []
        def line(actor, convo, view):
            calls.append((actor, list(view["memory"]["heard"])))
            return f"{actor} line {len(calls)}."
        adapters["island_line"] = line
        bridge(state, adapters, lambda kind, s: {"kind": "stay"} if kind == "island_action" else island.PASS)
        hidden = [(actor, heard) for actor, heard in calls if actor in ("Villain", "Loyalist")]
        self.assertEqual([actor for actor, _ in hidden][:4], ["Villain", "Loyalist", "Villain", "Loyalist"])
        self.assertTrue(any("A secret only Selena heard." in h for actor, heard in hidden if actor == "Villain" for h in heard))
        self.assertFalse(any("A secret only Selena heard." in h for actor, heard in hidden if actor == "Loyalist" for h in heard))
        self.assertFalse(any("line" in e and "Villain" in e for e in state["events"]))  # the human still never sees it


class MemoryReachTests(unittest.TestCase):
    def test_memory_keeps_everything_you_were_part_of(self):
        import agents
        heard = [f"Abel: Line number {i}." for i in range(80)]
        text = agents.memory_text(heard, [])
        self.assertIn("Line number 0.", text)
        self.assertIn("Line number 79.", text)
        self.assertNotIn("most recent part", text)

    def test_the_fire_pit_remembers_earlier_rounds_for_those_who_were_there(self):
        state = test_island.fixture()
        state.update(round=2, clock=1)
        state["dialogue_log"] = [
            {"room": "Fire Pit", "scope": "room", "round": 1, "clock": 2, "speaker": "Charmer", "text": "Round one talk.",
             "listeners": ["Charmer", "Villain"]},
            {"room": "Fire Pit", "scope": "room", "round": 2, "clock": 0, "speaker": "Loyalist", "text": "Earlier today.",
             "listeners": ["Loyalist", "You"]},
            {"room": "Beach", "scope": "private", "round": 1, "clock": 1, "speaker": "Charmer", "text": "Private.",
             "listeners": ["Charmer", "Villain"]}]
        fire = {"kind": "group", "room": "Fire Pit", "people": ["Villain", "You"]}
        rows = island.earlier_room_talk(state, fire)
        self.assertEqual([(r["text"], r["heard_by"]) for r in rows],
                         [("Round one talk.", ["Villain"]), ("Earlier today.", ["You"])])
