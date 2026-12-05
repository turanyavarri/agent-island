"""Caesar's memory and retrieval (caesar_memory.py) and how the engine records his citations."""
import unittest
from unittest.mock import patch

import caesar_memory
import game

NOTEBOOK = {
    "Villain": {"id": "interview_Villain", "name": "Selena", "observation": "Values competence over cooperation.",
                "quote": "I don't enjoy carrying people.", "storyline": "May underestimate her partner."},
    "Loyalist": {"id": "interview_Loyalist", "name": "Dylan", "observation": "Loyal to a fault.",
                 "quote": "I keep my word.", "storyline": "Will defend his partner no matter what."},
    "You": None,
}
TRANSCRIPT = [
    "Game: Island Time starts.",
    "Caesar: Welcome back, darlings!",
    "Selena: Dylan promised me his vote, and I believed him.",
    "Abel: Anyone want snacks?",
]


class RetrievalTests(unittest.TestCase):
    def test_relevant_memories_rank_first(self):
        hits = caesar_memory.retrieve("Selena carrying people partner", NOTEBOOK, TRANSCRIPT, k=2)
        self.assertEqual(hits[0]["id"], "interview_Villain")
        self.assertTrue(all(h["score"] > 0 for h in hits))

    def test_promise_finds_the_transcript_line(self):
        ids = [h["id"] for h in caesar_memory.retrieve("Dylan promised vote", NOTEBOOK, TRANSCRIPT)]
        self.assertIn("line_2", ids)

    def test_caesar_and_game_lines_are_never_evidence(self):
        ids = [h["id"] for h in caesar_memory.retrieve("welcome darlings island time starts", None, TRANSCRIPT)]
        self.assertNotIn("line_0", ids)
        self.assertNotIn("line_1", ids)

    def test_off_switch(self):
        with patch.object(caesar_memory, "RETRIEVAL_ON", False):
            self.assertEqual(caesar_memory.retrieve("Selena", NOTEBOOK, TRANSCRIPT), [])

    def test_only_retrieved_ids_count_as_citations(self):
        hits = caesar_memory.retrieve("Selena carrying people", NOTEBOOK, TRANSCRIPT, k=1)
        self.assertEqual(caesar_memory.checked_citations(["interview_Villain", "made_up", 7], hits),
                         ["interview_Villain"])

    def test_k_is_a_hard_limit(self):
        self.assertEqual(len(caesar_memory.retrieve("Selena Dylan partner word", NOTEBOOK, TRANSCRIPT, k=1)), 1)

    def test_citations_are_deduplicated(self):
        hits = caesar_memory.retrieve("Selena carrying people", NOTEBOOK, TRANSCRIPT, k=1)
        self.assertEqual(caesar_memory.checked_citations(["interview_Villain"] * 3, hits), ["interview_Villain"])

    def test_notebook_fields_keep_their_labels(self):
        hit = caesar_memory.retrieve("Selena carrying people", NOTEBOOK, None, k=1)[0]
        self.assertIn("their exact words", hit["text"])
        self.assertIn("not something that happened", hit["text"])


class EngineTraceTests(unittest.TestCase):
    def test_step_records_traces_and_marks_used_cards(self):
        caesar_memory.drain_traces()
        state = game.new_game()
        state["caesar_notebook"] = NOTEBOOK
        hits = caesar_memory.retrieve("Selena carrying people", NOTEBOOK, TRANSCRIPT, k=2)
        caesar_memory.record("elimination", hits, ["interview_Villain"], "Selena, you said you don't carry people.")
        game.collect_caesar_traces(state)
        self.assertEqual(state["notebook_used"], ["interview_Villain"])
        self.assertIn("Selena, you said you don't carry people.", state["notebook_citations"])
        self.assertEqual(state["caesar_trace"][0]["moment"], "elimination")
        self.assertEqual(caesar_memory.drain_traces(), [])

    def test_island_callbacks_get_their_own_label(self):
        caesar_memory.reset_traces()
        state = game.new_game()
        state["caesar_notebook"] = NOTEBOOK
        caesar_memory.record("elimination", [], ["line_3"], "Dylan, you promised to stay loyal.")
        caesar_memory.record("prediction", [], ["line_4"], "Pair 2")  # private: never labelled
        game.collect_caesar_traces(state)
        self.assertEqual(state["island_citations"], {"Dylan, you promised to stay loyal.": ["line_3"]})
        self.assertFalse(state.get("notebook_citations"))

    def test_immunity_and_prediction_citations_stay_hidden(self):
        caesar_memory.reset_traces()
        state = game.new_game()
        state["caesar_notebook"] = NOTEBOOK
        hits = caesar_memory.retrieve("Selena carrying people", NOTEBOOK, TRANSCRIPT, k=2)
        caesar_memory.record("immunity", hits, ["interview_Villain"], "Selena and Dylan are untouchable!")
        caesar_memory.record("prediction", hits, ["interview_Villain"], "Pair 1")
        game.collect_caesar_traces(state)
        self.assertFalse(state.get("notebook_used"))
        self.assertFalse(state.get("notebook_citations"))
        self.assertEqual(len(state["caesar_trace"]), 2)  # kept privately for the reveal

    def test_a_later_decision_without_citations_clears_the_highlight(self):
        caesar_memory.reset_traces()
        state = game.new_game()
        state["caesar_notebook"] = NOTEBOOK
        hits = caesar_memory.retrieve("Selena carrying people", NOTEBOOK, TRANSCRIPT, k=2)
        caesar_memory.record("elimination", hits, ["interview_Villain"], "Bye, Selena.")
        game.collect_caesar_traces(state)
        caesar_memory.record("tie-break", hits, [], "A tie!")
        game.collect_caesar_traces(state)
        self.assertEqual(state["notebook_used"], [])

    def test_fallbacks_get_no_credit(self):
        caesar_memory.reset_traces()
        hits = caesar_memory.retrieve("Selena carrying people", NOTEBOOK, TRANSCRIPT, k=2)
        caesar_memory.record("immunity", hits, ["interview_Villain"], "x", fallback=True)
        trace = caesar_memory.drain_traces()[0]
        self.assertEqual(trace["cited"], [])
        self.assertTrue(trace["fallback"])

    def test_memory_only_goes_to_host_functions_that_accept_it(self):
        state = {"caesar_notebook": NOTEBOOK}
        self.assertIn("memory", game.caesar_memory_kwargs(lambda pair, transcript, memory=None: None, state))
        self.assertEqual(game.caesar_memory_kwargs(lambda pair, transcript: None, state), {})


if __name__ == "__main__":
    unittest.main()