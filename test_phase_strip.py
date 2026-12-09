"""The progress strip at the top lights up a tab for every moment of the game."""

import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).parent


def phase_tabs():
    tree = ast.parse((ROOT / "app.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "PHASE_TABS" for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError("PHASE_TABS not found in app.py")


class PhaseStripTests(unittest.TestCase):
    def test_every_phase_lights_up_a_tab(self):
        covered = {phase for _, phases in phase_tabs() for phase in phases}
        engine = set()
        for path in ROOT.glob("*.py"):
            if not path.name.startswith("test_"):
                engine |= set(re.findall(r'move_to\(state, "([a-z_]+)"', path.read_text(encoding="utf-8")))
        shown = engine | {"last_call", "notebook", "name"}  # the app's own last-call header; the notebook window
        self.assertEqual(shown - covered, set())

    def test_each_phase_has_exactly_one_tab(self):
        seen = [phase for _, phases in phase_tabs() for phase in phases]
        self.assertEqual(len(seen), len(set(seen)))


if __name__ == "__main__":
    unittest.main()
