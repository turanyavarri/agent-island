"""Private partner wishes, saved input and final-only disclosure; no live model calls."""
from copy import deepcopy
import unittest

import game
import round_flow
import test_engine


class PartnerWishTests(unittest.TestCase):
    def fixture(self):
        state = game.new_game()
        state.update(phase="pairing", transcript=["Abel: My public interview."])
        hooks = test_engine.services()
        calls = []
        def wish(actor, heard, candidates):
            calls.append((actor, heard[:]))
            return {"wisher": actor, "wish": "You", "why": "A private preference."}
        def pairs(view):
            return {"pairs": [("You", "Charmer"), ("Villain", "Loyalist"),
                              ("Observer", "Chaos Agent")], "announcement": "The pairs are ready."}
        hooks.update(partner_wish=wish, choose_pairs=pairs)
        return state, hooks, calls

    def test_waits_before_any_ai_wish_or_pairing(self):
        state, hooks, calls = self.fixture()
        game.step(state, hooks)
        self.assertEqual(state["waiting_for"], "partner_wish")
        self.assertEqual(state["pairs"], [])
        self.assertEqual(calls, [])

    def test_human_wish_reaches_caesar_once_and_stays_private(self):
        state, hooks, calls = self.fixture()
        views = []
        original = hooks["choose_pairs"]
        hooks["choose_pairs"] = lambda view: (views.append(deepcopy(view)), original(view))[1]
        game.step(state, hooks)
        game.step(state, hooks, "Charmer")
        human = next(row for row in views[0]["wishes"] if row["wisher"] == "You")
        self.assertEqual(human["wish"], "Charmer")
        self.assertTrue(next(row for row in state["partner_wishes"] if row["wisher"] == "You")["granted"])
        before = len(calls)
        game.collect_partner_wishes(state, hooks)
        self.assertEqual(len(calls), before)
        self.assertNotIn("private preference", repr(state["transcript"]))
        self.assertNotIn("partner_wishes", round_flow.own_view(state, "Villain"))

    def test_self_unknown_and_non_text_wishes_are_rejected(self):
        for choice in ("You", "Missing", 1, ["Charmer"]):
            state, hooks, calls = self.fixture()
            game.step(state, hooks)
            with self.assertRaises(ValueError):
                game.step(state, hooks, choice)
            self.assertEqual(calls, [])
            self.assertNotIn("player_partner_wish", state)

    def test_skip_is_saved_and_does_not_block_pairing(self):
        state, hooks, _ = self.fixture()
        game.step(state, hooks)
        game.step(state, hooks, None)
        self.assertIsNone(state["player_partner_wish"])
        self.assertEqual(len(state["pairs"]), 3)
        self.assertFalse(any(row["wisher"] == "You" for row in state["partner_wishes"]))

    def test_existing_saved_wish_does_not_prompt_again(self):
        state, hooks, _ = self.fixture()
        state["player_partner_wish"] = "Villain"
        game.step(state, hooks)
        self.assertIsNone(state["waiting_for"])
        self.assertEqual(state["player_partner_wish"], "Villain")

    def test_terminal_menu_returns_role_and_allows_skip(self):
        state, hooks, _ = self.fixture()
        state["waiting_for"] = "partner_wish"
        hooks["human_speak"] = lambda prompt: "2"
        self.assertEqual(game.read_player_input(state, hooks), state["players"][2])
        hooks["human_speak"] = lambda prompt: "skip"
        self.assertIsNone(game.read_player_input(state, hooks))


if __name__ == "__main__":
    unittest.main()
