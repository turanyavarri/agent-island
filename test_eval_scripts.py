"""judge_check.py and compare_memory.py, with a pretend judge: no paid model calls."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import compare_memory
import judge_check


def record():
    cast = ["You", "Villain", "Loyalist"]
    row = lambda speaker, text, listeners=cast, scope="public": {
        "speaker": speaker, "text": text, "scope": scope, "listeners": listeners}
    return {
        "game_id": "g1", "ai_mode": "real",
        "show_names": {"You": "Bella", "Villain": "Selena", "Loyalist": "Dylan"},
        "dialogue_log": [
            row("Caesar", "Welcome, darlings!"),
            row("Selena", "I never carry anyone on my team, ever."),
            row("Dylan", "Keeping your word matters more than winning."),
            row("Dylan", "Selena told me she'd betray you.", ["Loyalist", "You"], "private"),
            row("Bella", "Hi everyone."),
            row("Caesar", "Selena, you said you never carry anyone on my team. Meet your partner, Dylan."),
        ],
        "caesar_trace": [
            {"moment": "pairing", "line": "Selena, you said you never carry anyone on my team. Meet your partner, Dylan.",
             "cited": ["interview_Villain"], "fallback": False},
            {"moment": "prediction", "line": "Pair 1", "cited": ["line_1"], "fallback": False},  # private: ignored
        ],
    }


class JudgeCheckTests(unittest.TestCase):
    def test_samples_only_ai_contestants(self):
        picks = judge_check.sample_lines(record(), per_role=10)
        self.assertEqual({role for _, role, _ in picks}, {"Villain", "Loyalist"})  # not Caesar, not the human

    def test_judge_sees_only_what_that_contestant_heard(self):
        rec = record()
        rec["dialogue_log"].append({"speaker": "Selena", "text": "Dylan, I hear you're plotting.",
                                    "scope": "public", "listeners": ["You", "Villain", "Loyalist"]})
        heard = judge_check.heard_before(rec, len(rec["dialogue_log"]) - 1, "Villain")
        self.assertNotIn("Dylan: Selena told me she'd betray you.", heard)  # a private chat she wasn't in
        self.assertIn("Dylan: Keeping your word matters more than winning.", heard)

    def test_verdicts_are_checked_and_bad_replies_never_guessed(self):
        rec = record()
        with patch.object(judge_check, "ask_ai_json",
                          return_value={"score": 4, "invented": True, "claim": "a betrayal", "why": "Blunt."}):
            verdict = judge_check.judge_line(rec, 3, "Loyalist", rec["dialogue_log"][3])
        self.assertEqual((verdict["score"], verdict["invented"], verdict["claim"]), (4, True, "a betrayal"))
        for bad in (None, {"score": 9, "invented": "yes"}):
            with patch.object(judge_check, "ask_ai_json", return_value=bad):
                verdict = judge_check.judge_line(rec, 3, "Loyalist", rec["dialogue_log"][3])
            self.assertIsNone(verdict["score"])
            self.assertIsNone(verdict["invented"])

    def test_summary_counts_unusable_replies_separately(self):
        rows = [{"role": "Villain", "speaker": "Selena", "line": "a", "score": 5, "invented": False, "claim": "", "why": ""},
                {"role": "Villain", "speaker": "Selena", "line": "b", "score": 3, "invented": True, "claim": "x", "why": ""},
                {"role": "Villain", "speaker": "Selena", "line": "c", "score": None, "invented": None, "claim": "", "why": ""}]
        summary = judge_check.summarize(rows)["overall"]
        self.assertEqual(summary["in_character_avg"], 4.0)
        self.assertEqual(summary["invented_rate"], 0.5)
        self.assertEqual(summary["unusable_judge_replies"], 1)

    def test_fake_games_are_skipped_by_default(self):
        with tempfile.TemporaryDirectory() as folder:
            fake = dict(record(), ai_mode="fake")
            Path(folder, "g.json").write_text(json.dumps(fake))
            self.assertEqual(judge_check.main([folder]), 1)


class CompareMemoryTests(unittest.TestCase):
    def test_callbacks_are_found_and_attributed(self):
        rec = record()
        items = compare_memory.decision_lines(rec)
        self.assertEqual(len(items), 1)  # the private prediction is left out
        earlier = [r for r in rec["dialogue_log"][:items[0]["index"]] if r["speaker"] not in ("Caesar", "Game")]
        self.assertEqual(compare_memory.callback_source(items[0]["line"], earlier)["speaker"], "Selena")
        report = compare_memory.measure([rec], use_judge=False)
        self.assertEqual((report["callback_rate"], report["callbacks_naming_the_right_person"],
                          report["checked_citation_rate"]), (1.0, 1.0, 1.0))

    def test_judge_verdicts_are_tallied(self):
        with patch("llm.ask_ai_json", return_value={"verdict": "grounded", "why": "Real line."}):
            report = compare_memory.measure([record()], use_judge=True)
        self.assertEqual(report["judge"]["grounded"], 1.0)

    def test_autoplay_answers_every_kind_of_prompt(self):
        answer = compare_memory.autoplay_input()
        self.assertEqual(answer("What's your name on the show? "), "Bella")
        self.assertEqual(answer("Vote for a pair [2, 3]: "), "1")
        self.assertEqual(answer("Vote for a pair [2, 3]: "), "2")  # tries the next one if refused
        self.assertEqual(answer("Rank the pairs, most wanted out first, e.g. 2, 3: "), "2, 3")
        self.assertTrue(len(answer("Your answer to Caesar: ")) > 10)


if __name__ == "__main__":
    unittest.main()