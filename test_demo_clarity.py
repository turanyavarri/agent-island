"""Demo guidance, stable casting colors and activity that remains available after scrolling."""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest

import game
import show_words
import screen_extras


def load_function(name, namespace):
    tree = ast.parse(Path(__file__).with_name("app.py").read_text(encoding="utf-8"))
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    exec(compile(ast.Module(body=[node], type_ignores=[]), "app.py", "exec"), namespace)
    return namespace[name]


class Session(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


class DemoClarityTests(unittest.TestCase):
    def test_avatar_colors_survive_eliminations(self):
        state = game.new_game()
        session = Session(state=state)
        color = load_function("avatar_color", {"st": SimpleNamespace(session_state=session),
                              "HUMAN_NAME": "You", "YOU_COLOR": "gold", "AVATAR_COLORS": list(range(20))})
        before = {p: color(p) for p in state["cast"]}
        state["players"] = state["players"][2:]
        state["eliminated"] = state["cast"][:2]
        self.assertEqual(before, {p: color(p) for p in state["cast"]})

    def test_board_keeps_seen_notices_after_scrolling_and_round_changes(self):
        session = Session(seen_notice_lines=[f"Seen notice {i}" for i in range(12)])
        seen = load_function("board_shown", {"st": SimpleNamespace(session_state=session),
                                             "revealed_lines": lambda: ["Abel: Public line."]})
        self.assertEqual(len(seen()), 13)
        self.assertIn("Seen notice 0", seen())
        self.assertNotIn("Unseen private line", seen())

    def test_last_call_has_its_own_required_card_with_mode_rules(self):
        state = game.new_game(**game.startup_config("standard"))
        state.update(round=2, settings={"beats":6, "max_moves":3, "max_convos":2})
        session = Session(state=state, phase_at={12:"last_call"})
        card = load_function("phase_card", {"st": SimpleNamespace(session_state=session),
                    "HUMAN_NAME":"You", "current_phase_start":lambda:12,
                    "show_words":show_words, "screen_extras":screen_extras})
        index, guide = card()
        self.assertEqual(index, 12)
        self.assertEqual(guide["key"], "last_call")
        self.assertTrue(guide["title"])
        self.assertGreaterEqual(len(guide["points"]), 2)

    def test_committed_announcement_survives_rerun_before_feed_delivery(self):
        state = game.new_game()
        state.update(phase="pairing", step_revision=9, events=["Caesar: Official pairs."])
        session = Session(feed=[], phase_at={}, last_call_headers=set())
        drain = load_function("drain_engine_events", {"st":SimpleNamespace(session_state=session),
                    "record_moves":lambda state:None, "screen_extras":screen_extras})
        self.assertEqual(drain(state), 1)
        self.assertEqual(drain(state), 0)
        self.assertEqual(session.feed, [("line", "Caesar: Official pairs.")])

    def test_demo_has_no_timed_or_skip_advancement(self):
        source = Path(__file__).with_name("app.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        self.assertNotIn('key="feed_skip"', source)
        self.assertNotIn('key="pace"', source)
        self.assertNotIn('key="side_next"', source)
        self.assertFalse(any(isinstance(n, ast.Attribute) and n.attr == "fragment" for n in ast.walk(tree)))
        self.assertNotIn("skip_to_my_turn", [n.name for n in tree.body if isinstance(n, ast.FunctionDef)])


if __name__ == "__main__":
    unittest.main()
