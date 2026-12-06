"""Final checks for pairing integration, public context, and clean game starts."""
from copy import deepcopy
import unittest
from unittest.mock import patch

import game
import test_engine as engine_tests
import test_team_adapters as contracts


def fixture():
    state = game.new_game()
    state.update(phase="pairing", interview_bios={"You": "Public bio."},
                 interview_questions={"You": "Public question?"}, intro_answers={"You": "Public answer."},
                 transcript=["Caesar: Public question?", "You: Public answer."],
                 notes={"Villain": ["SECRET-NOTE"]}, confessionals={"Villain": "SECRET-CONFESSION"},
                 opinions={"Villain": {"You": -5}}, player_notebook=[{"private": "SECRET-NOTEBOOK"}])
    services = engine_tests.services()
    services["host_pairs"] = lambda pairs: "The randomly assigned pairs are ready."
    pairs = list(zip(state["players"][::2], state["players"][1::2]))
    return state, services, pairs


class FinalAuditTests(unittest.TestCase):
    def test_valid_pairing_callback_gets_public_context_and_announces_once(self):
        state, services, pairs = fixture()
        calls = []
        def choose(view):
            calls.append(deepcopy(view))
            view["players"].clear()
            view["bios"]["You"] = "Edited copy."
            print("PRIVATE-ADAPTER-DEBUG")
            return {"pairs": pairs, "announcement": "My pair choices are based on your interviews."}
        services["choose_pairs"] = choose
        services["host_pairs"] = lambda pairs: self.fail("No second host call is needed.")
        with patch("sys.stdout") as output:
            game.step(state, services)
            output.write.assert_not_called()
        self.assertEqual(state["pairs"], pairs)
        self.assertEqual(state["pairing_status"], {"source": "host", "reason": None})
        self.assertEqual(len(calls), 1)
        self.assertEqual(set(calls[0]), {"players", "transcript", "player_picks", "bios", "questions", "answers", "names", "notebook", "wishes"})  # notebook = Caesar's public interview notes; wishes = private, Caesar only
        self.assertNotIn("SECRET", repr(calls))
        self.assertEqual(state["interview_bios"]["You"], "Public bio.")
        self.assertEqual(len(state["players"]), 6)
        self.assertNotIn("PRIVATE-ADAPTER-DEBUG", repr(state["events"]))
        self.assertIn("Caesar: My pair choices are based on your interviews.", state["transcript"])

    def test_missing_callback_uses_random_pairs_without_claiming_host_selection(self):
        state, services, _ = fixture()
        game.step(state, services)
        self.assertEqual(state["pairing_status"], {"source": "random", "reason": "adapter_not_connected"})
        self.assertCountEqual([person for pair in state["pairs"] for person in pair], state["players"])

    def test_invalid_pairings_fall_back_to_full_roster(self):
        bad = [None, [], {"pairs": [], "announcement": "Invalid."},
               {"pairs": [["You", "Charmer"]] * 3, "announcement": "Duplicate."},
               {"pairs": [["You", "Charmer"], ["Villain", "Loyalist"], ["Observer", "Invented"]], "announcement": "Wrong roster."},
               {"pairs": ["You", "Charmer", "Villain"], "announcement": "Bad pairs."}]
        for value in bad:
            with self.subTest(value=value):
                state, services, _ = fixture()
                services["choose_pairs"] = lambda view: value
                game.step(state, services)
                self.assertEqual(state["pairing_status"]["reason"], "invalid_adapter_output")
                self.assertCountEqual([person for pair in state["pairs"] for person in pair], state["players"])

    def test_empty_announcement_is_invalid_and_picked_pairs_are_copied(self):
        state, services, pairs = fixture()
        with self.assertRaises(ValueError):
            game.checked_pairing({"pairs": pairs, "announcement": " "}, state["players"])
        source = [list(pair) for pair in pairs]
        checked, text = game.checked_pairing({"pairs": source, "announcement": " Ready. "}, state["players"])
        source[0][0] = "Changed"
        self.assertEqual(checked, pairs)
        self.assertEqual(text, "Ready.")

    def test_explicit_decoder_value_error_falls_back_but_setup_errors_propagate(self):
        state, services, _ = fixture()
        def invalid(view):
            raise ValueError("Invalid AI response.")
        services["choose_pairs"] = invalid
        game.step(state, services)
        self.assertEqual(state["pairing_status"]["reason"], "invalid_adapter_output")
        state, services, _ = fixture()
        def setup_failure(view):
            raise RuntimeError("Model setup needs attention.")
        services["choose_pairs"] = setup_failure
        with self.assertRaises(RuntimeError):
            game.step(state, services)
        self.assertIsNone(state["pairing_status"])

    def test_retry_does_not_reroll_pairs_or_call_selection_twice(self):
        state, services, pairs = fixture()
        calls = []
        services["choose_pairs"] = lambda view: calls.append(True) or {"pairs": pairs, "announcement": "Pairs ready."}
        game.prepare_pairing(state, services)
        original = deepcopy(state["pairs"])
        game.prepare_pairing(state, services)
        game.step(state, services)
        self.assertEqual(calls, [True])
        self.assertEqual(state["pairs"], original)

    def test_random_pairing_is_stable_if_announcement_needs_retry(self):
        state, services, _ = fixture()
        def unavailable(pairs):
            raise RuntimeError("Announcement temporarily unavailable.")
        services["host_pairs"] = unavailable
        previous_transcript = state["transcript"][:]
        with self.assertRaises(RuntimeError):
            game.step(state, services)
        self.assertEqual(state["pairs"], [])
        self.assertEqual(state["transcript"], previous_transcript)
        original = deepcopy(state["_pairing_draft"]["pairs"])
        services["host_pairs"] = lambda pairs: "Pairs ready."
        with patch.object(game, "make_pairs", side_effect=AssertionError("Do not reshuffle.")):
            game.step(state, services)
        self.assertEqual(state["pairs"], original)

    def test_default_team_hooks_connect_the_published_picker_and_match_confirmed_rules(self):
        contracts.TeamAdapterTests.run_contract(self, '''
        assert game.load_services()["choose_pairs"] is adapters.choose_pairs
        quick, standard = host.how_to_play_text(standard=False), host.how_to_play_text(standard=True)
        assert "only their private guesses do" in quick  # a spoken accusation doesn't cost the secret win
        assert "whatever the jury" in quick and "decides" in quick
        assert "immunity" not in quick.lower() + standard.lower()  # explained when Caesar grants it
        assert "NOON TO 4 PM" in quick and "NOON TO 6 PM" in standard
        assert len(host.how_to_play(standard=False)) == len(host.how_to_play(standard=True)) == 3
        ''')

    def test_published_host_picker_uses_one_call_for_selection_and_announcement(self):
        contracts.TeamAdapterTests.run_contract(self, '''
        human.set_player_name("Bella")
        for mode in ("quick", "standard"):
            state = game.new_game(**game.startup_config(mode))
            state.update(phase="pairing", player_partner_wish=None, player_picks=["funny", "a planner", "trusting"],
                         transcript=["Bella: I value teamwork."], notes={"Villain": ["SECRET-NOTE"]},
                         confessionals={"Villain": "SECRET-CONFESSION"})
            chosen = list(zip(state["players"][::2], state["players"][1::2]))
            calls = []
            def response(instructions, prompt, **kwargs):
                calls.append(prompt)
                assert "SECRET" not in prompt
                assert "I value teamwork" in prompt
                assert "funny, a planner and trusting" in prompt
                return {"pairs": [[agents.SHOW_NAMES.get(a, a), agents.SHOW_NAMES.get(b, b)] for a,b in chosen],
                        "announcement": "I paired you from your public interviews. Let the game begin!"}
            services = game.load_services()
            services["host_pairs"] = lambda pairs: (_ for _ in ()).throw(AssertionError("No second announcement call."))
            with patch.object(host, "ask_ai_json", response):
                game.step(state, services)
            assert len(calls) == 1
            assert state["pairs"] == chosen
            assert state["pairing_status"]["source"] == "host"
            assert state["transcript"][-1] == "Caesar: I paired you from your public interviews. Let the game begin!"
        ''')

    def test_published_invalid_host_output_uses_the_existing_random_fallback(self):
        contracts.TeamAdapterTests.run_contract(self, '''
        for raw in (None, {}, {"pairs": [["Abel", "Abel"]], "announcement": "Bad pairs."}):
            state = game.new_game()
            state["phase"] = "pairing"
            state["player_partner_wish"] = None
            services = game.load_services()
            announced = []
            services["host_pairs"] = lambda pairs: announced.append(pairs) or "Fallback pairs ready."
            with patch.object(host, "ask_ai_json", return_value=raw) as picker:
                game.step(state, services)
            assert picker.call_count == 1
            assert len(announced) == 1
            assert state["pairing_status"] == {"source": "random", "reason": "invalid_adapter_output"}
            assert sorted(p for pair in state["pairs"] for p in pair) == sorted(state["players"])
        ''')

    def test_reveal_is_computed_only_after_finish_and_included_in_saved_data(self):
        state = game.new_game(**game.startup_config())
        self.assertIsNone(state["reveal_data"])
        services = engine_tests.full_island_services()
        services["pair_pitch"] = lambda *args: "Our public finalist pitch."
        services["jury_vote"] = lambda *args: 0
        engine_tests.drive(state, services)
        self.assertEqual(state["phase"], "finished")
        data = state["reveal_data"]
        self.assertEqual(len(data["popularity"]), 1)
        self.assertEqual(data["predictions"]["caesar"]["assessed"], 1)
        self.assertEqual(data["predictions"]["player"]["assessed"], 0)
        records = []
        services["save_game"] = lambda record, folder: records.append(deepcopy(record)) or "saved.json"
        game.save_progress(state, services)
        self.assertEqual(records[0]["reveal_data"], data)

    def test_clean_start_has_no_shared_state_from_a_previous_game(self):
        first = game.new_game(**game.startup_config())
        for key in ("player_picks", "player_notebook", "interview_asked", "transcript", "action_notices", "dialogue_log"):
            first[key].append("Previous game data")
        first["intro_answers"]["You"] = "Old answer"
        first["interview_questions"]["You"] = "Old question"
        first["pairing_status"] = {"source": "host"}
        second = game.new_game(**game.startup_config())
        self.assertEqual(second["phase"], "name")
        for key in ("player_picks", "player_notebook", "interview_asked", "transcript", "action_notices", "dialogue_log"):
            self.assertEqual(second[key], [])
        self.assertEqual(second["intro_answers"], {})
        self.assertEqual(second["interview_questions"], {})
        self.assertIsNone(second["pairing_status"])
        self.assertEqual(second["players"], game.QUICK_PLAYERS)