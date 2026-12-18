"""Contract tests against the published modules in isolated fake-AI processes."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = Path(__file__).resolve().parent
BOOT = '''
import sys, types, os, tempfile, random, json, io, contextlib
from unittest.mock import patch
sdk = types.ModuleType("groq")
def forbidden(*args, **kwargs):
    raise AssertionError("A contract test must never create a real AI client.")
sdk.Groq = forbidden
sdk.RateLimitError = type("RateLimitError", (Exception,), {})
sys.modules["groq"] = sdk
dotenv = types.ModuleType("dotenv")
dotenv.load_dotenv = lambda *args, **kwargs: None
sys.modules["dotenv"] = dotenv
os.environ["FAKE_AI"] = "1"
os.environ["FAKE_SEED"] = "7"
import game, agents, host, human, island, llm, adapters
assert llm.FAKE_AI
llm.get_client = forbidden
'''


class TeamAdapterTests(unittest.TestCase):
    def run_contract(self, body, timeout=120):  # slower laptops need the room
        env = dict(os.environ, PYTHONPATH=str(ROOT), FAKE_AI="1")
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run(
                [sys.executable, "-c", BOOT + textwrap.dedent(body)],
                cwd=folder, env=env, text=True, capture_output=True, timeout=timeout,
            )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_classic_real_team_functions_finish_single_and_ranked(self):
        self.run_contract('''
        for ranked in (False, True):
            human.RANKED_VOTES = ranked
            random.seed(9)
            services = game.load_services()
            def answer(prompt):
                if ("private partner wish" in prompt or "before voting?" in prompt):
                    return "skip"
                if "pair home" in prompt:
                    return "2"  # send pair 2 home = keep pair 1
                if "Rank the pairs" in prompt:
                    return "0, 1, 2"
                return "I will support my partner."
            def human_vote(options, own, pairs=None):
                allowed = [i for i in options if i != own]
                return allowed if ranked else allowed[0]
            services["human_speak"] = answer
            services["human_vote"] = human_vote
            with contextlib.redirect_stdout(io.StringIO()):
                state = game.run_game(services)
            assert state["phase"] == "finished", state.get("blocked_reason")
            assert state["winner"] in state["pairs"]
            assert set(state["jury_votes"]) == set(state["eliminated"])
            assert os.path.isfile(state["save_path"])
        ''')

    def test_quick_real_team_functions_finish_and_keep_human_input(self):
        self.run_contract('''
        for ranked in (False, True):
            human.RANKED_VOTES = ranked
            random.seed(7)
            services = game.load_services()
            state = game.new_game(island_mode="quick", private_visibility="participants", quota_policy="both")
            requests = []
            def answer(prompt):
                requests.append(prompt)
                if "What do you do?" in prompt:
                    menu = human.island_menu(island.agent_view(state, "You"))
                    return str(len(menu))
                if "Vote for a pair" in prompt or "Rank the pairs" in prompt:
                    allowed = game.eligible_pairs(state, "You")
                    return ",".join(str(p + 1) for p in allowed) if ranked else str(allowed[0] + 1)
                if ("private partner wish" in prompt or "before voting?" in prompt):
                    return "skip"
                if "pair home" in prompt:
                    return "2"  # send pair 2 home = keep pair 1
                return "I will support my partner."
            value = game.NO_INPUT
            with contextlib.redirect_stdout(io.StringIO()), patch("builtins.input", side_effect=answer):
                for _ in range(600):
                    game.step(state, services, value)
                    value = game.NO_INPUT
                    assert not state["blocked_reason"], state["blocked_reason"]
                    if state["phase"] == "finished":
                        break
                    if state["waiting_for"]:
                        value = game.read_player_input(state, services)
                else:
                    raise AssertionError("Quick game failed to finish.")
            assert requests
            assert state["winner"]
            assert len(state["notes"]) == 5
            assert len(state["opinion_history"]) == 1
            assert len(state["_host_predictions"]) == 1
            assert not state["immune_pairs"]
        ''')

    def test_action_selection_respects_private_engine_menu(self):
        self.run_contract('''
        state = game.new_game()
        state["pairs"] = game.make_pairs(state["players"])
        state["round"] = 1
        island.prepare(state, "quick", private_visibility="participants", quota_policy="both")
        actor = "Charmer"
        view = island.agent_view(state, actor)
        view["action_options"]["start_with"] = []
        view["action_options"]["move_to"] = []
        random.seed(3)
        hooks = adapters.island_hooks()
        for _ in range(100):
            action = hooks["decode_island_action"](hooks["island_action"](actor, view))
            assert action["kind"] in ("stay", "speak"), action
        ''')

    def test_offscreen_uses_real_team_batch_and_strict_decoder(self):
        self.run_contract('''
        state = game.new_game()
        state.update(round=1, pairs=game.make_pairs(state["players"]))
        island.prepare(state, "quick", private_visibility="participants", quota_policy="both")
        convo = {"id": 1, "round": 1, "people": ["Charmer", "Villain"], "room": "Beach",
                 "lines": [], "lines_left": 4, "last_speaker": None}
        services = game.load_services()
        # the game writes hidden chats one line at a time now (each speaker with their own memory),
        # so no batch writer is wired in; the batch adapter itself is still there and still strict
        assert services["island_offscreen"] is None and services["decode_island_offscreen"] is None
        services = dict(services, island_offscreen=adapters.island_offscreen,
                        decode_island_offscreen=adapters.decode_island_offscreen)
        view = island.dialogue_view(state, "Charmer")
        view.update(notes={}, opinions={}, confessionals={})
        result = services["decode_island_offscreen"](services["island_offscreen"](convo, view))
        assert [row["speaker"] for row in result] == ["Charmer", "Villain"] * 2
        assert all(row["text"] for row in result)
        try:
            services["decode_island_offscreen"](["Unknown: invalid"])
        except ValueError:
            pass
        else:
            raise AssertionError("Unknown speaker accepted.")
        ''')

    def test_reflection_and_vote_receive_only_owners_private_data(self):
        self.run_contract('''
        state = game.new_game()
        state.update(round=1, pairs=[("You", "Charmer"), ("Villain", "Loyalist"), ("Observer", "Chaos Agent")])
        island.prepare(state, "quick", private_visibility="participants", quota_policy="both")
        state["notes"] = {"Charmer": ["OWN"], "Villain": ["OTHER-SECRET"]}
        state["_heard"]["Charmer"] = ["HEARD"]
        view = island.agent_view(state, "Charmer")
        services = game.load_services()
        def reflect(actor, heard, others, own_notes=None, my_opinions=None):
            assert heard == ["HEARD"] and own_notes == ["OWN"]
            assert "OTHER-SECRET" not in str((heard, own_notes, my_opinions))
            return {"opinions": {}, "note": "Remember this."}
        with patch.object(agents, "agent_reflect", side_effect=reflect):
            assert services["island_reflect"]("Charmer", view)["note"]
        human.RANKED_VOTES = True
        view["pairs"].append(("Paranoid", "Strategist"))
        view["immune_pairs"] = [1]
        with patch.object(agents, "agent_vote", return_value=[3, 2]) as vote:
            assert services["island_vote"]("Charmer", view) == [3, 2]
            assert vote.call_args.args[2] == view["pairs"]
            assert vote.call_args.kwargs["immune_pairs"] == [1]
        human.RANKED_VOTES = False
        with patch.object(agents, "agent_vote", side_effect=[1, 3]) as vote:
            assert services["island_vote"]("Charmer", view) == 3
            assert vote.call_count == 2
        ''')

    def test_host_combines_prediction_and_immunity_in_one_call(self):
        self.run_contract('''
        services = game.load_services()
        state = game.new_game()
        state.update(round=1, phase="round_twist", settings={"twists": True},
                     pairs=[("You", "Charmer"), ("Villain", "Loyalist"), ("Observer", "Chaos Agent")])
        state["island_mode"] = "quick"
        raw = {"twist": "immunity", "target": "Villain", "prediction": 2, "announcement": "SECRET-PREDICTION"}
        with patch.object(host, "host_choose_twist", return_value=raw) as choose:
            game.step(state, services)
            assert choose.call_count == 1
            assert "confessionals" not in choose.call_args.args[0]
            assert state["immune_pairs"] == [1]
            assert state["_host_predictions"][0]["pair_number"] == 2
            assert "SECRET-PREDICTION" not in str(state["events"])
            game.step(state, services)
            assert choose.call_count == 1
            assert state["phase"] == "partner_chat"
        ''')

    def test_unresolved_policies_pause_before_any_model_call(self):
        self.run_contract('''
        services = game.load_services()
        with patch.object(agents, "ask_ai", side_effect=forbidden), contextlib.redirect_stdout(io.StringIO()):
            state = game.run_game(services, island_mode="quick")
        assert state["stop_reason"] == "missing_team_interface"
        assert not state["transcript"]
        ''')

    def test_human_menu_and_ballot_use_only_legal_choices(self):
        self.run_contract('''
        services = game.load_services()
        state = game.new_game()
        state.update(round=1, pairs=[("You", "Charmer"), ("Villain", "Loyalist"), ("Observer", "Chaos Agent")])
        island.prepare(state, "quick", private_visibility="participants", quota_policy="both")
        state["waiting_for"] = "island_action"
        view = island.agent_view(state, "You")
        menu = human.island_menu(view)
        move_number = next(i for i, (_, a) in enumerate(menu, 1) if a.get("room") == "Beach")
        with patch("builtins.input", side_effect=["999", str(move_number)]), contextlib.redirect_stdout(io.StringIO()):
            assert game.read_player_input(state, services) == {"kind": "move", "room": "Beach"}
        state["waiting_for"] = "vote"
        state["immune_pairs"] = [1]
        with patch("builtins.input", side_effect=forbidden), contextlib.redirect_stdout(io.StringIO()):
            assert game.read_player_input(state, services) == 2
        ''')

    def test_juror_receives_only_own_notes_and_opinions(self):
        self.run_contract('''
        state = game.new_game()
        state["notes"] = {"Charmer": ["OWN"], "Villain": ["OTHER-SECRET"]}
        state["opinions"] = {"Charmer": {"You": 2}, "Villain": {"You": -5}}
        def vote(actor, transcript, pairs, confessional, my_notes=None, my_opinions=None):
            assert my_notes == ["OWN"]
            assert my_opinions == {"You": 2}
            my_opinions["You"] = -5
            return 0
        assert game.call_with_notes(vote, ("Charmer", [], [], "OWN-CONFESSIONAL"), state, "Charmer") == 0
        assert state["opinions"]["Charmer"]["You"] == 2
        ''')

    def test_room_visibility_pauses_until_team_prompts_are_aligned(self):
        self.run_contract('''
        services = game.load_services()
        state = game.new_game(island_mode="quick", private_visibility="room", quota_policy="starter")
        state.update(round=1, pairs=game.make_pairs(state["players"]), phase="island_hour")
        island.prepare(state, "quick", private_visibility="room", quota_policy="starter")
        game.step(state, services)
        assert state["blocked_reason"]
        assert not state["_island"]["actions"]
        ''')


if __name__ == "__main__":
    unittest.main()