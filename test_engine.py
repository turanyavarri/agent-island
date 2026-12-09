"""Offline engine and adapter-boundary checks; no AI credentials required."""

import contextlib
from copy import deepcopy
import io
import random
import unittest

import game
import island
import test_memory_save as offline  # Scoped fake model calls; never a live client.


NAMES = {"Charmer": "Abel", "Villain": "Selena", "Loyalist": "Dylan",
         "Observer": "Zayn", "Chaos Agent": "Hailey",
         "Paranoid": "Justin", "Strategist": "Taylor"}


def services():
    result = offline.offline_services(game.load_services(connect_team=False))
    result["names"] = dict(NAMES)
    result["active_roles"] = set(NAMES)
    result["human_pick_name"] = lambda: "Bella"
    result["human_speak"] = lambda prompt: "2" if "pair home" in prompt else "Public human line."
    result["human_vote"] = lambda options, own, pairs=None: next(i for i in options if i != own)
    result["save_game"] = None
    return result


def full_island_services(hidden=False):
    result = services()
    def action(actor, view):
        clock = view["clock"]
        if clock == 0 and actor in ("Villain", "Loyalist"):
            return {"kind": "move", "room": "Beach"}
        if hidden and clock == 1 and actor == "Villain":
            return {"kind": "start", "target": "Loyalist"}
        return {"kind": "stay"}
    result.update({
        "intro": lambda actor: "Public fake-role introduction.",
        "confess": lambda actor, transcript, pairs, my_notes=None: "Private fake-role confession.",
        "island_action": action,
        "decode_island_action": lambda value: value,
        "human_island_action": lambda view: {"kind": "stay"},
        "island_line": lambda actor, convo, view: "Visible test line.",
        "island_reflect": lambda actor, view: {"opinions": {}, "note": "My private test memory."},
        "decode_island_reflection": lambda value: value,
        "island_vote": lambda actor, view: [i for i, pair in enumerate(view["pairs"])
                                              if actor not in pair and i not in view["immune_pairs"]],
        "decode_island_vote": lambda value: value,
        "host_prediction": lambda transcript, pairs: 0,
        "decode_host_prediction": lambda value: value,
        "round_twist": lambda transcript, pairs: {"kind": "none"},
        "decode_round_twist": lambda value: value,
        "break_tie": lambda transcript, pairs, tied, purpose: {
            "pair_number": tied[0], "reason": "A reason based on public events.",
        },
    })
    return result


def drive(state, adapters):
    answer = game.NO_INPUT
    events = []
    for _ in range(600):
        game.step(state, adapters, answer)
        events.extend(state["events"])
        if state["phase"] == "finished" or state["blocked_reason"]:
            return events
        kind = state["waiting_for"]
        if kind == "name":
            answer = "Bella"
        elif kind == "island_action":
            answer = {"kind": "stay"}
        elif kind == "vote":
            options = game.eligible_pairs(state, "You")
            answer = options if state.get("island_mode") else options[0]
        elif kind == "vote_huddle":
            answer = False
        elif kind == "jury_listen":
            answer = None
        elif kind == "jury_vote":
            answer = 0
        elif kind:
            answer = "Public human turn."
        else:
            answer = game.NO_INPUT
    raise AssertionError("Engine did not stop in 600 actions.")


class EngineTests(unittest.TestCase):
    def test_pairing_covers_roster_and_does_not_mutate_it(self):
        roster = game.DEFAULT_PLAYERS[:]
        pairs = game.make_pairs(roster)
        self.assertEqual(roster, game.DEFAULT_PLAYERS)
        self.assertCountEqual([name for pair in pairs for name in pair], roster)

    def test_single_vote_and_ranked_second_choices(self):
        self.assertEqual(game.count_votes({"a": 1, "b": 1, "c": 0}), 1)
        self.assertEqual(game.vote_result({"a": [0, 1, 2], "b": [1, 2, 0]}, 3)["tied"], [1])
        with self.assertRaises(ValueError):
            game.count_votes({})

    def test_invalid_ballots(self):
        for ballot in (True, -1, 0, "1", [1], [1, 1], [1, "2"]):
            with self.subTest(ballot=ballot), self.assertRaises(ValueError):
                game.validate_ballot(ballot, [1, 2])

    def test_immune_pairs_are_excluded_and_prediction_stays_secret(self):
        state = game.new_game()
        state.update(round=1, settings={"twists": True}, pairs=[("You", "Charmer"),
                     ("Villain", "Loyalist"), ("Observer", "Chaos Agent")])
        game.apply_immunity(state, 1)
        self.assertEqual(game.eligible_pairs(state, "You"), [2])
        with self.assertRaises(ValueError):
            game.record_host_prediction(state, 1)
        game.record_host_prediction(state, 2)
        self.assertEqual(state["events"], [])
        self.assertEqual(state["transcript"], [])
        self.assertEqual(state["_host_predictions"][0]["pair_number"], 2)

    def test_immunity_is_disabled_in_quick(self):
        state = game.new_game()
        state.update(settings=dict(island.SETTINGS["quick"]), pairs=game.make_pairs(state["players"]))
        with self.assertRaises(ValueError):
            game.apply_immunity(state, 0)

    def test_elimination_rejects_invalid_index_without_mutation(self):
        state = game.new_game()
        state["pairs"] = game.make_pairs(state["players"])
        before = deepcopy(state)
        for number in (-1, 3, True):
            with self.assertRaises(ValueError):
                game.eliminate_pair(state, number)
            self.assertEqual(state, before)

    def test_name_selection_keeps_internal_role_key(self):
        state = game.new_game(pick_name=True)
        adapters = services()
        game.step(state, adapters)
        self.assertEqual(state["waiting_for"], "name")
        game.step(state, adapters, "Bella")
        self.assertEqual(state["phase"], "opening")
        self.assertIn("You", state["players"])
        self.assertNotIn("Bella", state["players"])
        self.assertEqual(adapters["names"]["You"], "Bella")

    def test_future_adapters_are_explicit_and_checked(self):
        self.assertIsNone(game.load_services(connect_team=False)["pair_pitch"])
        with self.assertRaises(ValueError):
            game.load_services({"unknown": lambda: None})
        with self.assertRaises(ValueError):
            game.load_services({"pair_pitch": "not callable"})

    def test_missing_final_adapters_pause_without_winner(self):
        state = game.new_game()
        adapters = services()
        events = drive(state, adapters)
        self.assertEqual(len(state["pairs"]), 2)
        self.assertIsNone(state["winner"])
        self.assertIn("pitch", state["blocked_reason"])
        self.assertNotIn("PRIVATE-", "\n".join(events))

    def test_memory_progress_is_one_agent_per_step(self):
        state = game.new_game()
        adapters = services()
        state.update(phase="round_end", pairs=[("You", "Charmer"), ("Villain", "Loyalist")],
                     round_history=[{"pairs": [("You", "Charmer"), ("Villain", "Loyalist"),
                                                ("Observer", "Chaos Agent")]}])
        game.step(state, adapters)
        self.assertEqual(len(state["notes"]), 1)
        self.assertIn("1/5", state["events"][0])
        self.assertEqual(state["phase"], "round_end")

    def test_no_winner_before_all_jurors_vote(self):
        state = game.new_game()
        state.update(phase="final_result", pairs=[("You", "Charmer"), ("Villain", "Loyalist")],
                     eliminated=["Observer", "Chaos Agent"], jury_votes={"Observer": 0})
        with self.assertRaises(ValueError):
            game.step(state, services())
        self.assertIsNone(state["winner"])

    def test_invalid_jury_vote_is_rejected(self):
        state = game.new_game()
        state.update(phase="final_result", pairs=[("You", "Charmer"), ("Villain", "Loyalist")],
                     eliminated=["Observer", "Chaos Agent"],
                     jury_votes={"Observer": True, "Chaos Agent": 1})
        with self.assertRaises(ValueError):
            game.step(state, services())

    def test_jury_tie_waits_for_host_and_validates_host(self):
        state = game.new_game()
        state.update(phase="final_result", pairs=[("You", "Charmer"), ("Villain", "Loyalist")],
                     eliminated=["Observer", "Chaos Agent"], jury_votes={"Observer": 0, "Chaos Agent": 1})
        adapters = services()
        game.step(state, adapters)
        self.assertIn("tie-break", state["blocked_reason"])
        adapters["break_tie"] = lambda *args: {"pair_number": 8, "reason": "Invalid target."}
        with self.assertRaises(ValueError):
            game.step(state, adapters)
        self.assertIsNone(state["winner"])

    def test_quick_island_runs_through_reflection_and_elimination(self):
        state = game.new_game(island_mode="quick", private_visibility="participants", quota_policy="both")
        adapters = full_island_services()
        events = drive(state, adapters)
        self.assertEqual(state["phase"], "final_pitches")
        self.assertEqual(state["clock"], 4)
        self.assertEqual(len(state["notes"]), 5)
        self.assertTrue(all(len(notes) == 1 for notes in state["notes"].values()))
        self.assertEqual(len(state["opinion_history"]), 1)
        self.assertEqual(len(state["round_history"]), 1)
        self.assertEqual(len(state["_host_predictions"]), 1)
        self.assertNotIn("My private test memory.", "\n".join(events))

    def test_missing_policy_and_adapters_never_choose_defaults(self):
        state = game.new_game(island_mode="quick")
        adapters = full_island_services()
        drive(state, adapters)
        self.assertIn("Agree private-room", state["blocked_reason"])
        self.assertEqual(state["convos"], [])
        self.assertIsNone(state["winner"])

    def test_hidden_batch_is_one_call_and_does_not_leak_future_lines(self):
        state = game.new_game(island_mode="quick", private_visibility="participants", quota_policy="both")
        adapters = full_island_services(hidden=True)
        calls = []
        def batch(convo, shared):
            calls.append(convo["id"])
            self.assertEqual(shared["notes"], {})
            self.assertEqual(shared["confessionals"], {})
            return [{"speaker": convo["people"][i % 2], "text": f"HIDDEN-{i}"}
                    for i in range(convo["lines_left"])]
        adapters["island_offscreen"] = batch
        adapters["decode_island_offscreen"] = lambda value: value
        events = drive(state, adapters)
        self.assertEqual(len(calls), 1)
        self.assertNotIn("HIDDEN-", "\n".join(events))
        self.assertNotIn("HIDDEN-", "\n".join(state["transcript"]))
        self.assertEqual(len(state["private_log"]), 1)
        self.assertNotIn("_pending_lines", state["private_log"][0])

    def test_bad_reflection_retries_once_then_keeps_scores(self):
        state = game.new_game(island_mode="quick", private_visibility="participants", quota_policy="both")
        adapters = full_island_services()
        calls = []
        adapters["island_reflect"] = lambda actor, view: calls.append(actor)
        adapters["decode_island_reflection"] = lambda value: "invalid"
        drive(state, adapters)
        self.assertEqual(len(calls), 10)
        self.assertEqual(state["notes"], {})
        self.assertEqual(len(state["opinion_history"]), 1)

    def test_standard_mode_engine_supports_two_rounds_with_fake_roles(self):
        players = game.DEFAULT_PLAYERS + ["Paranoid", "Strategist"]
        state = game.new_game(players, island_mode="standard", private_visibility="participants", quota_policy="both")
        adapters = full_island_services()
        drive(state, adapters)
        self.assertEqual(len(state["round_history"]), 2)
        self.assertEqual(len(state["opinion_history"]), 2)
        self.assertEqual(len(state["_host_predictions"]), 2)
        self.assertEqual(len(state["eliminated"]), 4)

    def test_standard_immunity_is_applied_in_round_one_and_cleared_afterward(self):
        players = game.DEFAULT_PLAYERS + ["Paranoid", "Strategist"]
        state = game.new_game(players, island_mode="standard", private_visibility="participants", quota_policy="both")
        adapters = full_island_services()
        adapters["round_twist"] = lambda transcript, pairs: {"kind": "immunity", "pair_number": 0}
        adapters["host_prediction"] = lambda transcript, pairs: 1
        drive(state, adapters)
        self.assertEqual(state["immune_pairs"], [])
        for row in state["round_history"]:
            self.assertEqual(row["immune_pairs"], [0] if row["round"] == 1 else [])
            if row["round"] == 1:
                self.assertTrue(all(0 not in ballot for ballot in row["votes"].values()))
                self.assertNotEqual(row["eliminated"], row["pairs"][0])

    def test_island_final_can_finish_with_fake_adapters(self):
        state = game.new_game(island_mode="quick", private_visibility="participants", quota_policy="both")
        adapters = full_island_services()
        adapters["pair_pitch"] = lambda pair, transcript: "Public finalist pitch."
        adapters["jury_vote"] = lambda *args: 0
        drive(state, adapters)
        self.assertEqual(state["phase"], "finished")
        self.assertEqual(set(state["jury_votes"]), set(state["eliminated"]))
        self.assertIn(state["winner"], state["pairs"])

    def test_adapter_debug_output_does_not_leak(self):
        state = game.new_game(island_mode="quick", private_visibility="participants", quota_policy="both")
        adapters = full_island_services()
        original = adapters["island_action"]
        def noisy(actor, view):
            print("PRIVATE-ADAPTER-DEBUG")
            return original(actor, view)
        adapters["island_action"] = noisy
        with contextlib.redirect_stdout(io.StringIO()) as output:
            events = drive(state, adapters)
        self.assertNotIn("PRIVATE-ADAPTER-DEBUG", output.getvalue())
        self.assertNotIn("PRIVATE-ADAPTER-DEBUG", "\n".join(events))

    def test_unspoken_cached_lines_are_not_saved(self):
        state = game.new_game()
        state["convos"] = [{"lines": ["Actually spoken."], "_pending_lines": ["Not spoken yet."]}]
        records = []
        adapters = {"save_game": lambda record, folder: records.append(deepcopy(record)) or "example.json"}
        game.save_progress(state, adapters)
        self.assertNotIn("_pending_lines", records[0]["convos"][0])
        self.assertIn("_pending_lines", state["convos"][0])

    def test_invalid_twist_retries_then_applies_no_twist(self):
        state = game.new_game()
        state.update(phase="round_twist", settings={"twists": True},
                     pairs=game.make_pairs(state["players"]))
        adapters = services()
        calls = []
        adapters["round_twist"] = lambda *args: calls.append(1)
        adapters["decode_round_twist"] = lambda value: {"kind": "partner_swap"}
        game.step(state, adapters)
        self.assertEqual(len(calls), 2)
        self.assertEqual(state["immune_pairs"], [])
        self.assertEqual(state["phase"], "prediction")

    def test_invalid_prediction_never_invents_a_pick(self):
        state = game.new_game(island_mode="quick")
        state.update(phase="prediction", round=1, pairs=game.make_pairs(state["players"]))
        adapters = services()
        calls = []
        adapters["host_prediction"] = lambda *args: calls.append(1)
        adapters["decode_host_prediction"] = lambda value: 99
        game.step(state, adapters)
        self.assertEqual(len(calls), 2)
        self.assertEqual(state["_host_predictions"], [])
        self.assertIsNotNone(state["blocked_reason"])

    def test_mixed_ballot_formats_are_rejected_before_recording(self):
        state = game.new_game()
        state.update(phase="vote", turn_index=1,
                     pairs=[("You", "Charmer"), ("Villain", "Loyalist"), ("Observer", "Chaos Agent")],
                     votes={"You": [1, 2]})
        adapters = services()
        adapters["vote"] = lambda *args, **kwargs: 1
        with self.assertRaisesRegex(ValueError, "same format"):
            game.step(state, adapters)
        self.assertEqual(state["votes"], {"You": [1, 2]})


if __name__ == "__main__":
    unittest.main(verbosity=2)
