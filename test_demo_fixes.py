"""Regression checks for the team's elimination, immunity and startup feedback."""

import contextlib
import io
import unittest
from unittest.mock import patch

import game
import test_team_adapters as adapter_tests


class DemoFixTests(unittest.TestCase):
    def run_contract(self, body):
        adapter_tests.TeamAdapterTests.run_contract(self, body)

    def test_shared_startup_builds_quick_and_standard_rosters(self):
        for mode, count in (("quick", 6), ("standard", 8)):
            options = game.startup_config(mode, private_visibility="participants", quota_policy="starter")
            state = game.new_game(**options)
            self.assertEqual(len(state["players"]), count)
            self.assertEqual(state["island_mode"], mode)
            self.assertEqual(state["phase"], "name")
            if mode == "quick":
                self.assertIn("Paranoid", state["players"])
                self.assertNotIn("Observer", state["players"])
            else:
                self.assertEqual(len(set(state["players"])), 8)
                self.assertIn("Observer", state["players"])
        self.assertEqual(game.startup_config("standard", private_visibility="participants", quota_policy="both")["players"][-2:],
                         ["Paranoid", "Strategist"])

    def test_default_launcher_uses_confirmed_team_policies(self):
        with patch.object(game, "run_game", return_value={"phase": "finished"}) as run:
            self.assertEqual(game.main([]), 0)
        options = run.call_args.kwargs
        self.assertEqual(options["island_mode"], "quick")
        self.assertEqual(options["private_visibility"], "participants")
        self.assertEqual(options["quota_policy"], "starter")
        self.assertEqual(options, game.startup_config())

    def test_shared_setup_standard_uses_the_same_confirmed_policies(self):
        options = game.startup_config("standard")
        self.assertEqual(len(options["players"]), 8)
        self.assertEqual(options["private_visibility"], "participants")
        self.assertEqual(options["quota_policy"], "starter")

    def test_explicitly_unconfigured_setup_still_fails_clearly(self):
        with self.assertRaisesRegex(ValueError, "startup_config"):
            game.startup_config(private_visibility=None, quota_policy=None)

    def test_official_launcher_uses_island_hour_and_classic_is_explicit(self):
        with patch.object(game, "run_game", return_value={"phase": "finished"}) as run:
            self.assertEqual(game.main(["--private-visibility", "participants", "--quota-policy", "both"]), 0)
            self.assertEqual(run.call_args.kwargs["island_mode"], "quick")
            self.assertEqual(len(run.call_args.kwargs["players"]), 6)
            self.assertEqual(game.main(["--mode", "standard", "--private-visibility", "participants", "--quota-policy", "starter"]), 0)
            self.assertEqual(len(run.call_args.kwargs["players"]), 8)
            self.assertEqual(game.main(["--mode", "classic"]), 0)
            self.assertIsNone(run.call_args.kwargs["island_mode"])

    def test_room_visibility_does_not_override_unaligned_prompts(self):
        with self.assertRaisesRegex(ValueError, "Align"):
            game.startup_config("quick", private_visibility="room", quota_policy="starter")

    def test_launcher_interruption_returns_a_clear_exit_code(self):
        with patch.object(game, "run_game", side_effect=KeyboardInterrupt), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(game.main(["--mode", "classic"]), 130)

    def test_official_quick_and_standard_launchers_complete_with_fake_ai(self):
        self.run_contract('''
        import re
        from pathlib import Path
        def answer(prompt):
            if ("private partner wish" in prompt or "before voting?" in prompt):
                return "skip"
            if "Go? [yes/no]" in prompt:
                return "yes"
            if "name" in prompt.lower():
                return "Bella"
            if "What do you do?" in prompt:
                return "1"
            if "pair home" in prompt:
                return "2"  # send pair 2 home = keep pair 1
            if "Vote for a pair" in prompt:
                return re.search(r"\\[([0-9, ]+)\\]", prompt).group(1).split(",")[0].strip()
            return "I will support my partner."
        for mode in ("quick", "standard"):
            with patch("builtins.input", side_effect=answer), contextlib.redirect_stdout(io.StringIO()):
                code = game.main([] if mode == "quick" else ["--mode", "standard"])
            assert code == 0, mode
        records = [json.loads(p.read_text(encoding="utf-8")) for p in Path("games").glob("*/*.json")]
        assert len(records) == 2
        assert all(row["status"] == "finished" for row in records)
        assert sorted(len(row["cast"]) for row in records) == [6, 8]
        ''')

    def test_caesars_immunity_line_is_displayed_after_validation(self):
        self.run_contract('''
        services = game.load_services()
        state = game.new_game()
        state.update(round=1, phase="round_twist", settings={"twists": True},
                     pairs=[("You", "Charmer"), ("Villain", "Loyalist"), ("Observer", "Chaos Agent")])
        announcement = "Selena and Dylan, tonight your partnership is untouchable!"
        with patch.object(host, "host_choose_twist", return_value={
                "twist": "immunity", "target": "Villain", "prediction": 2, "announcement": announcement}):
            game.step(state, services)
        assert "Caesar: " + announcement in state["events"]
        assert "Game: IMMUNITY: Selena & Dylan" in state["events"]
        assert "prediction" not in " ".join(state["events"]).lower()
        assert state["_host_predictions"][0]["pair_number"] == 2
        ''')

    def test_invalid_host_decision_does_not_publish_its_announcement(self):
        self.run_contract('''
        services = game.load_services()
        state = game.new_game()
        state.update(round=1, phase="round_twist", settings={"twists": True},
                     pairs=[("You", "Charmer"), ("Villain", "Loyalist"), ("Observer", "Chaos Agent")])
        with patch.object(host, "host_choose_twist", return_value={
                "twist": "immunity", "target": "Villain", "prediction": 1, "announcement": "INVALID-ANNOUNCEMENT"}):
            game.step(state, services)
        assert state["blocked_reason"]
        assert not state["immune_pairs"]
        assert "INVALID-ANNOUNCEMENT" not in str(state["events"])
        ''')

    def test_human_immune_vote_is_reprompted_and_not_listed(self):
        self.run_contract('''
        players = ["You", *agents.PERSONALITIES]
        state = game.new_game(players)
        state.update(phase="vote", turn_index=0, waiting_for="vote", immune_pairs=[2],
                     pairs=[("You", "Charmer"), ("Villain", "Loyalist"),
                            ("Observer", "Chaos Agent"), ("Paranoid", "Strategist")])
        services = game.load_services()
        for ranked, entries in ((False, ["3", "4"]), (True, ["3, 2, 4", "4, 2"])):
            human.RANKED_VOTES = ranked
            state.update(phase="vote", turn_index=0, waiting_for="vote", votes={})
            with patch("builtins.input", side_effect=entries), contextlib.redirect_stdout(io.StringIO()) as output:
                ballot = game.read_player_input(state, services)
                game.step(state, services, ballot)
            text = output.getvalue()
            assert "Pair 3: Zayn & Hailey" not in text
            assert "Pair 2: Selena & Dylan" in text and "Pair 4: Justin & Taylor" in text
            assert state["votes"]["You"] == ([3, 1] if ranked else 3)
        ''')

    def test_standard_continues_after_human_elimination_and_accepts_jury_vote(self):
        self.run_contract('''
        services = game.load_services()
        state = game.new_game(**game.startup_config("standard", private_visibility="participants", quota_policy="both"))
        pairs = [("You", "Charmer"), ("Villain", "Loyalist"),
                 ("Observer", "Chaos Agent"), ("Paranoid", "Strategist")]
        services["island_vote"] = lambda actor, view: 1 if actor in view["pairs"][0] else 0
        services["human_vote"] = lambda options, own, pairs=None: next(i for i in options if i != own)
        def action(actor, view, rng=None):
            legal = view["action_options"]
            if legal["start_with"]:
                return {"action": "start", "with": legal["start_with"][0]}
            return {"action": "listen"}
        inputs = []
        def answer(prompt):
            if ("private partner wish" in prompt or "before voting?" in prompt):
                return "skip"
            inputs.append((state["round"], state["waiting_for"]))
            if "Go? [yes/no]" in prompt:
                return "yes"
            if "name" in prompt.lower():
                return "Bella"
            if "pair home" in prompt:
                return "2"  # send pair 2 home = keep pair 1
            if "What do you do?" in prompt:
                return str(len(human.island_menu(island.agent_view(state, "You"))))
            return "I will support my partner."
        raw = {"twist": "none", "target": None, "prediction": 0, "announcement": ""}
        value = game.NO_INPUT
        with patch.object(game, "make_pairs", return_value=pairs), patch.object(agents, "choose_action", side_effect=action), patch.object(host, "host_choose_twist", return_value=raw), patch("builtins.input", side_effect=answer), contextlib.redirect_stdout(io.StringIO()):
            for _ in range(800):
                game.step(state, services, value)
                value = game.NO_INPUT
                assert not state["blocked_reason"], state["blocked_reason"]
                if state["phase"] == "finished":
                    break
                if state["waiting_for"]:
                    value = game.read_player_input(state, services)
            else:
                raise AssertionError("Standard game did not finish.")
        assert "You" in state["eliminated"]
        assert state["jury_votes"]["You"] == 0
        assert len(state["opinion_history"]) == 2
        assert any(round_ == 2 and kind == "jury_vote" for round_, kind in inputs)
        assert not any(round_ == 2 and kind in ("island_action", "island_answer", "island_line", "confess", "vote") for round_, kind in inputs)
        ''')


if __name__ == "__main__":
    unittest.main()