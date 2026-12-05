"""Caesar's interviews: 3 lines in Quick, 5 in Standard, and his notebook (Julia's feature)."""
import unittest
from unittest.mock import patch

import game
import host
import test_interview


def services_with_caesar(answers):
    state, services, _ = test_interview.fixture()
    def answer(person, question, earlier=None):
        answers.append((person, bool(earlier)))
        return "I don't enjoy carrying people, honestly."
    services.update(
        interview_answer=answer,
        interview_followup=lambda person, lines: f"{person}, tell me more?",
        interview_close=lambda person, lines, said: {
            "reaction": "What a start, darling!",
            "entry": {"observation": "Sets the bar high.", "quote": said[0],
                      "storyline": "Could clash with a slower partner.", "aside": "Watch this one."}},
        interview_length=host.interview_length,
    )
    return state, services


def run_interviews(mode):
    answers, human_prompts = [], []
    state, services = services_with_caesar(answers)
    state["island_mode"] = mode
    for _ in range(80):
        if state["phase"] == "pairing":
            break
        if state["waiting_for"] == "intro":
            human_prompts.append(state.get("interview_current_question"))
            game.step(state, services, "My human answer.")
        else:
            game.step(state, services)
    else:
        raise AssertionError("Interviews did not finish.")
    return state, answers, human_prompts


class CaesarInterviewTests(unittest.TestCase):
    def test_quick_is_three_lines_per_contestant(self):
        state, answers, human_prompts = run_interviews("quick")
        self.assertTrue(all(len(lines) == 3 for lines in state["interview_log"].values()))
        self.assertEqual(len(human_prompts), 1)
        self.assertFalse(any(followup for _, followup in answers))

    def test_standard_is_five_lines_and_the_human_answers_the_follow_up(self):
        state, answers, human_prompts = run_interviews("standard")
        self.assertTrue(all(len(lines) == 5 for lines in state["interview_log"].values()))
        self.assertEqual(len(human_prompts), 2)
        self.assertTrue(human_prompts[1].endswith("tell me more?"))
        self.assertTrue(any(followup for _, followup in answers))

    def test_notebook_has_an_entry_per_contestant_with_metadata(self):
        state, _, _ = run_interviews("quick")
        notebook = state["caesar_notebook"]
        self.assertEqual(set(notebook), set(state["players"]))
        entry = next(iter(notebook.values()))
        self.assertEqual(entry["phase"], "interview")
        self.assertTrue(entry["id"].startswith("interview_"))
        self.assertIn("Caesar: What a start, darling!", entry["source_lines"])

    def test_no_close_service_keeps_the_old_two_line_interview(self):
        state, services, _ = test_interview.fixture()
        test_interview.finish_intro(state, services)
        self.assertTrue(all(len(lines) == 2 for lines in state["interview_log"].values()))
        self.assertFalse(state.get("caesar_notebook"))


class NotebookEntryTests(unittest.TestCase):
    def close(self, reply):
        with patch.object(host, "ask_ai_json", return_value=reply), patch("llm.FAKE_AI", False, create=True):
            return host.host_interview_close("Villain", ["Caesar: Q?", "Selena: A."],
                                             ["I don't enjoy carrying people. Not at all."])

    def test_spoiler_words_are_dropped(self):
        result = self.close({"reaction": "Our resident villain!", "observation": "Classic villain energy.",
                             "quote": "x", "storyline": "Might be the human.", "aside": "Fun."})
        self.assertNotIn("villain", result["reaction"].lower())
        self.assertIsNone(result["entry"])  # observation and storyline both dropped

    def test_quote_must_be_something_they_really_said(self):
        result = self.close({"reaction": "Bold!", "observation": "Sets the bar high.",
                             "quote": "I love everyone here", "storyline": "Could clash.", "aside": "Hm."})
        self.assertEqual(result["entry"]["quote"], "I don't enjoy carrying people.")
        real = self.close({"reaction": "Bold!", "observation": "Sets the bar high.",
                           "quote": "carrying people", "storyline": "Could clash.", "aside": "Hm."})
        self.assertEqual(real["entry"]["quote"], "I don't enjoy carrying people.")  # too short: real clip

    def test_quote_cannot_span_two_answers_and_keeps_original_wording(self):
        with patch("llm.FAKE_AI", False, create=True), patch.object(host, "ask_ai_json", return_value={
                "reaction": "Bold!", "observation": "Sets the bar high.", "quote": "people never mind",
                "storyline": "Could clash.", "aside": "Hm."}):
            result = host.host_interview_close("Villain", ["Caesar: Q?"], ["I hate carrying people.", "Never mind."])
        self.assertEqual(result["entry"]["quote"], "I hate carrying people.")  # spanned answers: real clip instead
        with patch("llm.FAKE_AI", False, create=True), patch.object(host, "ask_ai_json", return_value={
                "reaction": "Bold!", "observation": "Sets the bar high.", "quote": "HATE carrying people",
                "storyline": "Could clash.", "aside": "Hm."}):
            result = host.host_interview_close("Villain", ["Caesar: Q?"], ["I hate carrying people."])
        self.assertEqual(result["entry"]["quote"], "hate carrying people")  # their wording, not Caesar's

    def test_broken_reply_still_gives_a_reaction(self):
        result = self.close(None)
        self.assertTrue(result["reaction"])
        self.assertIsNone(result["entry"])


if __name__ == "__main__":
    unittest.main()
