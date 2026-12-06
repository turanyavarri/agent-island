"""Atomic steps, slow/empty model retries, elimination order and private vote huddles."""
from copy import deepcopy
import json
import ast
from pathlib import Path
from types import SimpleNamespace
import threading
import unittest
from unittest.mock import patch

import game
import host
import llm
import round_flow
import test_engine
import test_vote_ties


class ReliabilityTests(unittest.TestCase):
    def test_delayed_empty_pairing_retry_commits_once_under_repeated_next(self):
        state = game.new_game()
        state.update(phase="pairing", player_partner_wish=None)
        services = test_engine.services()
        services["choose_pairs"] = lambda view: host.host_pick_pairs(view["players"], view["transcript"])
        entered, release = threading.Event(), threading.Event()
        calls, errors = [], []
        names = host.SHOW_NAMES
        pairs = list(zip(state["players"][::2], state["players"][1::2]))
        answer = json.dumps({"pairs": [[names.get(a,a), names.get(b,b)] for a,b in pairs],
                             "announcement": "Your official pairs are ready."})
        def model(*args):
            calls.append(1)
            if len(calls) == 1:
                entered.set()
                if not release.wait(5):
                    raise AssertionError("The test never released the delayed model.")
                return "", 0, 0, False
            return answer, 0, 0, False
        def worker():
            try:
                game.step(state, services, expected_revision=0)
            except BaseException as error:
                errors.append(error)
        with patch.object(llm, "FAKE_AI", False), patch.object(llm, "_call", model), patch.object(llm, "log_tokens"), patch.object(llm.time, "sleep"), patch.object(host, "ask_ai_json", llm.ask_ai_json):
            thread = threading.Thread(target=worker)
            thread.start()
            self.assertTrue(entered.wait(5))
            try:
                for _ in range(8):
                    with self.assertRaises(game.StepBusy):
                        game.step(state, services, expected_revision=0)
                self.assertEqual(state["pairs"], [])
                self.assertEqual(state["transcript"], [])
            finally:
                release.set()
                thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(len(calls), 2)
        self.assertEqual(state["pairs"], pairs)
        self.assertEqual(len([line for line in state["transcript"] if line.startswith("Caesar:")]), 1)
        with self.assertRaises(game.StepBusy):
            game.step(state, services, expected_revision=0)

    def test_web_paths_share_one_nonblocking_session_gate(self):
        tree = ast.parse(Path(__file__).with_name("app.py").read_text(encoding="utf-8"))
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run_engine")
        entered, release = threading.Event(), threading.Event()
        calls = []
        def advance(answer, one_line):
            calls.append((answer, one_line))
            entered.set()
            if not release.wait(5):
                raise AssertionError("The test never released the web runner.")
        namespace = {"st": SimpleNamespace(session_state={}), "threading": threading, "_run_engine": advance}
        exec(compile(ast.Module(body=[function], type_ignores=[]), "app.py", "exec"), namespace)
        run = namespace["run_engine"]
        thread = threading.Thread(target=run, args=(game.NO_INPUT, True))
        thread.start()
        self.assertTrue(entered.wait(5))
        try:
            for one_line in (True, False, True, False):
                run(game.NO_INPUT, one_line)
        finally:
            release.set()
            thread.join(5)
        self.assertEqual(len(calls), 1)
        self.assertFalse(namespace["st"].session_state["engine_gate"].locked())

    def test_interrupted_half_step_is_discarded_and_can_be_retried(self):
        state = game.new_game()
        original = deepcopy(state)
        def interrupted(pending, services, value):
            pending["transcript"].append("HALF-FINISHED QUESTION")
            pending["pairs"] = [("You", "Charmer")]
            raise KeyboardInterrupt()
        with patch.object(game, "_step", interrupted):
            with self.assertRaises(KeyboardInterrupt):
                game.step(state, {})
        self.assertEqual(state, original)
        game.step(state, test_engine.services())
        self.assertEqual(state["step_revision"], 1)
        self.assertNotIn("HALF-FINISHED QUESTION", state["transcript"])

    def test_vote_totals_precede_tie_reason_farewell_and_elimination(self):
        state, services = test_vote_ties.tied_state()
        services["break_tie"] = lambda *a: {"pair_number": 1, "reason": "My tied-pair decision."}
        game.step(state, services)
        events = state["events"]
        self.assertTrue(events[0].startswith("Vote totals:"))
        self.assertIn("tied", events[1])
        self.assertEqual(events[2], "Caesar: My tied-pair decision.")
        self.assertEqual(events[3], "Caesar: A farewell to the eliminated pair.")
        self.assertTrue(events[4].startswith("ELIMINATED:"))

    def test_non_tie_totals_also_precede_farewell(self):
        state, services = test_vote_ties.tied_state()
        state["votes"]["Observer"] = 0
        game.step(state, services)
        self.assertTrue(state["events"][0].startswith("Vote totals:"))
        self.assertEqual(state["events"][1], "Caesar: A farewell to the eliminated pair.")
        self.assertTrue(state["events"][2].startswith("ELIMINATED:"))


class HuddleTests(unittest.TestCase):
    def run_huddle(self, accept):
        state = game.new_game(**game.startup_config())
        state.update(phase="vote_huddle", round=1, pairs=[("You","Charmer"),("Villain","Loyalist"),("Observer","Chaos Agent")],
                     _pair_chat={"queue": [("You","Charmer"),("Villain","Loyalist"),("Observer","Chaos Agent")], "index": 0, "current": None, "stage": "vote_huddle"},
                     moves_left={"You":2}, convos_left={"You":2})
        services = test_engine.services()
        services["partner_line"] = lambda *a: "PRIVATE HUDDLE LINE"
        supplied = game.NO_INPUT
        for _ in range(60):
            game.step(state, services, supplied)
            if state["phase"] == "vote":
                break
            kind = state["waiting_for"]
            supplied = accept if kind == "vote_huddle" else "My private line." if kind == "vote_huddle_line" else game.NO_INPUT
        else:
            self.fail("Huddle never reached the ballot.")
        return state

    def test_all_pairs_chat_privately_without_consuming_allowances(self):
        state = self.run_huddle(True)
        self.assertEqual(len(state["pair_chats"]), 3)
        for convo in state["pair_chats"]:
            self.assertEqual(len(convo["lines"]), 4)
            self.assertEqual(convo["listeners"], convo["people"])
        self.assertNotIn("PRIVATE HUDDLE", repr(state["transcript"]))
        self.assertEqual(state["convos_left"]["You"], 2)
        self.assertEqual(state["moves_left"]["You"], 2)
        self.assertEqual(state["votes"], {})

    def test_human_can_skip_but_ai_pairs_still_chat(self):
        state = self.run_huddle(False)
        human = next(c for c in state["pair_chats"] if "You" in c["people"])
        self.assertTrue(human["skipped"])
        self.assertEqual(human["lines"], [])
        self.assertTrue(all(len(c["lines"]) == 4 for c in state["pair_chats"] if "You" not in c["people"]))


if __name__ == "__main__":
    unittest.main()
