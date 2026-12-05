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
        report = compare_memory.measure([rec], use_judge=False, moments={"pairing"})
        self.assertEqual((report["callback_rate"], report["speaker_name_attribution_proxy"],
                          report["checked_citation_rate"]), (1.0, 1.0, 1.0))

    def test_pairing_is_kept_out_of_the_retrieval_comparison(self):
        report = compare_memory.measure([record()], use_judge=False)  # eliminations and tie-breaks only
        self.assertEqual(report["decision_lines"], 0)

    def test_callbacks_only_count_what_was_said_in_public(self):
        rec = record()
        rec["dialogue_log"].append({"speaker": "Caesar", "text": "Dylan says Selena told me she'd betray you.",
                                    "scope": "public", "listeners": ["You", "Villain", "Loyalist"]})
        rec["caesar_trace"].append({"moment": "elimination", "line": "Dylan says Selena told me she'd betray you.",
                                    "cited": [], "fallback": False})
        report = compare_memory.measure([rec], use_judge=False)
        self.assertEqual(report["callback_rate"], 0.0)  # that line was in a private chat Caesar never heard

    def test_unmatched_lines_are_counted_and_never_judged(self):
        rec = record()
        rec["caesar_trace"].append({"moment": "elimination", "line": "A line that's nowhere in the log.",
                                    "cited": [], "fallback": False})
        with patch("llm.ask_ai_json", side_effect=AssertionError("judged an unmatched line")):
            report = compare_memory.measure([rec], use_judge=True)
        self.assertEqual((report["decision_lines"], report["unmatched_lines"]), (0, 1))
        with self.assertRaises(ValueError):
            compare_memory.judge_grounding(rec, {"line": "x", "index": None})

    def test_the_judge_always_sees_the_interviews(self):
        lines = [f"Interview {i}" for i in range(100)] + [f"Later {i}" for i in range(300)]
        window = compare_memory.evidence_window(lines)
        self.assertIn("Interview 0", window)
        self.assertIn("Later 299", window)
        self.assertLessEqual(len(window), 221)

    def test_judge_verdicts_are_tallied(self):
        with patch("llm.ask_ai_json", return_value={"verdict": "grounded", "why": "Real line."}):
            report = compare_memory.measure([record()], use_judge=True, moments={"pairing"})
        self.assertEqual(report["judge"]["grounded"], 1.0)

    def test_every_game_gets_the_same_stock_answers(self):
        first, second = compare_memory.autoplay_input(), compare_memory.autoplay_input()
        a = [first(f"Your answer to Caesar {i}: ") for i in range(3)]
        self.assertEqual(a, [second(f"Your answer to Caesar {i}: ") for i in range(3)])

    def test_matched_scenarios_give_both_conditions_identical_input(self):
        import caesar_memory
        rec = {"ai_mode": "real", "show_names": {"You": "Bella", "Villain": "Selena", "Loyalist": "Dylan",
                                                  "Charmer": "Abel"},
               "caesar_notebook": {"Villain": {"id": "interview_Villain", "quote": "I never carry anyone"}},
               "transcript": ["Selena: I never carry anyone on my team, ever.", "Dylan: Keep your word.",
                              "Caesar: Goodbye, Selena and Dylan.", "Game: ELIMINATED: Selena & Dylan",
                              "Abel: Later line."],
               "round_history": [{"round": 1, "eliminated": ["Villain", "Loyalist"]}]}
        scenarios = compare_memory.elimination_scenarios(rec)
        self.assertEqual(len(scenarios), 1)
        self.assertEqual(scenarios[0]["transcript"], rec["transcript"][:2])  # nothing from after the moment
        calls = []
        def announce(pair, transcript, memory=None):
            calls.append((caesar_memory.RETRIEVAL_ON, pair, tuple(transcript), memory))
            return "Selena, you never carry anyone on my team. Goodbye." if caesar_memory.RETRIEVAL_ON else "Goodbye."
        report = compare_memory.run_matched([rec], repeats=2, use_judge=False, announce=announce)
        self.assertEqual([on for on, *_ in calls], [True, False, False, True])  # alternates
        self.assertEqual(len({tuple(rest) for _, *rest in [(c[0], c[1], c[2]) for c in calls]}), 1)
        self.assertEqual((report["memory_on"]["callback_rate"], report["memory_off"]["callback_rate"]), (1.0, 0.0))
        self.assertTrue(caesar_memory.RETRIEVAL_ON)  # switched back on afterwards
        details = report["scenario_details"]
        self.assertEqual([d["first"] for d in details], ["memory_on", "memory_off"])  # order alternates
        self.assertEqual(details[0]["memory_on"]["announcement"],
                         "Selena, you never carry anyone on my team. Goodbye.")
        self.assertEqual(set(details[0]["memory_off"]), {"announcement", "callback", "right_person", "cited",
                                                         "verdict", "evidence_cut", "retrieved", "cited_ids",
                                                         "fallback"})

    def test_unusable_judge_replies_never_count_in_the_paired_result(self):
        counts = compare_memory.paired_counts([("grounded", "none"), ("grounded", "grounded"),
                                               ("grounded", "unusable"), (None, "invented")])
        self.assertEqual((counts["valid_pairs"], counts["excluded_pairs"]), (2, 2))
        self.assertEqual((counts["on_grounded_off_not"], counts["both_grounded"]), (1, 1))

    def test_autoplay_answers_every_kind_of_prompt(self):
        answer = compare_memory.autoplay_input()
        self.assertEqual(answer("What's your name on the show? "), "Bella")
        self.assertEqual(answer("Vote for a pair [2, 3]: "), "1")
        self.assertEqual(answer("Vote for a pair [2, 3]: "), "2")  # tries the next one if refused
        self.assertEqual(answer("Rank the pairs, most wanted out first, e.g. 2, 3: "), "2, 3")
        self.assertTrue(len(answer("Your answer to Caesar: ")) > 10)


if __name__ == "__main__":
    unittest.main()