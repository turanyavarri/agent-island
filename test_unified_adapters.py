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

    def test_reflection_gets_its_whole_memory_and_only_its_own_private_data(self):
        self.run_contract('''
        view = {"transcript": [f"Line {i}" for i in range(100)],
                "opinions": {"Charmer": {"You": 2}, "Villain": {"You": -5}},
                "notes": {"Charmer": ["OWN"], "Villain": ["OTHER-SECRET"]}}
        with patch.object(agents, "agent_reflect", return_value={"opinions": {}, "note": "Remember."}) as reflect:
            adapters.island_reflect("Charmer", view)
        args = reflect.call_args.args
        assert args[1] == view["transcript"]  # all of it now (Julia's call), still only their own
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

class WhoStartedTheChatTests(unittest.TestCase):
    """Hailey invited Julia, then opened with "I'm glad you came over": agents are told who started it."""

    def prompt_for(self, agent, convo):
        import agents
        seen = {}
        def capture(instructions, question, **kwargs):
            seen["q"] = question
            return "Fine."
        with patch.object(agents, "ask_ai", side_effect=capture):
            agents.agent_say(agent, convo, {}, may_pass=True)
        return seen["q"]

    def test_the_inviter_knows_they_started_it_and_the_guest_knows_they_were_invited(self):
        convo = {"people": ["Chaos Agent", "You"], "room": "Hot Tub", "lines": []}
        self.assertIn("You started this chat: you invited", self.prompt_for("Chaos Agent", convo))
        convo = {"people": ["You", "Chaos Agent"], "room": "Hot Tub", "lines": ["Julia: Hi."]}
        q = self.prompt_for("Chaos Agent", convo)
        self.assertIn("started this chat: they invited you and pulled you aside", q)
        self.assertNotIn("started this chat: you invited", q)


class IslandReadTests(unittest.TestCase):
    """THE ISLAND'S READ: after a chat with the player, one short line and a -1/0/+1 change."""

    def ask(self, reply):
        import agents
        seen = {}
        def capture(instructions, question, **kwargs):
            seen["q"] = question
            return reply
        with patch.object(agents, "ask_ai_json", side_effect=capture):
            result = agents.agent_read_on_player("Chaos Agent", ["Island: Julia walks to the Beach."],
                                                 ["Julia: Want to team up?", "Abel: Maybe."], {"You": 1})
        return result, seen["q"]

    def test_a_good_reply_is_kept_and_its_change_clamped(self):
        result, question = self.ask({"read": "Came in hot with that alliance pitch.", "change": 3})
        self.assertEqual(result, {"read": "Came in hot with that alliance pitch.", "change": 1})
        self.assertIn("Julia: Want to team up?", question)  # the chat they just had
        self.assertIn("Island: Julia walks to the Beach.", question)  # their own memory
        self.assertIn("Never mention votes", question)

    def test_votes_and_the_human_question_never_get_out(self):
        for line in ("I'm voting her out tonight.", "Pretty sure she's the human.", "Feels like an AI to me."):
            self.assertIsNone(self.ask({"read": line, "change": 0})[0], line)
        self.assertIsNone(self.ask(None)[0])  # a bad reply: no read, the game goes on
        self.assertIsNone(self.ask({"read": "word " * 30, "change": 0})[0])  # far too long

    def test_the_engine_skips_a_missing_or_bad_read(self):
        import island
        state = {"_island": {"reads_due": [{"actor": "Charmer", "convo_id": 1}]}}
        island.skip_read(state, "Charmer")
        self.assertEqual(state["_island"]["reads_due"], [])


class NoSilentSwitchTests(unittest.TestCase):
    """Julia's game: Dylan said "I'm voting Justin tonight", then "Stay with me on Selena"."""

    def test_a_changed_pick_is_said_plainly(self):
        import agents
        seen = {}
        convo = {"kind": "vote_huddle", "people": ["Villain", "Chaos Agent"], "round": 1,
                 "lines": [f"{agents.SHOW_NAMES['Villain']}: I'm voting Justin tonight."]}
        with patch.object(agents, "ask_ai", side_effect=lambda i, q, **k: seen.setdefault("q", q) and "Fine."):
            agents.agent_partner_line("Villain", convo, {"round": 1, "transcript": [], "notes": {}, "opinions": {}})
        self.assertIn("never name a different target as if it had been your plan all along", seen["q"])

    def test_memory_says_ask_dont_assume_who_talked_to_whom(self):
        import agents
        memory = agents.memory_text(["Island: Dylan pulls Abel aside at the Hammocks."], [])
        self.assertIn("otherwise ask, don't assume", memory)


class PartnersAreOneVoteTests(unittest.TestCase):
    """Julia's Standard game: Abel heard "Dylan" then "Taylor" as a switch; they were partners."""

    def test_the_rules_and_the_check_in_say_a_vote_sends_the_whole_pair_home(self):
        import agents
        self.assertIn("naming one person means voting out both partners", agents.GAME_RULES)
        seen = {}
        convo = {"kind": "vote_huddle", "people": ["You", "Chaos Agent"], "round": 1, "lines": []}
        game = {"round": 1, "transcript": [], "notes": {}, "opinions": {},
                "pairs": [["You", "Chaos Agent"], ["Loyalist", "Observer"]], "immune_pairs": []}
        with patch.object(agents, "ask_ai", side_effect=lambda i, q, **k: seen.setdefault("q", q) and "Fine."):
            agents.agent_partner_line("Chaos Agent", convo, game)
        names = agents.SHOW_NAMES
        self.assertIn(f"{names['Loyalist']} & {names['Observer']}", seen["q"])
        self.assertIn("partners are one choice, not two", seen["q"])
        self.assertEqual(agents.pairs_on_ballot("Chaos Agent", {}), "")  # no pairs known: nothing added
        # Standard's immunity: immune_pairs holds pair numbers
        line = agents.pairs_on_ballot("Chaos Agent", {"pairs": game["pairs"], "immune_pairs": [1]})
        self.assertIn(f"{names['Loyalist']} & {names['Observer']} (immune tonight)", line)


class LastWordTests(unittest.TestCase):
    """Agents know when a message is their last word in the conversation this hour."""

    def prompt_for(self, agent, convo):
        import agents
        seen = {}
        def capture(instructions, question, **kwargs):
            seen["q"] = question
            return "Fine."
        with patch.object(agents, "ask_ai", side_effect=capture):
            agents.agent_say(agent, convo, {}, may_pass=True)
        return seen["q"]

    def test_the_last_line_of_the_chat_asks_no_question(self):
        convo = {"people": ["Villain", "You"], "room": "Beach", "lines": ["Selena: Hi.", "Julia: Hey.", "Selena: So?"],
                 "slots": ["Villain", "You", "Villain", "You"], "slot_index": 3}
        self.assertIn("THIS IS THE LAST LINE OF THIS CHAT", self.prompt_for("Villain", dict(convo, slots=["You", "Villain", "You", "Villain"])))

    def test_your_second_message_is_your_last_word_even_if_they_reply(self):
        convo = {"people": ["Chaos Agent", "You"], "room": "Beach", "lines": ["Hailey: Hi.", "Julia: Hey."],
                 "slots": ["Chaos Agent", "You", "Chaos Agent", "You"], "slot_index": 2}
        q = self.prompt_for("Chaos Agent", convo)
        self.assertIn("THIS IS YOUR LAST MESSAGE IN THIS CONVERSATION THIS HOUR", q)
        self.assertNotIn("THIS IS THE LAST LINE OF THIS CHAT", q)

    def test_a_first_message_gets_no_closing_note(self):
        convo = {"people": ["Chaos Agent", "You"], "room": "Beach", "lines": [],
                 "slots": ["Chaos Agent", "You", "Chaos Agent", "You"], "slot_index": 0}
        q = self.prompt_for("Chaos Agent", convo)
        self.assertNotIn("LAST MESSAGE", q)
        self.assertNotIn("LAST LINE", q)

    def test_the_fire_pits_second_pass_is_everyones_last_word(self):
        order = ["Villain", "Loyalist", "You"]
        convo = {"people": order, "room": "Fire Pit", "kind": "group", "lines": ["Selena: A.", "Dylan: B.", "Julia: C."],
                 "slots": order * 2, "slot_index": 3}
        self.assertIn("LAST MESSAGE IN THIS CONVERSATION", self.prompt_for("Villain", convo))
        self.assertIn("THIS IS THE LAST LINE", self.prompt_for("Villain", dict(convo, slot_index=5, slots=["Loyalist", "You", "Villain"] * 2)))


class FirePitMemoryPromptTests(unittest.TestCase):
    def test_a_fire_pit_speaker_hears_where_the_talk_left_off(self):
        import agents
        seen = {}
        def capture(instructions, question, **kwargs):
            seen["q"] = question
            return "Fine."
        convo = {"people": ["Villain", "Loyalist"], "room": "Fire Pit", "kind": "group", "lines": [],
                 "slots": ["Villain", "Loyalist"] * 2, "slot_index": 0}
        view = {"earlier_here": [{"speaker": "Loyalist", "text": "We should watch Abel.", "heard_by": ["Villain", "Loyalist"], "clock": 0}]}
        with patch.object(agents, "ask_ai", side_effect=capture):
            agents.agent_say("Villain", convo, view, may_pass=True)
        self.assertIn("EARLIER AT THE FIRE PIT", seen["q"])
        self.assertIn("Dylan: We should watch Abel.", seen["q"])
        with patch.object(agents, "ask_ai", side_effect=capture):  # a private chat never gets it
            agents.agent_say("Villain", dict(convo, room="Beach", kind="private"), view, may_pass=True)
        self.assertNotIn("EARLIER AT THE FIRE PIT", seen["q"])


class ImmunityIsCurrentTests(unittest.TestCase):
    """Playtest: in round 2's check-in Taylor said Selena and Dylan were "both immune this round".
    Their immunity was round 1's, and the elimination that ended it never reached her memory."""

    def test_the_check_in_view_says_who_is_immune_now(self):
        import agents
        import round_flow
        state = {"round": 2, "players": ["You", "Strategist", "Villain", "Loyalist"],
                 "pairs": [("You", "Strategist"), ("Villain", "Loyalist")], "immune_pairs": [],
                 "transcript": [], "notes": {}, "opinions": {},
                 "_heard": {"Strategist": ["Game: IMMUNITY: Selena & Dylan"]}}  # an old line, nothing since
        text = agents.game_progress(round_flow.own_view(state, "Strategist"))
        self.assertIn("Nobody has immunity this round", text)
        self.assertNotIn("Immune this round: Selena", text)

    def test_island_views_carry_this_rounds_immunity(self):
        import island
        import test_island
        state = test_island.fixture()
        state["immune_pairs"] = []
        self.assertEqual(island.agent_view(state, "Villain")["immune_pairs"], [])


class JuryTalkWordsTests(unittest.TestCase):
    """Playtest: Taylor said "I'm voting Abel & Justin" meaning they should win, while the player's
    ballot sends a pair home. The jury's talk now says both halves."""

    def test_deliberation_explains_the_send_home_vote(self):
        import agents
        seen = {}
        def capture(instructions, question, **kwargs):
            seen["q"] = question
            return "Fine."
        convo = {"people": ["Strategist", "You"], "lines": []}
        with patch.object(agents, "ask_ai", side_effect=capture):
            agents.agent_deliberation_line("Strategist", convo, {}, [("Charmer", "Paranoid"), ("Villain", "Loyalist")],
                                           ["Abel & Justin: We fought.", "Selena & Dylan: We planned."])
        self.assertIn("SEND ONE finalist pair HOME, and the other pair WINS", seen["q"])
        self.assertIn("never just", seen["q"])


class PlayerIntroStyleTests(unittest.TestCase):
    """The player's intro is told like everyone else's (live AI), from their own fact only."""

    def test_the_fun_fact_is_retold_in_the_same_shape(self):
        import agents, llm
        seen = {}
        def write(instructions, prompt, **kwargs):
            seen["p"] = prompt
            return "Hi, I'm Julia, and I've broken my foot three times, which says plenty about how I commit to things."
        with patch.object(llm, "FAKE_AI", False), patch.object(agents, "ask_ai", side_effect=write), \
                patch.dict(agents.SHOW_NAMES, {"You": "Julia"}):
            line = agents.player_self_intro("I've broken my foot three times", ["Leader", "Talker"])
        self.assertTrue(line.startswith("Hi, I'm Julia, and"))
        self.assertIn("broken my foot three times", seen["p"])
        self.assertIn("don't invent new events", seen["p"])

    def test_without_a_live_ai_or_on_a_bad_reply_it_keeps_the_plain_line(self):
        import agents, llm
        with patch.dict(agents.SHOW_NAMES, {"You": "Julia"}):
            self.assertEqual(agents.player_self_intro("I've broken my foot three times"),
                             "Hi, I'm Julia, and I've broken my foot three times.")  # simulated replies
            with patch.object(llm, "FAKE_AI", False), patch.object(agents, "ask_ai", return_value=""):
                self.assertEqual(agents.player_self_intro("I've broken my foot three times"),
                                 "Hi, I'm Julia, and I've broken my foot three times.")


class DecisionsSeeAllTheirMemoryTests(unittest.TestCase):
    """Votes, reflections and the jury vote get everything the contestant heard, not the last few lines."""

    def capture(self, call):
        import agents
        seen = {}
        def answer(instructions, question, **kwargs):
            seen["q"] = question
            return "VOTE: 0"
        with patch.object(agents, "ask_ai", side_effect=answer), \
                patch.object(agents, "ask_ai_json", side_effect=lambda i, q, **k: seen.update(q=q) or {"opinions": {}, "note": "x"}):
            call()
        return seen["q"]

    def test_the_jury_vote_remembers_the_first_line_of_the_game(self):
        import agents
        heard = ["Abel: The very first promise."] + [f"Zayn: filler {i}" for i in range(60)]
        q = self.capture(lambda: agents.agent_jury_vote("Strategist", heard, [("Charmer", "Paranoid"), ("Villain", "Loyalist")]))
        self.assertIn("The very first promise.", q)

    def test_votes_and_reflections_get_the_whole_memory(self):
        import adapters
        heard = ["Abel: The very first promise."] + [f"Zayn: filler {i}" for i in range(60)]
        view = {"transcript": heard, "pairs": [("Charmer", "Paranoid"), ("Villain", "Loyalist"), ("You", "Strategist")],
                "immune_pairs": [], "opinions": {"Strategist": {"Charmer": 0}}, "notes": {"Strategist": []},
                "confessionals": {"Strategist": ""}}
        self.assertEqual(adapters.heard(view), heard)
        q = self.capture(lambda: adapters.island_reflect("Strategist", view))
        self.assertIn("The very first promise.", q)
