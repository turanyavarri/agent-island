"""The ML baseline: it learns real differences, never sees a test scenario, and reports honestly."""
import random
import unittest

import ml_baseline as mb

ROLES = ["Charmer", "Villain", "Loyalist", "Chaos Agent", "Paranoid", "Observer", "Strategist"]
STYLE = {role: [f"{role.split()[0].lower()}word{i}" for i in range(4)] for role in ROLES}


def fake_log(trials=3, distinct=True, seed=1):
    rng = random.Random(seed)
    rows = []
    for t in range(1, trials + 1):
        for role in ROLES:
            pool = STYLE[role] if distinct else [w for ws in STYLE.values() for w in ws]
            lines = [" ".join(rng.choice(pool) for _ in range(6)) + f" scenario{s}" for s in range(6)]
            rows.append({"version": "full", "trial": t, "role": role, "lines": lines, "masked_lines": lines})
    rows.append({"version": "full", "trial": 1, "role": "Villain", "situation": 1, "lines": ["rejudge row"]})
    return rows


class MLBaselineTests(unittest.TestCase):
    def test_distinct_styles_are_learned_well_above_chance(self):
        report = mb.evaluate(fake_log(), "full")
        self.assertEqual(report["lines"], 7 * 6 * 3)          # rejudge rows are skipped
        for result in report["classifiers"].values():
            self.assertGreater(result["accuracy"], 0.8)
            self.assertLess(result["p_value_vs_chance"], 1e-6)

    def test_identical_styles_stay_near_chance(self):
        report = mb.evaluate(fake_log(distinct=False), "full")
        for result in report["classifiers"].values():
            self.assertLess(result["accuracy"], 0.4)

    def test_a_test_scenario_is_never_in_training(self):
        seen = []
        def spy(train, test_docs, roles):
            seen.append({t for _, doc in train for t in doc if t.startswith("w:scenario")})
            return [roles[0]] * len(test_docs)
        results = mb.leave_one_scenario_out(mb.load_examples(fake_log(), "full"), spy)
        for held_out, train_terms in zip(range(1, 7), seen):
            self.assertNotIn(f"w:scenario{held_out - 1}", train_terms)
        self.assertEqual(len(results), 7 * 6 * 3)

    def test_binomial_p_value(self):
        self.assertAlmostEqual(mb.binomial_p_value(0, 10), 1.0)
        self.assertAlmostEqual(mb.binomial_p_value(10, 10), (1 / 7) ** 10)

    def test_empty_version_returns_nothing(self):
        self.assertIsNone(mb.evaluate(fake_log(), "original"))


if __name__ == "__main__":
    unittest.main()
