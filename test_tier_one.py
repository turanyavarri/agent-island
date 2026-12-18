"""Quick casting, observation notices and auditable save regressions."""

import unittest
from copy import deepcopy

import game
import island
import island_engine
import test_island as rules
import test_team_adapters as contracts


class TierOneTests(unittest.TestCase):
    def test_quick_cast_is_correct_for_both_setup_entry_points(self):
        expected = {"You", "Charmer", "Villain", "Loyalist", "Chaos Agent", "Paranoid"}
        self.assertEqual(set(game.startup_config()["players"]), expected)
        self.assertEqual(set(game.new_game(island_mode="quick")["players"]), expected)
        standard = game.startup_config("standard")["players"]
        self.assertEqual(len(standard), len(set(standard)))
        self.assertEqual(set(standard), expected | {"Observer", "Strategist"})

    def test_move_notices_follow_observation_without_remote_disclosure(self):
        state = rules.fixture()
        state["events"] = []
        rules.order(state, "Villain")
        rules.turn(state, "Villain", {"kind": "move", "room": "Hot Tub"})
        island_engine.flush_notices(state, rules.NAMES)
        self.assertIn("Island: Selena walks from the Fire Pit to the Hot Tub.", state["events"])
        rules.next_beat(state)
        state["events"] = []
        rules.order(state, "Villain")
        rules.turn(state, "Villain", {"kind": "move", "room": "Beach"})
        island_engine.flush_notices(state, rules.NAMES)
        self.assertEqual(state["events"], [])
        self.assertNotIn("Island: Selena walks from the Hot Tub to the Beach.", state["_heard"]["You"])
        self.assertIn("Island: Selena walks from the Hot Tub to the Beach.", state["_heard"]["Villain"])

    def test_pull_aside_and_walk_out_notices_do_not_include_private_lines(self):
        state = rules.place(rules.fixture(), Beach=["You", "Villain", "Loyalist"], Hot_Tub=["Observer"])
        rules.order(state, "Villain")
        rules.turn(state, "Villain", {"kind": "start", "target": "Loyalist"})
        rules.finish_turns(state)
        convo = island.private_of(state, "Villain")
        state["events"] = []
        island_engine.flush_notices(state, rules.NAMES)
        self.assertIn("Island: Selena invites Dylan to a private chat at the Beach.", state["events"])
        self.assertIn("Island: Selena pulls Dylan aside at the Beach.", state["events"])
        island.conversation_line(state, convo, "Villain", island.PASS, rules.NAMES)
        island.conversation_line(state, convo, "Loyalist", island.END, rules.NAMES)
        island_engine.flush_notices(state, rules.NAMES)
        self.assertIn("Island: Dylan leaves the conversation with Selena at the Beach.", state["events"])
        self.assertEqual(convo["lines"], [])
        self.assertNotIn("finish their conversation", " ".join(state["events"]))

    def test_notice_delivery_is_exactly_once(self):
        state = rules.fixture()
        state["events"] = []
        rules.order(state, "Villain")
        rules.turn(state, "Villain", {"kind": "move", "room": "Beach"})
        island_engine.flush_notices(state, rules.NAMES)
        before = deepcopy((state["events"], state["_heard"]))
        island_engine.flush_notices(state, rules.NAMES)
        self.assertEqual((state["events"], state["_heard"]), before)

    def test_only_spoken_lines_enter_the_audience_audit(self):
        state, convo = rules.beach_conversation()
        convo["_pending_lines"] = [{"speaker": "Villain", "text": "NOT-SPOKEN"}]
        island.conversation_line(state, convo, "Villain", "Private actual words.", rules.NAMES)
        self.assertEqual(len(state["dialogue_log"]), 1)
        row = state["dialogue_log"][0]
        self.assertEqual(row["scope"], "private")
        self.assertEqual(row["listeners"], ["Villain", "Loyalist"])
        self.assertEqual(row["text"], "Private actual words.")
        self.assertNotIn("NOT-SPOKEN", str(state["dialogue_log"]))
        before = deepcopy(state["dialogue_log"])
        with self.assertRaises(ValueError):
            island.conversation_line(state, convo, "Villain", "Out of turn", rules.NAMES)
        self.assertEqual(state["dialogue_log"], before)

    def test_fire_pit_and_host_audiences_are_recorded_without_broadcasting_private_data(self):
        state = rules.place(rules.fixture(), Fire_Pit=["You", "Villain", "Charmer"])
        state["events"] = []
        rules.order(state, "Villain", "You")
        rules.turn(state, "Villain", {"kind": "move", "room": "Beach"})
        fire = rules.fire_pit_conversation(state)
        island.conversation_line(state, fire, island.next_speaker(fire), "A public greeting.", rules.NAMES)
        self.assertEqual(state["dialogue_log"][-1]["scope"], "room")
        self.assertNotIn("Villain", state["dialogue_log"][-1]["listeners"])
        game.public_line(state, "Caesar", "The next round begins.")
        self.assertEqual(state["dialogue_log"][-1]["scope"], "public")
        self.assertEqual(state["dialogue_log"][-1]["listeners"], state["cast"])

    def test_app_history_uses_the_same_notices_without_duplicates(self):
        contracts.TeamAdapterTests.run_contract(self, '''
        import ast
        from pathlib import Path
        import screen_extras
        tree = ast.parse(Path(game.__file__).with_name("app.py").read_text(encoding="utf-8"))
        function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "record_moves")
        class Session(dict):
            __getattr__ = dict.__getitem__
            __setattr__ = dict.__setitem__
        state = game.new_game()
        state.update(round=1, pairs=game.make_pairs(state["players"]))
        island.prepare(state, "quick", private_visibility="participants", quota_policy="starter")
        island.move(state, "Villain", "Beach")
        session = Session(moves=[], notice_cursor=0, services=game.load_services())
        namespace = {"st": types.SimpleNamespace(session_state=session), "human": human,
                     "island": island, "screen_extras": screen_extras, "HUMAN_NAME": "You"}
        exec(compile(ast.Module(body=[function], type_ignores=[]), "app.py", "exec"), namespace)
        namespace["record_moves"](state)
        namespace["record_moves"](state)
        assert len(session.moves) == 1
        assert session.moves[0]["visible"]
        # Shown in Julia's turn-notice words (show_words.TURN_NOTICES), built from the same engine notice
        assert session.moves[0]["text"] == screen_extras.notice_line(state["action_notices"][0], agents.SHOW_NAMES)
        ''')

    def test_new_saved_game_can_be_evaluated_without_inventing_missing_data(self):
        contracts.TeamAdapterTests.run_contract(self, '''
        import evaluate
        from pathlib import Path
        services = game.load_services()
        services["human_speak"] = lambda prompt: "skip" if ("private partner wish" in prompt or "before voting?" in prompt) else "yes" if "Go? [yes/no]" in prompt else "2" if "pair home" in prompt else "I will support my partner."
        services["human_vote"] = lambda options, own, pairs=None: next(i for i in options if i != own)
        services["human_island_action"] = lambda view: {"kind": "stay"}
        options = game.startup_config()
        options["pick_name"] = False
        with contextlib.redirect_stdout(io.StringIO()):
            state = game.run_game(services, **options)
        record = json.loads(Path(state["save_path"]).read_text(encoding="utf-8"))
        report = evaluate.evaluate_game(record)
        assert record["ai_mode"] == "fake"
        assert record["dialogue_log"]
        assert report["votes_follow_feelings"]["assessed_votes"] == 5
        assert report["host_predictions"]["assessed"] == 1
        assert report["privacy"]["status"] != "unavailable"
        ''')


if __name__ == "__main__":
    unittest.main()