"""Known-answer checks for private notebook storage and post-game comparisons."""
from copy import deepcopy
import json
import unittest

import island
from notebook import player_notebook, save_player_notebook
from reveal import build_reveal, prediction_results
from test_island import fixture


def notebook_state():
    state = fixture()
    state.update(phase="confessionals", turn_index=0, island_mode="standard")
    state["_island"]["stage"] = "done"
    return state


def answers():
    return dict(partner_trust=4, trust_most="Villain", trust_least="Loyalist",
                meet_next="Observer", prediction=1)


class NotebookRevealTests(unittest.TestCase):
    def test_storage_snapshots_updates_and_json_roundtrip(self):
        state = notebook_state()
        submitted = answers()
        result = save_player_notebook(state, submitted)
        submitted["partner_trust"] = 1
        result["pairs"].clear()
        self.assertEqual(player_notebook(state)[0]["answers"]["partner_trust"], 4)
        saved = json.loads(json.dumps(state))
        self.assertEqual(player_notebook(saved)[0]["partner"], "Charmer")
        save_player_notebook(state, None)
        self.assertEqual(len(player_notebook(state)), 1)
        self.assertTrue(player_notebook(state)[0]["skipped"])
        copy = player_notebook(state)
        copy.clear()
        self.assertEqual(len(player_notebook(state)), 1)

    def test_wrong_phase_elimination_and_invalid_answers_do_not_mutate(self):
        for mutation in ({"phase": "vote"}, {"turn_index": 1}, {"players": ["Charmer"]}):
            state = notebook_state()
            state.update(mutation)
            before = deepcopy(state)
            with self.assertRaises(ValueError):
                save_player_notebook(state, answers())
            self.assertEqual(state, before)
        for field, value in (("partner_trust", True), ("partner_trust", 6),
                             ("trust_most", "You"), ("meet_next", "Abel"),
                             ("prediction", True), ("prediction", 99)):
            state, data = notebook_state(), answers()
            data[field] = value
            with self.assertRaises(ValueError):
                save_player_notebook(state, data)
        state = notebook_state()
        state["immune_pairs"] = [1]
        with self.assertRaises(ValueError):
            save_player_notebook(state, answers())

    def test_notebook_never_in_agent_or_dialogue_views(self):
        state = notebook_state()
        save_player_notebook(state, answers())
        for name in state["players"]:
            self.assertNotIn("player_notebook", island.agent_view(state, name))
            self.assertNotIn("player_notebook", island.dialogue_view(state, name))
        self.assertEqual(state["transcript"], [])
        self.assertEqual(state["events"], [])
        with self.assertRaises(ValueError):
            build_reveal(state)

    def test_reveal_uses_round_roster_and_original_scales(self):
        state = notebook_state()
        save_player_notebook(state, answers())
        state["opinions"]["Villain"]["You"] = -3
        state["opinions"]["Removed"] = dict.fromkeys(state["players"], 5)
        state["opinion_history"] = [{"round": 1, "opinions": deepcopy(state["opinions"])}]
        pairs = deepcopy(state["pairs"])
        state["round_history"] = [{"round": 1, "pairs": pairs, "eliminated": pairs[1]}]
        state["_host_predictions"] = [{"round": 1, "pairs": pairs, "pair_number": 2}]
        state.update(phase="finished", players=["You", "Charmer", "Observer", "Chaos Agent"])
        result = build_reveal(state)
        ranking = result["popularity"][0]["ranking"]
        self.assertEqual(len(ranking), 6)
        self.assertNotIn("Removed", [row["player"] for row in ranking])
        self.assertEqual(next(row["score"] for row in ranking if row["player"] == "You"), -1)
        comparison = result["reads_vs_reality"][0]["comparisons"][1]
        self.assertEqual(comparison["answer"], "Villain")
        self.assertEqual(comparison["feeling_toward_player"], -3)
        self.assertEqual(result["predictions"]["player"]["correct"], 1)
        self.assertEqual(result["predictions"]["caesar"]["assessed"], 1)
        self.assertEqual(result["predictions"]["caesar"]["correct"], 0)

    def test_missing_legacy_scores_are_unavailable_and_ties_share_rank(self):
        state = notebook_state()
        state["round_history"] = [{"round": 1, "pairs": deepcopy(state["pairs"]), "eliminated": state["pairs"][1]}]
        state["phase"] = "finished"
        self.assertFalse(build_reveal(state)["popularity"][0]["available"])
        for row in state["opinions"].values():
            for target in row:
                row[target] = 0
        state["opinion_history"] = [{"round": 1, "opinions": state["opinions"]}]
        self.assertEqual({row["rank"] for row in build_reveal(state)["popularity"][0]["ranking"]}, {1})

    def test_prediction_indices_resolve_against_their_own_snapshot(self):
        pairs = [("A", "B"), ("C", "D")]
        history = [{"round": 1, "pairs": pairs, "eliminated": ("D", "C")}]
        rows = [{"round": 1, "pairs": list(reversed(pairs)), "pair_number": 0}]
        self.assertEqual(prediction_results(rows, history)["correct"], 1)
        self.assertEqual(prediction_results(rows * 2, history)["assessed"], 0)
        self.assertEqual(prediction_results([dict(rows[0], pair_number=None)], history)["entries"][0]["outcome"], "skipped")
        self.assertEqual(prediction_results(rows, [])["entries"][0]["outcome"], "pending")
