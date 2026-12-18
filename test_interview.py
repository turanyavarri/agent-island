"""Interview engine and published-interface checks; no paid model calls."""
from copy import deepcopy
import importlib.util
import unittest
from unittest.mock import patch

import game
import test_engine as engine_tests
import test_team_adapters as contracts


def fixture():
    state = game.new_game()
    state.update(phase="intro", player_picks=["funny", "a planner", "trusting"])
    state["notes"] = {"Villain": ["PRIVATE-NOTE"]}
    state["confessionals"] = {"Villain": "PRIVATE-CONFESSION"}
    services = engine_tests.services()
    calls = []
    def questions(players, bios):
        calls.append((players[:], dict(bios)))
        return {person: f"{person}, what should everyone know about you?" for person in players}
    services.update(interview_bio=lambda person, picks: "Public tape: " + ", ".join(picks),
                    interview_questions=questions,
                    interview_answer=lambda person, question: "My interview answer.",
                    intro=lambda person: (_ for _ in ()).throw(AssertionError("Old intro must not run.")))
    return state, services, calls


def finish_intro(state, services):
    for _ in range(40):
        if state["phase"] == "pairing":
            return
        game.step(state, services, "My human answer." if state["waiting_for"] else game.NO_INPUT)
    raise AssertionError("Interview did not finish.")


class InterviewTests(unittest.TestCase):
    def test_interview_order_is_shuffled(self):
        orders = set()
        for _ in range(20):
            state, services, _ = fixture()
            game.step(state, services)
            orders.add(state["interview_order"][0])
        self.assertGreater(len(orders), 1)

    def test_one_question_batch_public_qa_and_no_duplicate_intros(self):
        state, services, calls = fixture()
        finish_intro(state, services)
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(state["transcript"]), 2 * len(state["players"]))
        order = state["interview_order"]  # shuffled, so the human isn't always first
        self.assertEqual(sorted(order), sorted(state["players"]))
        self.assertEqual(state["interview_asked"], order)
        self.assertEqual(set(state["intro_answers"]), set(state["players"]))
        for index, person in enumerate(order):
            self.assertEqual(state["transcript"][2 * index], "Caesar: " + state["interview_questions"][person])
            self.assertEqual(state["transcript"][2 * index + 1],
                             game.show(person, services["names"]) + ": " + state["intro_answers"][person])
        self.assertEqual(len(state["dialogue_log"]), 2 * len(state["players"]))
        self.assertTrue(all(row["scope"] == "public" and row["listeners"] == state["cast"]
                            for row in state["dialogue_log"]))
        self.assertEqual(state["phase"], "pairing")

    def test_human_waiting_and_saved_reentry_do_not_repeat_host_calls(self):
        state, services, calls = fixture()
        with patch.object(game.random, "sample", lambda seq, k: list(seq)[:k]):  # human first, for this test
            game.step(state, services)
        self.assertEqual(len(state["transcript"]), 1)
        self.assertIsNone(state["waiting_for"])
        for _ in range(3):
            game.step(state, services)
            self.assertEqual(state["waiting_for"], "intro")
        state = deepcopy(state)
        game.step(state, services, "My human answer.")
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(state["transcript"]), 2)
        self.assertEqual(state["intro_answers"]["You"], "My human answer.")
        self.assertIsNone(state["waiting_for"])

    def test_host_receives_only_public_bios_and_picks(self):
        state, services, calls = fixture()
        game.step(state, services)
        roster, bios = calls[0]
        self.assertEqual(roster, state["players"])
        self.assertEqual(set(bios), set(roster))
        self.assertIn("funny, a planner, trusting", bios["You"])
        self.assertNotIn("PRIVATE", repr(calls))
        self.assertEqual(state["player_bio"], bios["You"])

    def test_missing_interface_blocks_instead_of_silently_skipping_interviews(self):
        state, services, calls = fixture()
        services["interview_answer"] = None
        game.step(state, services)
        self.assertIn("interview interface", state["blocked_reason"])
        self.assertEqual(calls, [])
        self.assertEqual(state["transcript"], [])

    def test_invalid_picks_or_questions_are_not_published(self):
        for picks in ("funny", ["a"] * 4, [True], [""]):
            state, services, calls = fixture()
            state["player_picks"] = picks
            with self.assertRaises(ValueError):
                game.step(state, services)
            self.assertEqual(calls, [])
        for questions in ({}, {"You": "Question?"}, "not a dictionary"):
            state, services, calls = fixture()
            services["interview_questions"] = lambda *args: questions
            with self.assertRaises(ValueError):
                game.step(state, services)
            self.assertEqual(state["transcript"], [])

    def test_questions_and_answers_are_in_save_snapshot(self):
        state, services, calls = fixture()
        finish_intro(state, services)
        records = []
        services["save_game"] = lambda data, folder: records.append(deepcopy(data)) or "saved.json"
        game.save_progress(state, services)
        self.assertEqual(records[0]["player_picks"], state["player_picks"])
        self.assertEqual(records[0]["interview_questions"], state["interview_questions"])
        self.assertEqual(records[0]["intro_answers"], state["intro_answers"])

    def test_skipped_picks_use_the_existing_public_mystery_bio(self):
        contracts.TeamAdapterTests.run_contract(self, '''
        state = game.new_game()
        state["phase"] = "intro"
        services = game.load_services()
        assert services["interview_question"] is host.host_interview_question
        assert services["interview_self_intro"] is agents.agent_self_intro
        assert services["interview_answer"] is agents.agent_interview_answer
        assert services["interview_bio"] is agents.interview_bio
        prompts = []
        def host_text(instructions, prompt, **kwargs):
            prompts.append(prompt)
            name = prompt.split("Ask ")[1].split(" ONE")[0] if "Ask " in prompt else "Darling"
            return name + ", what makes you a good teammate?"
        state["notes"] = {"Villain": ["PRIVATE-SECRET"]}
        with patch.object(host, "ask_ai", host_text):
            for _ in range(80):
                if state["phase"] == "pairing":
                    break
                game.step(state, services, "I am Bella." if state["waiting_for"] else game.NO_INPUT)
        assert state["phase"] == "pairing"
        assert "A mystery" in state["interview_bios"]["You"]
        assert len(prompts) == len(state["players"])  # one question each, built on the intro
        assert not any("PRIVATE-SECRET" in p for p in prompts)
        assert set(state["interview_questions"]) == set(state["players"])
        assert state["interview_questions"]["Charmer"] == "Abel, what makes you a good teammate?"
        assert len(state["intro_answers"]) == len(state["players"])
        assert all(len(lines) == 4 for lines in state["interview_log"].values())
        ''')

    def test_published_ai_answer_falls_back_to_intro_only_when_needed(self):
        contracts.TeamAdapterTests.run_contract(self, '''
        with patch.object(agents, "ask_ai", return_value=""), patch.object(agents, "agent_intro", return_value="Fallback answer.") as fallback:
            assert agents.agent_interview_answer("Charmer", "Abel, who are you?") == "Fallback answer."
            fallback.assert_called_once_with("Charmer")
        ''')

    @unittest.skipUnless(importlib.util.find_spec("streamlit") and importlib.util.find_spec("pandas"),
                         "Install requirements.txt for the real forms check.")
    def test_three_web_picks_reach_the_host_and_question_is_on_answer_card(self):
        contracts.TeamAdapterTests.run_contract(self, '''
        from streamlit.testing.v1 import AppTest
        import ui_test_steps
        from pathlib import Path
        calls = []
        def question(name, intro, rng=None):
            calls.append((name, intro))
            return f"{agents.SHOW_NAMES.get(name, name)}, what matters to you?"
        with patch.object(host, "host_interview_question", question):
            at = AppTest.from_file(str(Path(game.__file__).with_name("app.py")), default_timeout=20).run()
            ui_test_steps.start_from_welcome(at)
            at.text_input[0].set_value("Bella")
            at.text_input[1].set_value("I once won a pie-eating contest.")
            for radio, value in zip(at.radio, ("She/her", "Funny", "Planner", "Trusting")):  # pronouns, then the picks
                radio.set_value(value)
            next(b for b in at.button if b.label == "Join the island").click().run()
            assert not at.exception, str(at.exception)
            for _ in range(80):  # Click Next is the default pace: read until it's your interview
                buttons = {b.key: b for b in at.button}
                if at.session_state["state"]["waiting_for"] == "intro" and "feed_next" not in buttons \
                        and "phase_card_continue" not in buttons:
                    break
                (buttons.get("phase_card_continue") or buttons["feed_next"]).click().run()
                assert not at.exception, str(at.exception)
            state = at.session_state["state"]
            assert state["waiting_for"] == "intro"
            assert state["player_picks"] == ["funny", "a planner", "trusting"]
            human_intro = dict(calls)["You"]
            assert human_intro.startswith("Hi, I'm Bella, and") and "pie-eating contest" in human_intro  # the fun fact is required now
            assert any(state["interview_questions"]["You"] in item.value for item in at.markdown)
            assert at.text_area[0].label == "Your answer"
            at.text_area[0].set_value("Trust matters to me.")
            next(b for b in at.button if b.label == "Answer Caesar").click().run()
            assert not at.exception, str(at.exception)
            state = at.session_state["state"]
            assert state["intro_answers"]["You"] == "Trust matters to me."
        ''')