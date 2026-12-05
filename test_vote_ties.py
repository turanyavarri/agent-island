"""Regression checks for regular 3-3 ties and one-based player ballots."""
import io
from contextlib import redirect_stdout
import unittest
from unittest.mock import Mock, patch

import game
import human
import test_engine as fixtures


def tied_state():
    state = game.new_game()
    state.update(phase="elimination", round=2,
                 pairs=[("You", "Charmer"), ("Villain", "Loyalist"), ("Observer", "Chaos Agent")],
                 votes={"You": 1, "Charmer": 1, "Villain": 0, "Loyalist": 0,
                        "Observer": 1, "Chaos Agent": 0})
    services = fixtures.services()
    services["host_elimination"] = lambda *args: "A farewell to the eliminated pair."
    return state, services


class VoteTieTests(unittest.TestCase):
    def test_regular_three_three_tie_calls_caesar_and_uses_his_choice(self):
        state, services = tied_state()
        choose = Mock(return_value={"pair_number": 1, "reason": "Selena and Dylan, your journey ends here."})
        services["break_tie"] = choose
        with patch.object(game.random, "choice", side_effect=AssertionError("No coin flip")):
            game.step(state, services)
        self.assertEqual(choose.call_count, 1)
        self.assertEqual(choose.call_args.args[2:], ([0, 1], "eliminate"))
        self.assertEqual(state["eliminated"], ["Villain", "Loyalist"])
        text = "\n".join(state["events"])
        self.assertIn("Caesar: Selena and Dylan, your journey ends here.", text)
        self.assertIn("Pair 1 (You & Abel): 3 votes", text)
        self.assertIn("Pair 2 (Selena & Dylan): 3 votes", text)
        self.assertNotIn("Pair 0", text)
        self.assertNotIn("resolved randomly", text)
        self.assertNotIn("{0:", text)

    def test_no_host_pauses_without_eliminating_or_changing_votes(self):
        state, services = tied_state()
        services["break_tie"] = None
        with patch.object(game.random, "choice", side_effect=AssertionError("No coin flip")):
            game.step(state, services)
        self.assertIn("tie-break", state["blocked_reason"])
        self.assertEqual(state["eliminated"], [])
        self.assertEqual(len(state["pairs"]), 3)
        self.assertEqual(len(state["votes"]), 6)

    def test_count_votes_does_not_silently_break_a_tie(self):
        with self.assertRaisesRegex(ValueError, "host tie-break"):
            game.count_votes({"a": 0, "b": 1})
        self.assertEqual(game.count_votes({"a": 0, "b": 0}), 0)

    def test_terminal_single_vote_is_displayed_one_based_and_returned_zero_based(self):
        pairs = [("You", "Charmer"), ("Villain", "Loyalist"), ("Observer", "Chaos Agent")]
        prompts = []
        answers = iter(["0", "2"])
        def answer(prompt):
            prompts.append(prompt)
            return next(answers)
        with patch.object(human, "RANKED_VOTES", False), patch("builtins.input", side_effect=answer), redirect_stdout(io.StringIO()) as output:
            value = human.human_vote([0, 1, 2], 0, pairs)
        self.assertEqual(value, 1)
        self.assertTrue(all("[2, 3]" in text for text in prompts))
        self.assertIn("Pair 2: Selena & Dylan", output.getvalue())
        self.assertNotIn("Pair 0", output.getvalue())

    def test_ranked_terminal_ballot_converts_each_displayed_number(self):
        pairs = [("You", "Charmer"), ("Villain", "Loyalist"), ("Observer", "Chaos Agent")]
        with patch.object(human, "RANKED_VOTES", True), patch("builtins.input", return_value="3,2"), redirect_stdout(io.StringIO()):
            self.assertEqual(human.human_vote([0, 1, 2], 0, pairs), [2, 1])

    def test_single_eligible_pair_announcement_uses_its_display_number(self):
        with patch.object(human, "RANKED_VOTES", False), patch("builtins.input", side_effect=AssertionError("No input needed")), redirect_stdout(io.StringIO()) as output:
            self.assertEqual(human.human_vote([0, 2], 0), 2)
        self.assertIn("Pair 3", output.getvalue())
