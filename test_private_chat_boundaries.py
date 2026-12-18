"""Private words reach the pair only, including old room-wide settings and wrong callers."""
from copy import deepcopy
import unittest

import game
import island
import round_flow
import test_engine
import test_island


class PrivateChatBoundaryTests(unittest.TestCase):
    def test_legacy_room_setting_does_not_leak_to_same_room_observer(self):
        state, convo = test_island.beach_conversation("room")
        island.conversation_line(state, convo, "Villain", "UNIQUE-PRIVATE-SECRET", test_island.NAMES)
        for actor in state["players"]:
            view = island.agent_view(state, actor)
            if actor in convo["people"]:
                self.assertIn("UNIQUE-PRIVATE-SECRET", repr(view["transcript"]))
            else:
                self.assertNotIn("UNIQUE-PRIVATE-SECRET", repr(view))
        self.assertCountEqual(state["dialogue_log"][-1]["listeners"], convo["people"])
        self.assertNotIn("UNIQUE-PRIVATE-SECRET", repr(state["transcript"]))
        self.assertFalse(island._visible(state, convo, "You"))

    def test_wrong_actor_cannot_request_another_pairs_dialogue(self):
        state, convo = test_island.beach_conversation()
        island.conversation_line(state, convo, "Villain", "PAIR-ONLY-SECRET", test_island.NAMES)
        before = deepcopy(state)
        with self.assertRaisesRegex(ValueError, "authorized listeners"):
            island.dialogue_view(state, "You", convo)
        self.assertEqual(state, before)
        allowed = island.dialogue_view(state, "Loyalist", convo)
        self.assertIn("PAIR-ONLY-SECRET", repr(allowed["transcript"]))
        self.assertNotIn("PAIR-ONLY-SECRET", repr(island.dialogue_view(state, "You")))

    def test_partner_chat_ignores_a_mistaken_global_audience(self):
        for kind in ("partner", "vote_huddle"):
            state = game.new_game()
            convo = {"people": ["Villain", "Loyalist"], "kind":kind, "id":1, "lines":[]}
            round_flow.chat_line(state, convo, "Villain", "PRIVATE-PARTNER-WORDS",
                                test_engine.services(), state["cast"][:])
            self.assertCountEqual(convo["listeners"], convo["people"])
            self.assertNotIn("PRIVATE-PARTNER-WORDS", repr(state["events"]))
            self.assertNotIn("PRIVATE-PARTNER-WORDS", repr(state["transcript"]))
            for actor in state["cast"]:
                if actor not in convo["people"]:
                    self.assertNotIn("PRIVATE-PARTNER-WORDS", repr(state.get("_heard", {}).get(actor, [])))

    def test_nonparticipant_cannot_speak_in_private_partner_chat(self):
        state = game.new_game()
        before = deepcopy(state)
        convo = {"people": ["Villain", "Loyalist"], "kind":"partner", "id":1, "lines":[]}
        with self.assertRaises(ValueError):
            round_flow.chat_line(state, convo, "Charmer", "UNAUTHORIZED", test_engine.services(), state["cast"])
        self.assertEqual(state, before)
        self.assertEqual(convo["lines"], [])

    def test_fire_pit_is_still_public_only_to_people_present(self):
        state = test_island.place(test_island.fixture(), Fire_Pit=["You", "Villain", "Charmer"])
        test_island.order(state, "You")
        test_island.turn(state, "You", {"kind": "move", "room": "Beach"})
        fire = test_island.fire_pit_conversation(state)
        self.assertEqual(fire["people"], [p for p in state["_island"]["action_order"] if p in ("Villain", "Charmer")])
        speaker = island.next_speaker(fire)
        island.conversation_line(state, fire, speaker, "PUBLIC-FIRE-PIT-LINE", test_island.NAMES)
        self.assertIn("PUBLIC-FIRE-PIT-LINE", repr(state["_heard"]["Villain"]))
        self.assertNotIn("PUBLIC-FIRE-PIT-LINE", repr(state["_heard"]["You"]))


if __name__ == "__main__":
    unittest.main()
