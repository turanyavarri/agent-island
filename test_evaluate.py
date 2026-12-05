"""Known-answer checks for code-only evaluation; no AI imports."""

from copy import deepcopy
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

import evaluate


def record():
    pairs = [["You", "Charmer"], ["Villain", "Loyalist"], ["Observer", "Chaos Agent"]]
    opinions = {
        "Charmer": {"You": 2, "Villain": -2, "Loyalist": -1, "Observer": 1, "Chaos Agent": 1},
        "Villain": {"You": 0, "Charmer": 0, "Loyalist": 2, "Observer": -2, "Chaos Agent": -1},
        "Observer": {"You": 2, "Charmer": 2, "Villain": 0, "Loyalist": 0, "Chaos Agent": 2},
    }
    return {"cast": [p for pair in pairs for p in pair], "status": "finished", "ai_mode": "fake",
            "show_names": {"Villain": "Selena", "Loyalist": "Dylan", "Observer": "Zayn"},
            "transcript": [], "opinion_history": [{"round": 1, "opinions": opinions}],
            "round_history": [{"round": 1, "pairs": pairs, "votes": {"Charmer": 1, "Villain": [2, 0], "Observer": 0},
                               "immune_pairs": [], "eliminated": ["Loyalist", "Villain"]}],
            "_host_predictions": [{"round": 1, "pair_number": 1}]}


class EvaluationTests(unittest.TestCase):
    def test_known_votes_and_uniform_baseline(self):
        result = evaluate.evaluate_game(record())
        votes = result["votes_follow_feelings"]
        self.assertEqual(votes["assessed_votes"], 3)
        self.assertEqual(votes["least_liked_hits"], 2)
        self.assertAlmostEqual(votes["informative_hit_rate"], 2 / 3)
        self.assertEqual(votes["uniform_chance_baseline"], 0.5)
        self.assertEqual(result["host_predictions"]["accuracy"], 1)

    def test_final_scores_do_not_replace_round_snapshots(self):
        game = record()
        game["opinions"] = {"Charmer": {"Villain": 5, "Loyalist": 5}}
        self.assertEqual(evaluate.votes_follow_feelings(game)["least_liked_hits"], 2)

    def test_missing_scores_are_unavailable_not_fabricated(self):
        game = record()
        del game["opinion_history"]
        result = evaluate.evaluate_game(game)
        self.assertIsNone(result["votes_follow_feelings"]["informative_hit_rate"])
        self.assertEqual(result["votes_follow_feelings"]["skipped"]["missing_round_opinions"], 3)
        self.assertEqual(result["privacy"]["status"], "unavailable")

    def test_forced_and_equal_score_votes_do_not_inflate_informative_rate(self):
        game = record()
        game["round_history"][0]["votes"] = {"Charmer": 2}
        game["round_history"][0]["immune_pairs"] = [1]
        result = evaluate.votes_follow_feelings(game)
        self.assertEqual(result["forced_votes"], 1)
        self.assertEqual(result["informative_votes"], 0)
        self.assertIsNone(result["informative_hit_rate"])
        game["round_history"][0]["immune_pairs"] = []
        game["opinion_history"][0]["opinions"]["Charmer"] = dict.fromkeys(game["cast"], 0)
        result = evaluate.votes_follow_feelings(game)
        self.assertEqual(result["all_equal_votes"], 1)
        self.assertEqual(result["informative_votes"], 0)

    def test_tied_least_liked_pairs_receive_a_matching_chance_baseline(self):
        game = record()
        game["round_history"][0]["pairs"].append(["Paranoid", "Strategist"])
        game["round_history"][0]["votes"] = {"Charmer": [2, 1, 3]}
        game["opinion_history"][0]["opinions"]["Charmer"] = {
            "Villain": -1, "Loyalist": -1, "Observer": -1, "Chaos Agent": -1,
            "Paranoid": 1, "Strategist": 1,
        }
        result = evaluate.votes_follow_feelings(game)
        self.assertEqual(result["informative_hit_rate"], 1)
        self.assertAlmostEqual(result["uniform_chance_baseline"], 2 / 3)

    def test_invalid_or_immune_ballots_are_not_assessed(self):
        game = record()
        game["round_history"][0]["immune_pairs"] = [1]
        for bad in (1, [2, 2], [2, 1]):
            game["round_history"][0]["votes"] = {"Charmer": bad, "Villain": True}
            result = evaluate.votes_follow_feelings(game)
            self.assertEqual(result["assessed_votes"], 0)
            self.assertEqual(result["skipped"]["invalid_ballot"], 2)

    def test_duplicate_or_unfinished_predictions_are_not_double_counted(self):
        game = record()
        game["_host_predictions"] += [{"round": 1, "pair_number": 0}, {"round": 9, "pair_number": 0}]
        self.assertEqual(evaluate.prediction_accuracy(game), {"correct": 1, "assessed": 1, "accuracy": 1, "skipped": 2})

    def test_spoiler_search_is_host_only_and_is_not_a_semantic_verdict(self):
        game = record()
        game["transcript"] = ["Caesar: Selena is the Villain!", "Selena: What a villain.", "Caesar: That was villainous."]
        result = evaluate.spoiler_candidates(game)
        self.assertEqual(result["count"], 1)
        self.assertIn("false positives", result["interpretation"])

    def private_event(self):
        return {"scope": "private", "room": "Beach", "speaker": "Villain", "participants": ["Villain", "Loyalist"],
                "listeners": ["Villain", "Loyalist"], "text": "Meet beside the silver lantern after dinner", "convo_id": 1}

    def test_private_phrase_repeated_by_an_uninformed_outsider_is_a_candidate(self):
        game = record()
        private = self.private_event()
        game["dialogue_log"] = [private, {"scope": "room", "room": "Fire Pit", "speaker": "Observer",
                                         "listeners": game["cast"], "text": private["text"]}]
        report = evaluate.privacy_checks(game)
        self.assertEqual(len(report["phrase_candidates"]), 1)
        self.assertEqual(report["routing_violations"], [])
        self.assertNotIn(private["text"], json.dumps(report))

    def test_participant_or_publicly_known_phrase_is_not_a_candidate(self):
        for speaker, preknown in (("Villain", False), ("Observer", True)):
            game = record()
            private = self.private_event()
            public = {"scope": "room", "room": "Fire Pit", "speaker": speaker, "listeners": game["cast"], "text": private["text"]}
            game["dialogue_log"] = ([public] if preknown else []) + [private, public]
            self.assertEqual(evaluate.privacy_checks(game)["phrase_candidates"], [])

    def test_audience_routing_violations_are_reported_even_for_short_lines(self):
        game = record()
        private = self.private_event()
        private.update(text="Trust me", listeners=["Villain", "Loyalist", "You"])
        game["dialogue_log"] = [private]
        result = evaluate.privacy_checks(game)
        self.assertEqual(result["routing_violations"][0]["outside_listeners"], ["You"])

    def test_aggregate_uses_counts_and_separates_real_and_fake(self):
        first = record()
        second = record()
        second["ai_mode"] = "real"
        second["_host_predictions"] = []
        report = evaluate.aggregate([evaluate.evaluate_game(first), evaluate.evaluate_game(second)])
        self.assertEqual(report["host_predictions"], 1)
        self.assertEqual(report["host_accuracy"], 1)
        self.assertEqual(report["by_ai_mode"]["fake"]["games"], 1)
        self.assertEqual(report["by_ai_mode"]["real"]["host_predictions"], 0)

    def test_cli_reads_saved_games_and_reports_bad_inputs_without_private_text(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "good.json").write_text(json.dumps(record()))
            (root / "bad.json").write_text("not-json")
            output = root / "evaluation.json"
            self.assertEqual(evaluate.main([str(root), "--output", str(output)]), 1)
            result = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(result["summary"]["games"], 1)
            self.assertEqual(len(result["input_errors"]), 1)
            self.assertEqual(len(result["games"]), 1)

    def test_evaluation_does_not_modify_a_saved_record(self):
        game = record()
        before = deepcopy(game)
        evaluate.evaluate_game(game)
        self.assertEqual(game, before)


if __name__ == "__main__":
    unittest.main()