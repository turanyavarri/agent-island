"""Offline checks for memory and save integration with real teammate modules."""

import contextlib
import copy
import io
import json
import os
from pathlib import Path
import random
import re
import sys
import tempfile
from functools import wraps
from unittest.mock import patch
import unittest



def ask_ai(instructions, question, max_tokens=1000):
    if "VOTE:" in question:
        options = re.search(r"these pairs: \[([^\]]+)\]", question)
        return "PRIVATE-VOTE-REASON. VOTE: " + options.group(1).split(",")[0].strip()
    if "Write 1-2 short private notes" in question:
        return "I will remember who trusted me.\nI will watch promises."
    if "private confessional" in question:
        return "PRIVATE-CONFESSIONAL"
    return "Public test dialogue."


def parse_vote(text, options):
    match = re.search(r"VOTE:\s*(\d+)", text)
    vote = int(match.group(1)) if match else None
    return vote if vote in options else None


def ask_ai_json(instructions, question, **kwargs):
    eliminated = re.search(r"The eliminated pair is ([^\n]+)\.\n", question)
    if eliminated:
        return {"announcement": "The votes are in. Goodbye, " + eliminated.group(1) + ".", "used": []}
    raise AssertionError("Configure a JSON response explicitly for this offline test.")


@contextlib.contextmanager
def offline_model_calls():
    """Patch imported call sites temporarily, regardless of test import order."""
    import agents
    import host
    import llm
    with contextlib.ExitStack() as stack:
        for module in (agents, host, llm):
            for name, replacement in (("ask_ai", ask_ai), ("ask_ai_json", ask_ai_json)):
                if hasattr(module, name):
                    stack.enter_context(patch.object(module, name, replacement))
        yield


def offline_services(services):
    """Keep each callback offline without changing other tests' module state."""
    def wrap(callback):
        @wraps(callback)
        def call(*args, **kwargs):
            with offline_model_calls():
                return callback(*args, **kwargs)
        return call
    return {key: wrap(value) if callable(value) else value
            for key, value in services.items()}

import game
import agents
import human


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(offline_model_calls())
        self.folder = tempfile.TemporaryDirectory()
        self.original_cwd = os.getcwd()
        os.chdir(self.folder.name)
        self.services = game.load_services(connect_team=False)
        self.services["human_speak"] = lambda prompt: (
            "1" if "winning pair" in prompt else
            "PRIVATE-HUMAN" if "confessional" in prompt else "Public human turn."
        )
        self.services["human_vote"] = lambda options, own, pairs=None: next(number for number in options if number != own)

    def tearDown(self):
        os.chdir(self.original_cwd)
        self.folder.cleanup()

    def run_quiet(self):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            state = game.run_game(self.services)
        return state, output.getvalue()

    def saved(self):
        paths = list(Path("games").glob("*/*.json"))
        self.assertEqual(len(paths), 1)
        return json.loads(paths[0].read_text(encoding="utf-8"))

    def test_real_memory_adapter_connected(self):
        self.assertIs(self.services["write_notes"], agents.agent_write_notes)

    def test_normal_pause_saves_notes_votes_and_history(self):
        state, output = self.run_quiet()
        record = self.saved()
        self.assertEqual(state["phase"], "final_pitches")
        self.assertEqual(record["status"], "unfinished")
        self.assertEqual(record["stop_reason"], "missing_team_interface")
        self.assertEqual(len(record["notes"]), 5)
        self.assertTrue(all(1 <= len(notes) <= 2 for notes in record["notes"].values()))
        self.assertEqual(len(record["votes"]), 6)
        self.assertEqual(len(record["eliminated"]), 2)
        self.assertEqual(len(record["round_history"]), 1)
        self.assertTrue(Path(state["save_path"]).is_file())
        self.assertNotIn("PRIVATE-", output)
        self.assertNotIn("PRIVATE-", "\n".join(record["transcript"]))

    def test_interruption_saves_partial_game(self):
        def speak(prompt):
            if prompt == "Your turn to talk: ":
                raise KeyboardInterrupt()
            return "Public human turn."
        self.services["human_speak"] = speak
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(KeyboardInterrupt):
            game.run_game(self.services)
        record = self.saved()
        self.assertEqual(record["stop_reason"], "interrupted")
        self.assertEqual(record["phase"], "talk")
        self.assertEqual(record["status"], "unfinished")

    def test_runtime_error_saves_partial_game(self):
        def broken(*args):
            raise RuntimeError("Synthetic failure")
        self.services["speak"] = broken
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
            game.run_game(self.services)
        record = self.saved()
        self.assertEqual(record["error_type"], "RuntimeError")
        self.assertEqual(record["stop_reason"], "error")

    def test_completed_game_saves_finished_record(self):
        self.services.update(
            pair_pitch=lambda pair, transcript: "Public pair pitch.",
            jury_vote=lambda *args: 0,
            break_tie=lambda transcript, pairs, tied, purpose: {"pair_number": tied[0], "reason": "Public test reason."},
        )
        state, _ = self.run_quiet()
        record = self.saved()
        self.assertEqual(state["phase"], "finished")
        self.assertEqual(record["status"], "finished")
        self.assertEqual(record["winner"], list(state["winner"]))

    def test_fast_repeated_games_do_not_overwrite(self):
        first, _ = self.run_quiet()
        second, _ = self.run_quiet()
        self.assertNotEqual(first["save_path"], second["save_path"])
        self.assertEqual(len(list(Path("games").glob("*/*.json"))), 2)
        self.assertEqual(len(first["round_history"]), 1)
        self.assertEqual(len(second["round_history"]), 1)

    def test_save_failure_does_not_mask_game_error(self):
        def broken_turn(*args):
            raise RuntimeError("Original failure")
        def broken_save(*args, **kwargs):
            raise OSError("Synthetic disk failure")
        self.services["speak"] = broken_turn
        self.services["save_game"] = broken_save
        with contextlib.redirect_stdout(io.StringIO()) as output:
            with self.assertRaisesRegex(RuntimeError, "Original failure"):
                game.run_game(self.services)
        self.assertIn("WARNING: Game could not be saved (OSError)", output.getvalue())

    def test_notes_are_forwarded_only_to_their_owner(self):
        state = game.new_game()
        state["pairs"] = game.make_pairs(state["players"])
        state.update(phase="talk", turn_index=1)
        state["notes"] = {"Charmer": ["OWN-NOTE"], "Villain": ["OTHER-SECRET"]}
        captured = []
        def speak(name, transcript, pairs, my_notes=None):
            captured.extend(my_notes)
            return "Public response."
        self.services["speak"] = speak
        game.step(state, self.services)
        self.assertEqual(captured, ["OWN-NOTE"])
        self.assertNotIn("OTHER-SECRET", "\n".join(state["events"]))

    def test_ranked_vote_switch_stays_off(self):
        self.assertIs(human.RANKED_VOTES, False)

    def test_future_final_interfaces_remain_empty(self):
        for name in ("pair_pitch", "jury_vote", "break_tie"):
            self.assertIsNone(self.services[name])

    def test_plain_import_does_not_load_groq(self):
        self.assertNotIn("groq", sys.modules)


class OfflineIsolationTests(unittest.TestCase):
    def test_scoped_fakes_restore_imported_modules(self):
        import host
        import llm
        modules = (agents, host, llm)
        originals = [(module.ask_ai, module.ask_ai_json) for module in modules]
        with offline_model_calls():
            self.assertTrue(all(module.ask_ai is ask_ai for module in modules))
        self.assertEqual(originals, [(module.ask_ai, module.ask_ai_json) for module in modules])
        self.assertIs(sys.modules["llm"], llm)

    def test_callbacks_never_reach_the_live_client(self):
        import host
        import llm
        original = host.ask_ai
        with patch.object(llm, "_call", side_effect=AssertionError("Live client forbidden.")):
            callbacks = offline_services(game.load_services(connect_team=False))
            self.assertIn("noon", callbacks["host_open"](["You", "Charmer"]))  # a fixed script, no model call
            line = callbacks["host_elimination"](("Charmer", "Villain"), [])
            self.assertIn("Abel", line)
            self.assertIn("Selena", line)
        self.assertIs(host.ask_ai, original)


if __name__ == "__main__":
    unittest.main(verbosity=2)