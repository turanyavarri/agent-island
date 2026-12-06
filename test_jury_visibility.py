"""Jury notices follow their original round; the map reveals activity, not words."""
import ast
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import casting_board
import island
import island_engine
import test_island


class JuryVisibilityTests(unittest.TestCase):
    def state(self):
        state = test_island.fixture()
        state["players"].remove("You")
        for people in state["rooms"].values():
            if "You" in people:
                people.remove("You")
        state["eliminated"] = ["You"]
        state["round_history"] = [{"round": 1, "eliminated": ["You", "Charmer"]}]
        state["round"] = 2
        state["events"] = []
        state["_heard"]["You"] = []
        state["_notice_cursor"] = 0
        return state

    def notice(self, round_, visible=None):
        return {"round": round_, "clock": 1, "kind": "start", "people": ["Villain", "Loyalist"],
                "room": "Beach", "visible_to": visible or ["Villain", "Loyalist"]}

    def test_backlogged_hidden_notices_do_not_unlock_after_elimination(self):
        state = self.state()
        state["action_notices"] = [self.notice(1)]
        island_engine.flush_notices(state, test_island.NAMES)
        self.assertEqual(state["events"], [])
        self.assertEqual(state["_heard"]["You"], [])
        self.assertFalse(casting_board.human_can_see(state, state["action_notices"][0]))

    def test_next_round_notices_are_delivered_once_without_private_words(self):
        state = self.state()
        state["action_notices"] = [self.notice(2)]
        island_engine.flush_notices(state, test_island.NAMES)
        self.assertEqual(len(state["events"]), 1)
        self.assertIn("Selena", state["events"][0])
        self.assertEqual(state["_heard"]["You"], state["events"])
        island_engine.flush_notices(state, test_island.NAMES)
        self.assertEqual(len(state["events"]), 1)
        island_engine._show_line(state, "PRIVATE CHAT WORDS", "Beach")
        self.assertNotIn("PRIVATE CHAT WORDS", state["events"])

    def test_previously_observed_notice_remains_authorized(self):
        state = self.state()
        state["action_notices"] = [self.notice(1, ["You", "Villain", "Loyalist"])]
        island_engine.flush_notices(state, test_island.NAMES)
        self.assertEqual(len(state["events"]), 1)
        self.assertEqual(len(state["_heard"]["You"]), 1)

    def test_jury_map_keeps_all_rooms_without_allowing_actions(self):
        state = self.state()
        state["waiting_for"] = "jury_watch"
        tree = ast.parse(Path(__file__).with_name("app.py").read_text(encoding="utf-8"))
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "show_island")
        rendered = []
        st = SimpleNamespace(session_state=SimpleNamespace(state=state),
                             container=lambda **kw: nullcontext(), markdown=lambda *a, **kw: None,
                             columns=lambda n: [nullcontext() for _ in range(n)])
        namespace = {"st": st, "island": island, "HUMAN_NAME": "You",
                     "room_card": lambda state, room, mine, actions, talking: rendered.append((room, mine, actions)),
                     "players_turn": lambda: False}
        exec(compile(ast.Module(body=[function], type_ignores=[]), "app.py", "exec"), namespace)
        with patch.object(island, "agent_view", side_effect=AssertionError("Jurors cannot act.")):
            namespace["show_island"]()
        self.assertEqual([r[0] for r in rendered], list(island.ROOMS))
        self.assertTrue(all(not mine and actions == [] for _, mine, actions in rendered))


if __name__ == "__main__":
    unittest.main()
