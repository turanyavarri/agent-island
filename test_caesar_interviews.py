"""Caesar's interviews: 4 lines in every mode (self-intro, question, answer, reaction),
and his notebook (Julia's feature)."""
import unittest
from unittest.mock import patch

import agents
import game
import host
import test_interview


def services_with_caesar(answers, asked=None):
    state, services, _ = test_interview.fixture()
    asked = [] if asked is None else asked
    def answer(person, question, earlier=None):
        answers.append((person, earlier))
        return "I don't enjoy carrying people, honestly."
    def self_intro(person, bio, fun_fact=None, picks=None):
        if person == "You":
            return agents.player_self_intro(fun_fact, picks)
        return f"Hi, I'm {person}, and I alphabetize my spice rack."
    def question(person, intro):
        asked.append((person, intro))
        return f"{person}, what does that say about you?"
    services.update(
        interview_answer=answer,
        interview_self_intro=self_intro,
        interview_question=question,
        interview_close=lambda person, lines, said: {
            "reaction": "What a start, darling!",
            "entry": {"observation": "Sets the bar high.", "quote": said[-1],
                      "storyline": "Could clash with a slower partner.", "aside": "Watch this one."}},
    )
    return state, services


def run_interviews(mode, fun_fact=None):
    answers, asked, human_prompts = [], [], []
    state, services = services_with_caesar(answers, asked)
    state["island_mode"] = mode
    if fun_fact:
        state["player_fun_fact"] = fun_fact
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
    return state, answers, asked, human_prompts


class CaesarInterviewTests(unittest.TestCase):
    def test_every_mode_is_four_lines_and_the_human_types_once(self):
        for mode in ("quick", "standard"):
            state, answers, _, human_prompts = run_interviews(mode)
            self.assertEqual(host.interview_length(mode), 4)
            self.assertTrue(all(len(lines) == 4 for lines in state["interview_log"].values()), mode)
            self.assertEqual(len(human_prompts), 1)
            for person, lines in state["interview_log"].items():
                speaker = lines[0].split(": ")[0]
                self.assertIn("Hi, I'm", lines[0])
                self.assertTrue(lines[1].startswith("Caesar: "))
                self.assertTrue(lines[2].startswith(speaker + ": "))
                self.assertEqual(lines[3], "Caesar: What a start, darling!")

    def test_caesar_asks_about_the_intro_and_answers_see_it(self):
        state, answers, asked, _ = run_interviews("quick")
        self.assertEqual({person for person, _ in asked}, set(state["players"]))
        for person, intro in asked:
            self.assertEqual(intro, state["interview_self_intros"][person])
            self.assertEqual(state["interview_questions"][person], f"{person}, what does that say about you?")
        for person, earlier in answers:  # each contestant answers knowing what they just said
            self.assertEqual(earlier, [state["interview_log"][person][0]])

    def test_human_intro_comes_from_their_fun_fact_without_typing(self):
        state, _, _, _ = run_interviews("quick", fun_fact="I once won a pie-eating contest")
        self.assertTrue(state["interview_self_intros"]["You"].endswith(", and I once won a pie-eating contest."))
        self.assertEqual(state["intro_answers"]["You"], "My human answer.")

    def test_notebook_has_an_entry_per_contestant_with_metadata(self):
        state, _, _, _ = run_interviews("quick")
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


class SelfIntroTests(unittest.TestCase):
    def test_human_and_contestant_intros_share_one_shape(self):
        with patch.dict(agents.SHOW_NAMES, {"You": "Bella"}):
            self.assertEqual(agents.player_self_intro("Once won a pie-eating contest"),
                             "Hi, I'm Bella, and once won a pie-eating contest.")
            self.assertEqual(agents.player_self_intro("I knit."), "Hi, I'm Bella, and I knit.")
            self.assertEqual(agents.player_self_intro(None, ["funny", "a planner"]),
                             "Hi, I'm Bella, and people say I'm funny and a planner.")
            self.assertEqual(agents.player_self_intro(), "Hi, I'm Bella.")
        with patch.object(agents, "ask_ai", return_value="I collect snow globes."):
            line = agents.agent_self_intro("Villain")
        self.assertTrue(line.startswith("Hi, I'm " + agents.SHOW_NAMES["Villain"]))

    def test_caesar_question_falls_back_when_it_forgets_the_name(self):
        with patch.object(host, "ask_ai", return_value="What is love?"):
            text = host.host_interview_question("Villain", "Hi, I'm Selena, and I run marathons.")
        self.assertIn(host.host_name("Villain"), text)


class NoCutOffTests(unittest.TestCase):
    def test_fit_never_stops_mid_sentence(self):
        self.assertEqual(host._fit("Short and sweet.", 12), "Short and sweet.")
        self.assertEqual(host._fit("Values competence and prefers being in control, especially when "
                                   "others hesitate to take the lead on anything", 12),
                         "Values competence and prefers being in control.")
        self.assertEqual(host._fit("one two three four five six seven eight nine ten", 5), "")

    def test_long_notebook_fields_are_cut_cleanly(self):
        long = ("Sets a high bar for everyone, then quietly watches who can keep up "
                "with her pace across the whole first night")
        with patch("llm.FAKE_AI", False, create=True), patch.object(host, "ask_ai_json", return_value={
                "reaction": "Bold!", "observation": long, "quote": "x",
                "storyline": "Could clash.", "aside": "Hm."}):
            entry = host.host_interview_close("Villain", ["Caesar: Q?"], ["I run things."])["entry"]
        self.assertEqual(entry["observation"], "Sets a high bar for everyone.")  # cut at a clean break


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