"""Caesar's immunity: rank pairs by risk, shield the riskiest, predict the next (round 1 only)."""
import unittest
from unittest.mock import patch

import host

PAIRS = [("Charmer", "You"), ("Villain", "Loyalist"), ("Observer", "Chaos Agent"), ("Paranoid", "Strategist")]


class ImmunityTests(unittest.TestCase):
    def choose(self, reply, round_number=1):
        game = {"pairs": PAIRS, "transcript": ["Abel: hi"], "round": round_number}
        with patch.object(host, "ask_ai_json", return_value=reply), patch.object(host, "host_predict", return_value=3):
            return host.host_choose_twist(game)

    def test_riskiest_pair_is_immune_and_next_is_predicted(self):
        result = self.choose({"ranking": [2, 0, 1, 3], "announcement": "Zayn and Hailey are safe!"})
        self.assertEqual(result["twist"], "immunity")
        self.assertIn(result["target"], PAIRS[2])
        self.assertEqual(result["prediction"], 0)
        self.assertEqual(result["ranking"], [2, 0, 1, 3])

    def test_bad_or_missing_reply_still_gives_immunity(self):
        for reply in (None, {}, {"ranking": ["x", 9, 1, 1]}):
            result = self.choose(reply)
            self.assertEqual(result["twist"], "immunity")
            self.assertEqual(sorted(result["ranking"]), [0, 1, 2, 3])
            self.assertNotEqual(result["prediction"], result["ranking"][0])
            self.assertTrue(result["announcement"])

    def test_announcement_must_match_the_immune_pair_and_keep_the_rule_secret(self):
        wrong_pair = self.choose({"ranking": [2, 0, 1, 3], "announcement": "Abel and Dylan are safe!"})
        self.assertIn("Zayn", wrong_pair["announcement"])
        self.assertIn("Hailey", wrong_pair["announcement"])
        leaky = self.choose({"ranking": [2, 0, 1, 3], "announcement": "Zayn and Hailey were in danger, so they're safe!"})
        self.assertNotIn("danger", leaky["announcement"])
        repaired = self.choose({"ranking": [2, 2, 0], "announcement": "Zayn and Hailey are safe, darlings!"})
        self.assertNotEqual(repaired["announcement"], "Zayn and Hailey are safe, darlings!")

    def test_no_immunity_after_round_one(self):
        result = self.choose({"ranking": [2, 0, 1, 3]}, round_number=2)
        self.assertEqual(result["twist"], "none")
        self.assertEqual(result["prediction"], 3)


if __name__ == "__main__":
    unittest.main()