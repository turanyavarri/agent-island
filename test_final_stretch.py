"""Final-stretch rules and private-context checks, using deterministic services."""
from copy import deepcopy
import unittest
from unittest.mock import patch

import game
import island
import round_flow
import evaluate
import agents
import test_engine as legacy
import test_team_adapters as contracts
from notebook import save_player_notebook


def services(guess="wrong"):
    hooks = legacy.full_island_services()
    hooks["island_action"] = lambda actor, view: {"kind": "stay"}
    hooks["island_vote"] = lambda actor, view: next(i for i, pair in enumerate(view["pairs"])
                                                   if actor not in pair and i not in view["immune_pairs"])
    hooks["choose_pairs"] = lambda view: {"pairs": list(zip(view["players"][::2], view["players"][1::2])), "announcement": "The pairs are ready."}
    hooks["partner_line"] = lambda actor, convo, view: "A private partner plan."
    hooks["deliberation_line"] = lambda *args: "Our jury discussion."
    hooks["pick_spokesperson"] = lambda pair, lines: {"spokesperson": pair[0], "announcement": "A spokesperson."}
    def human_guess(actor, heard, cast, number, kind, notes):
        target = "You" if guess == "correct" else next(p for p in cast if p not in (actor, "You"))
        return {"guesser": actor, "round": number, "kind": kind,
                "guess": None if guess == "invalid" else target, "why": "My own private reasoning."}
    hooks["guess_human"] = human_guess
    hooks["human_ever_named"] = agents.human_ever_named
    hooks["round_decision"] = lambda view: {"kind": "immunity" if view["settings"]["twists"] else "none",
                                             "pair_number": 1, "prediction": 0}
    hooks["pair_pitch"] = lambda *args: "Our finalist pitch."
    hooks["jury_vote"] = lambda *args, **kwargs: 0
    return hooks


def drive(mode="quick", guess="wrong", force_eliminate_human=False, spy=None, watch=True, listen=None):
    state = game.new_game(**game.startup_config(mode))
    hooks = services(guess)
    if force_eliminate_human:
        hooks["island_vote"] = lambda actor, view: next(i for i, pair in enumerate(view["pairs"])
                                                      if actor not in pair and i not in view["immune_pairs"])
    value = game.NO_INPUT
    waits = []
    for _ in range(800):
        game.step(state, hooks, value)
        if spy:
            spy(state)
        if state["blocked_reason"]:
            raise AssertionError(state["blocked_reason"])
        if state["phase"] == "finished":
            return state, waits
        kind = state["waiting_for"]
        if kind:
            waits.append(kind)
        value = game.NO_INPUT
        if kind == "name":
            value = "Bella"
        elif kind == "vote_huddle":
            value = False
        elif kind == "notebook":
            value = None
        elif kind == "jury_listen":
            value = listen  # a pair to listen in on before the vote, or None
        elif kind == "jury_watch":
            value = watch  # True keeps watching the same room; a room name moves the juror's eye
        elif kind == "jury_vote":
            value = 0
        elif kind == "vote":
            value = game.eligible_pairs(state, "You")[0]
        elif kind == "island_action":
            value = {"kind": "stay"}
        elif kind:
            value = "My own public or private line."
    raise AssertionError("Flow did not finish.")


class FinalStretchTests(unittest.TestCase):
    def test_quick_full_flow_has_no_human_confessional_and_has_all_guesses(self):
        state, waits = drive()
        self.assertNotIn("confess", waits)
        self.assertIn("partner_line", waits)
        self.assertIn("notebook", waits)
        self.assertEqual(len(state["human_guesses"]), 10)
        self.assertEqual(len(state["required_guesses"]), 10)
        self.assertTrue(state["secret_win"])
        self.assertEqual(state["winner"], ("You",))
        self.assertEqual(len(state["jury_winner"]), 2)
        self.assertEqual(state["reveal_data"]["detection"]["named"], False)
        self.assertNotIn("You", state["confessionals"])

    def test_one_correct_guess_anywhere_prevents_secret_win(self):
        state, _ = drive(guess="correct")
        self.assertFalse(state["secret_win"])
        self.assertTrue(state["human_named"])
        self.assertEqual(state["winner"], state["jury_winner"])

    def test_invalid_guess_cannot_award_secret_win(self):
        state, _ = drive(guess="invalid")
        self.assertIsNone(state["human_named"])
        self.assertFalse(state["secret_win"])
        self.assertEqual(state["winner"], state["jury_winner"])
        self.assertTrue(all(row["guess"] is None for row in state["human_guesses"]))

    def test_eliminated_human_keeps_notebook_watch_and_individual_jury_vote(self):
        state, waits = drive("standard", force_eliminate_human=True)
        self.assertIn("You", state["round_history"][0]["eliminated"])
        self.assertIn("jury_watch", waits)
        self.assertIn("jury_vote", waits)
        self.assertEqual(len(state["player_notebook"]), 2)
        self.assertEqual(state["winner"], ("You",))
        self.assertEqual(len(state["jury_spokespeople"]), 2)
        debate = [c for c in state["pair_chats"] if c["kind"] == "jury_debate"]
        self.assertEqual(len(debate), 1)
        self.assertEqual(len(debate[0]["lines"]), 4)
        finalists = {p for pair in state["pairs"] for p in pair}
        for convo in state["pair_chats"]:
            if convo["kind"].startswith("jury"):
                self.assertTrue(set(convo["people"]) <= set(state["eliminated"]))
                self.assertTrue(finalists <= set(convo["listeners"]))
        expected = sum(sum(p != "You" for pair in r["pairs"] for p in pair) for r in state["round_history"]) + len(state["cast"]) - 1
        self.assertEqual(len(state["human_guesses"]), expected)

    def test_partner_chats_alternate_four_lines_and_cost_no_allowance(self):
        state, _ = drive("standard")
        chats = [row for row in state["pair_chats"] if row["kind"] == "partner"]
        self.assertEqual(len(chats), 7)  # Four pairs, then three pairs.
        for chat in chats:
            self.assertEqual(len(chat["lines"]), 4)
            self.assertEqual(chat["listeners"], chat["people"])
            for index, line in enumerate(chat["lines"]):
                self.assertTrue(line.startswith(legacy.NAMES.get(chat["people"][index % 2], "Bella") + ": "))
        self.assertTrue(all(v == 2 for v in state["convos_left"].values()))

    def test_the_partner_opens_round_one_then_it_is_a_coin_flip(self):
        firsts = set()
        for _ in range(12):
            state, _ = drive("standard")
            with_human = [row for row in state["pair_chats"] if "You" in row["people"] and row["lines"]]
            opening = next(row for row in with_human if row["kind"] == "partner" and row["round"] == 1)
            self.assertEqual(opening["people"][-1], "You")
            self.assertFalse(opening["lines"][0].startswith("Bella: "))
            firsts.update(row["people"][0] == "You" for row in with_human if row is not opening)
        self.assertEqual(firsts, {True, False})  # later chats: sometimes the human starts, sometimes not

    def test_the_pairs_before_a_vote_have_a_ballot_heading(self):
        seen = []
        def spy(state):
            if state["phase"] == "vote" and not seen:
                seen.extend(state["events"])
        drive("quick", spy=spy)
        at = seen.index(game.BALLOT_HEADING)
        self.assertTrue(seen[at + 1].startswith("Pair 1: "))  # the heading sits right above the pairs

    def test_partner_context_excludes_other_private_notes_guesses_and_coaching(self):
        state = game.new_game()
        state.update(notes={"Charmer": ["OWN"], "Villain": ["OTHER-SECRET"]},
                     opinions={"Charmer": {"You": 2}, "Villain": {"You": -5}},
                     human_guesses=[{"guess": "You"}], player_notebook=[{"secret": "NOTEBOOK"}])
        view = round_flow.own_view(state, "Charmer")
        self.assertEqual(view["notes"], {"Charmer": ["OWN"]})
        # own data plus public facts only (who's in, the pairs, this round's immunity)
        self.assertEqual(set(view), {"notes", "opinions", "transcript", "round", "players", "pairs", "immune_pairs"})
        self.assertNotIn("OTHER-SECRET", repr(view))
        self.assertNotIn("NOTEBOOK", repr(view))
        view["notes"]["Charmer"].append("CHANGE")
        self.assertEqual(state["notes"]["Charmer"], ["OWN"])

    def test_starting_rooms_cover_roster_balance_and_separate_partners(self):
        for mode in ("quick", "standard"):
            state = game.new_game(**game.startup_config(mode))
            state["pairs"] = list(zip(state["players"][::2], state["players"][1::2]))
            round_flow.seed_opinions(state)
            rooms = round_flow.starting_rooms(state)
            self.assertCountEqual([p for group in rooms.values() for p in group], state["players"])
            self.assertLessEqual(max(map(len, rooms.values())) - min(map(len, rooms.values())), 1)
            location = {p: room for room, people in rooms.items() for p in people}
            self.assertTrue(all(location[a] != location[b] for a, b in state["pairs"]))

    def test_round_two_cannot_receive_immunity_even_with_stale_settings(self):
        state = game.new_game(**game.startup_config("standard"))
        state.update(round=2, settings={"twists": True}, pairs=list(zip(state["players"][::2], state["players"][1::2])))
        with self.assertRaises(ValueError):
            game.apply_immunity(state, 0)
        state["features"] = {"starting_rooms": True}
        round_flow.seed_opinions(state)
        island.prepare(state, "standard", private_visibility="participants", quota_policy="starter")
        self.assertFalse(state["settings"]["twists"])

    def test_notebook_window_is_independent_and_open_to_an_eliminated_human(self):
        state = game.new_game(**game.startup_config())
        original = [("You", "Charmer"), ("Villain", "Loyalist"), ("Chaos Agent", "Paranoid")]
        state.update(phase="notebook", round=1, players=state["players"][2:], pairs=original[1:],
                     round_history=[{"pairs": original}], _island={"stage": "done"})
        row = save_player_notebook(state, None)
        self.assertEqual(row["partner"], "Charmer")
        self.assertTrue(row["skipped"])
        self.assertEqual(row["round"], 1)

    def test_guess_reason_is_not_reused_in_a_contestants_private_context(self):
        from test_island import fixture
        state = fixture()
        state["features"] = {"detection": True}
        state["confessionals"]["Charmer"] = "SECRET-GUESS-REASON"
        state["human_guesses"] = [{"guess": "You", "why": "SECRET-GUESS-REASON"}]
        state["player_notebook"] = [{"private": "PLAYER-ONLY"}]
        view = island.agent_view(state, "Charmer")
        self.assertEqual(view["confessionals"], {"Charmer": ""})
        self.assertNotIn("SECRET-GUESS-REASON", repr(view))
        self.assertNotIn("PLAYER-ONLY", repr(view))

    def test_guess_context_contains_only_heard_lines_and_own_notes(self):
        state = game.new_game(**game.startup_config())
        state.update(round=1, _heard={"Charmer": ["HEARD"]}, notes={"Charmer": ["OWN"], "Villain": ["OTHER"]})
        hooks = services()
        calls = []
        def guess(*args):
            calls.append(args)
            return {"round": 1, "guesser": "Charmer", "kind": "confessional", "guess": "Villain", "why": "Reason."}
        hooks["guess_human"] = guess
        round_flow.collect_guess(state, hooks, "Charmer", "confessional")
        round_flow.collect_guess(state, hooks, "Charmer", "confessional")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1], ["HEARD"])
        self.assertEqual(calls[0][-1], ["OWN"])
        self.assertEqual(state["events"], [])
        self.assertEqual(state["transcript"], [])

    def test_evaluation_counts_recorded_outcomes_and_valid_completion(self):
        state, _ = drive(guess="wrong")
        report = evaluate.detection_metrics(state)
        self.assertEqual(report["detection_rate"], 0)
        self.assertTrue(report["secret_win"])
        self.assertTrue(report["completed"])
        self.assertEqual(report["invalid_output_rate"], 0)
        invalid, _ = drive(guess="invalid")
        bad = evaluate.detection_metrics(invalid)
        self.assertGreater(bad["invalid_output_rate"], 0)
        self.assertFalse(bad["secret_win"])

    def test_opening_roll_call_does_not_preserve_human_first_order(self):
        state = game.new_game()
        hooks = legacy.services()
        calls = []
        hooks["host_open"] = lambda players: calls.append(players) or "Welcome everyone."
        with patch.object(game.random, "sample", side_effect=lambda people, count: list(reversed(people))):
            game.step(state, hooks)
        self.assertEqual(calls[0], list(reversed(state["cast"])))
        self.assertEqual(state["cast"][0], "You")  # Storage order is not exposed as speaking order.

    def test_spokesperson_retry_does_not_add_a_fifth_line_or_duplicate_archive(self):
        state = game.new_game()
        state.update(phase="jury_deliberation", round=1,
                     _pair_chat={"queue": [("Charmer", "Villain")], "index": 0, "stage": "jury_pair",
                                 "current": {"people": ["Charmer", "Villain"], "lines": ["A", "B", "C", "D"],
                                             "round": 1, "kind": "jury_pair", "id": 1}})
        hooks = services()
        hooks["pick_spokesperson"] = lambda *args: (_ for _ in ()).throw(RuntimeError("Temporary failure"))
        with self.assertRaises(RuntimeError):
            round_flow.advance(state, hooks, game.NO_INPUT)
        self.assertEqual(len(state["_pair_chat"]["current"]["lines"]), 4)
        self.assertEqual(state["pair_chats"], [])
        hooks["pick_spokesperson"] = lambda *args: {"spokesperson": "Charmer"}
        round_flow.advance(state, hooks, game.NO_INPUT)
        self.assertEqual(len(state["pair_chats"]), 1)
        round_flow.advance(state, hooks, game.NO_INPUT)
        self.assertEqual(state["phase"], "jury_vote")

    def test_reveal_rejects_unfinished_games(self):
        from reveal_screen import render
        with self.assertRaises(ValueError):
            render(game.new_game(), {})

    def test_missing_required_guess_does_not_turn_into_a_secret_win(self):
        state = game.new_game(**game.startup_config())
        state.update(phase="final_guesses", round=1, turn_index=4,
                     pairs=[("Villain", "Loyalist"), ("Chaos Agent", "Paranoid")],
                     winner=("Villain", "Loyalist"), jury_winner=("Villain", "Loyalist"),
                     required_guesses=[{"round": 1, "guesser": "Charmer", "kind": "confessional"}])
        game.step(state, services())
        self.assertEqual(state["phase"], "finished")
        self.assertIsNone(state["human_named"])
        self.assertFalse(state["secret_win"])

    def test_last_call_is_public_exactly_once_per_round_at_the_correct_hour(self):
        import show_words
        state, _ = drive("standard")
        last_call = [row for row in state["dialogue_log"] if row["text"] in show_words.CAESAR_LINES["last_call"]]
        starting = [row for row in state["dialogue_log"] if row["text"] in show_words.CAESAR_LINES["starting_rooms"]]
        self.assertEqual(len(last_call), 2)
        self.assertTrue(all(row["clock"] == 5 for row in last_call))
        self.assertEqual(len(starting), 2)
        self.assertTrue(all(row["scope"] == "public" for row in last_call + starting))

    def test_a_self_guess_is_invalid_even_if_a_callback_returns_one(self):
        state = game.new_game(**game.startup_config())
        state["round"] = 1
        hooks = services()
        hooks["guess_human"] = lambda *args: {"round": 1, "guesser": "Charmer", "kind": "final", "guess": "Charmer", "why": "Me."}
        round_flow.collect_guess(state, hooks, "Charmer", "final")
        self.assertIsNone(state["human_guesses"][0]["guess"])

    def test_internal_pair_numbers_do_not_leak_into_the_public_tie_line(self):
        state = game.new_game()
        state["pairs"] = [("You", "Charmer"), ("Villain", "Loyalist"), ("Observer", "Chaos Agent")]
        hooks = legacy.services()
        hooks["break_tie"] = lambda *args: {"pair_number": 0, "reason": "Pair 0 are going home."}
        game.host_tie_break(state, hooks, {"tied": [0, 1]}, "eliminate")
        self.assertNotIn("Pair 0", state["transcript"][-1])
        self.assertIn("Charmer" if "Charmer" not in hooks["names"] else hooks["names"]["Charmer"], state["transcript"][-1])

    def test_host_invalid_tie_is_retried_then_blocks_not_randomized(self):
        contracts.TeamAdapterTests.run_contract(self, '''
        pairs = [("You", "Charmer"), ("Villain", "Loyalist")]
        with patch.object(host, "ask_ai_json", return_value={}) as reply, patch.object(host.random, "choice", side_effect=AssertionError("No coin flip")):
            assert host.host_break_tie([], pairs, [0, 1], "win") is None
            assert reply.call_count == 2
        ''')
