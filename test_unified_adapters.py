"""Contracts for the canonical adapter layer and its two entry points."""

import unittest
from unittest.mock import patch
import test_team_adapters as contract_tests


class UnifiedAdapterTests(unittest.TestCase):
    def run_contract(self, body):
        contract_tests.TeamAdapterTests.run_contract(self, body)

    def test_loader_uses_only_the_canonical_factory(self):
        self.run_contract('''
        with patch.object(adapters, "island_hooks", wraps=adapters.island_hooks) as factory:
            services = game.load_services()
        assert factory.call_count == 1
        assert services["island_action"] is adapters.island_action
        assert services["round_decision"] is adapters.round_decision
        assert services["round_twist"] is None
        assert services["host_prediction"] is None
        assert "team_adapters" not in sys.modules
        assert not hasattr(adapters, "_round_memory")
        ''')

    def test_canonical_hooks_still_support_explicit_engine_overrides(self):
        self.run_contract('''
        services = game.load_services(connect_team=False, hooks=adapters.island_hooks())
        assert services["island_vote"] is adapters.island_vote
        assert services["pair_pitch"] is agents.agent_pair_pitch
        ''')

    def test_invalid_and_cut_actions_are_not_silently_changed_to_stay(self):
        self.run_contract('''
        for value in (None, {"action": "join"}, {"action": "invented"}):
            try:
                adapters.decode_island_action(value)
            except ValueError:
                pass
            else:
                raise AssertionError("Unsupported action was accepted.")
        view = {"action_options": {"stay": True, "move_to": []}}
        with patch.object(agents, "choose_action", return_value={"action": "move", "to": "Beach"}):
            try:
                adapters.island_action("Charmer", view)
            except ValueError:
                pass
            else:
                raise AssertionError("An illegal movement proposal was accepted.")
        ''')

    def test_complete_hidden_batch_uses_one_call_without_filling(self):
        self.run_contract('''
        convo = {"people": ["Charmer", "Villain"], "room": "Beach", "lines": [], "last_speaker": None, "lines_left": 4}
        raw = ["Abel: First.", "Selena: Second.", "Abel: Third.", "Selena: Fourth."]
        with patch.object(agents, "agent_offscreen_convo", return_value=raw) as batch, patch.object(agents, "agent_say", side_effect=forbidden):
            result = adapters.island_offscreen(convo, {})
        assert batch.call_count == 1
        assert [row["speaker"] for row in result] == ["Charmer", "Villain"] * 2
        assert convo["lines"] == []
        ''')

    def test_hidden_private_chat_opener_speaks_like_a_visible_one(self):
        """The same rule both ways: whoever started a private chat opens it (no PASS or END)."""
        import agents
        convo = {"people": ["Charmer", "Villain"], "room": "Beach", "lines": [], "lines_left": 4}
        order = ["Charmer", "Villain", "Charmer", "Villain"]
        seen = {}
        def reply(instructions, question, **kwargs):
            seen["question"] = question
            return {"lines": ["PASS", "Hello?", "Fine.", "PASS"]}
        with patch.object(agents, "ask_ai_json", side_effect=reply):
            lines = agents.agent_offscreen_convo(convo, {}, order=order)
        self.assertIn("Abel started this chat, so their first line must be words", seen["question"])
        self.assertEqual(lines[0], "Abel: ...")
        self.assertEqual(lines[1:], ["Selena: Hello?", "Abel: Fine.", None])
        fire = {"people": ["Charmer", "Villain", "Loyalist"], "room": "Fire Pit", "lines": [], "lines_left": 3}
        with patch.object(agents, "ask_ai_json", return_value={"lines": ["PASS", "Hi.", "PASS"]}):
            self.assertEqual(agents.agent_offscreen_convo(fire, {}, order=["Charmer", "Villain", "Loyalist"]),
                             [None, "Selena: Hi.", None])  # the Fire Pit: even the first speaker may pass

    def test_short_hidden_batch_is_filled_in_order_without_mutating_inputs(self):
        self.run_contract('''
        convo = {"people": ["Charmer", "Villain"], "room": "Beach", "lines": [], "last_speaker": None, "lines_left": 4}
        with patch.object(agents, "agent_offscreen_convo", return_value=["Abel: First."]) as batch, patch.object(agents, "agent_say", side_effect=["Second.", "Third.", "Fourth."]) as line:
            result = adapters.island_offscreen(convo, {})
        assert batch.call_count == 1 and line.call_count == 3
        assert [row["speaker"] for row in result] == ["Charmer", "Villain"] * 2
        assert line.call_args_list[0].args[1]["lines"] == ["Abel: First."]
        assert line.call_args_list[-1].args[1]["lines"][-1] == "Abel: Third."
        assert convo["lines"] == []
        ''')

    def test_hidden_decoder_and_generator_reject_invalid_participants(self):
        self.run_contract('''
        try:
            adapters.island_offscreen({"people": ["You", "Charmer"], "lines_left": 4}, {})
        except ValueError:
            pass
        else:
            raise AssertionError("Human dialogue was generated off-screen.")
        for rows in ([{"speaker": "Unknown", "text": "Hello."}], [{"speaker": "Charmer", "text": " "}]):
            try:
                adapters.decode_island_offscreen(rows)
            except ValueError:
                pass
            else:
                raise AssertionError("Invalid hidden dialogue accepted.")
        ''')

    def test_reflection_retains_julias_history_cap_and_own_private_data(self):
        self.run_contract('''
        view = {"transcript": [f"Line {i}" for i in range(100)],
                "opinions": {"Charmer": {"You": 2}, "Villain": {"You": -5}},
                "notes": {"Charmer": ["OWN"], "Villain": ["OTHER-SECRET"]}}
        with patch.object(agents, "agent_reflect", return_value={"opinions": {}, "note": "Remember."}) as reflect:
            adapters.island_reflect("Charmer", view)
        args = reflect.call_args.args
        assert args[1] == view["transcript"][-40:]
        assert args[3] == ["OWN"] and args[4] == {"You": 2}
        assert "OTHER-SECRET" not in str(args)
        ''')

    def test_failed_ballots_retry_without_reindexing_pairs(self):
        self.run_contract('''
        human.RANKED_VOTES = False
        pairs = [("You", "Charmer"), ("Villain", "Loyalist"), ("Observer", "Chaos Agent"), ("Paranoid", "Strategist")]
        view = {"pairs": pairs, "immune_pairs": [1]}
        with patch.object(agents, "agent_vote", side_effect=[1, 3]) as vote:
            assert adapters.island_vote("Charmer", view) == 3
            assert vote.call_count == 2
            assert vote.call_args.args[2] == pairs
            assert vote.call_args.kwargs["immune_pairs"] == [1]
        with patch.object(agents, "agent_vote", return_value=1) as vote:
            try:
                adapters.island_vote("Charmer", view)
            except ValueError:
                pass
            else:
                raise AssertionError("Immune ballot accepted after retry.")
            assert vote.call_count == 2
        ''')

    def test_same_roster_games_do_not_share_host_predictions(self):
        self.run_contract('''
        pairs = [("You", "Charmer"), ("Villain", "Loyalist"), ("Observer", "Chaos Agent")]
        states = [game.new_game() for _ in range(2)]
        for state in states:
            state.update(round=1, phase="round_twist", settings={"twists": True}, pairs=pairs)
        outputs = [{"twist": "none", "prediction": n} for n in (0, 2)]
        services = game.load_services()
        with patch.object(host, "host_choose_twist", side_effect=outputs) as choose:
            for state in states:
                game.step(state, services)
            assert choose.call_count == 2
            assert states[0]["_host_predictions"][0]["pair_number"] == 0
            assert states[1]["_host_predictions"][0]["pair_number"] == 2
        for state in states:
            assert "prediction" not in " ".join(state["events"]).lower()
        ''')

    def test_quick_uses_prediction_only_without_requesting_a_twist(self):
        self.run_contract('''
        view = {"players": game.DEFAULT_PLAYERS, "pairs": [("You", "Charmer"), ("Villain", "Loyalist"), ("Observer", "Chaos Agent")], "transcript": [], "settings": {"twists": False}}
        with patch.object(host, "host_predict", return_value=2) as predict, patch.object(host, "host_choose_twist", side_effect=forbidden):
            assert adapters.round_decision(view) == {"kind": "none", "prediction": 2}
            assert predict.call_count == 1
        ''')

    def test_web_setup_reuses_terminal_config_and_one_adapter_factory(self):
        self.run_contract('''
        import ast
        from pathlib import Path
        source = ast.parse(Path(game.__file__).with_name("app.py").read_text(encoding="utf-8"))
        function = next(node for node in source.body if isinstance(node, ast.FunctionDef) and node.name == "start_game")
        class Session(dict):
            pass
        session = Session()
        advance = []
        namespace = {"game": game, "llm": llm, "st": types.SimpleNamespace(session_state=session),
                     "run_until_input": lambda value: advance.append(value), "NO_INPUT": game.NO_INPUT}
        exec(compile(ast.Module(body=[function], type_ignores=[]), "app.py", "exec"), namespace)
        for mode, size in (("quick", 6), ("standard", 8)):
            with patch.object(game, "startup_config", wraps=game.startup_config) as setup, patch.object(adapters, "island_hooks", wraps=adapters.island_hooks) as factory:
                namespace["start_game"](mode, True)
            assert setup.call_count == 1 and factory.call_count == 1
            assert len(session["state"]["players"]) == size
            assert session["state"]["island_policies"] == {"private_visibility": "participants", "quota_policy": "starter"}
            assert session["services"]["round_decision"] is adapters.round_decision
        assert len(advance) == 2
        ''')


if __name__ == "__main__":
    unittest.main()