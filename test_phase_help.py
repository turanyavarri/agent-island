"""Just-in-time help: Caesar's phase cards, his helping hand, and contestants grounded in the real vote count."""
import unittest

import agents
import casting_board
import show_words

NAMES = {"You": "jittt", "Charmer": "Abel", "Villain": "Selena", "Loyalist": "Dylan",
         "Chaos Agent": "Hailey", "Paranoid": "Justin"}


def island(**extra):
    state = {"phase": "island_hour", "clock": 0, "settings": {"beats": 4}, "eliminated": [], "immune_pairs": [],
             "pairs": [("Charmer", "Loyalist"), ("Chaos Agent", "Villain"), ("Paranoid", "You")],
             "rooms": {"Fire Pit": [], "Beach": [], "Hot Tub": [], "Hammocks": []}, "convos": [],
             "moves_left": {"You": 1}, "convos_left": {"You": 1}}
    state.update(extra)
    return state


class PhaseCardTests(unittest.TestCase):
    def test_every_card_has_rules_for_the_moment(self):
        for phase, key in show_words.PHASE_WORDS_KEY.items():
            if key is None:
                continue
            guide = show_words.phase_guide(phase)
            self.assertTrue(guide["title"], phase)
            self.assertIsInstance(guide["points"], list)
        self.assertEqual(set(show_words.PHASE_INTROS), set(show_words.YOUR_JOB))

    def test_island_time_card_fits_the_mode_and_round(self):
        quick = show_words.phase_guide("island_hour")
        self.assertEqual(quick["title"], "Round 1 · Island Time")
        self.assertTrue(any("1 move and 1 private chat" in p for p in quick["points"]))
        self.assertTrue(any("At 3 pm it's last call" in p for p in quick["points"]))
        second = show_words.phase_guide("island_hour", standard=True, round_number=2,
                                        settings={"beats": 6, "max_moves": 2, "max_convos": 2})
        self.assertTrue(any("are back" in p for p in second["points"]))
        self.assertTrue(any("2 moves and 2 private chat invitations" in p for p in second["points"]))
        self.assertFalse(any("are back" in p for p in show_words.phase_guide("island_hour", standard=True)["points"]))

    def test_vote_card_mentions_immunity_only_when_there_is_one(self):
        plain = " ".join(show_words.phase_guide("vote")["points"])
        immune = " ".join(show_words.phase_guide("vote", immune_pair=True)["points"])
        self.assertNotIn("immune", plain)
        self.assertIn("immune pair", immune)

    def test_the_confessional_card_says_why_you_dont_do_one(self):
        guide = show_words.phase_guide("confessionals")
        self.assertIn("vote is next", guide["text"])
        self.assertTrue(any("don't do one" in p for p in guide["points"]))

    def test_finalists_and_jurors_get_their_own_lines(self):
        juror = show_words.phase_guide("final_pitches")
        finalist = show_words.phase_guide("final_pitches", finalist=True)
        self.assertNotEqual(juror["points"], finalist["points"])


class LastLineTests(unittest.TestCase):
    def test_the_player_is_told_before_their_last_line(self):
        self.assertIn("2 lines left", show_words.lines_left_note(2))
        self.assertIn("last line", show_words.lines_left_note(1))
        self.assertNotIn("skip", " ".join(show_words.PHASE_POINTS["partner_huddle"]).lower())  # the check-in isn't optional


class HelpingHandTests(unittest.TestCase):
    def test_it_reads_the_map_and_your_allowances(self):
        state = island(rooms={"Fire Pit": ["You", "Charmer", "Loyalist"], "Beach": [], "Hot Tub": [],
                              "Hammocks": ["Paranoid", "Villain", "Chaos Agent"]})
        line = casting_board.helping_hand(state, NAMES)
        self.assertIn("Fire Pit with Abel and Dylan", line)
        self.assertIn("Your partner Justin is at the Hammocks", line)
        state = island(clock=1, rooms={"Fire Pit": [], "Beach": ["You", "Villain"], "Hot Tub": [], "Hammocks": []})
        self.assertIn("Selena is here with you", casting_board.helping_hand(state, NAMES))

    def test_a_quiet_fire_pit_gets_an_icebreaker_until_someone_speaks(self):
        rooms = {"Fire Pit": ["You", "Charmer"], "Beach": [], "Hot Tub": [], "Hammocks": []}
        quiet = casting_board.helping_hand(island(round=1, rooms=rooms, dialogue_log=[]), NAMES)
        self.assertIn("break the ice", quiet)
        self.assertIn("Once everyone has taken their turn", quiet)  # the talking comes after the turns
        said = [{"room": "Fire Pit", "round": 1, "clock": 0, "speaker": "Abel", "text": "Hi."}]
        talking = casting_board.helping_hand(island(round=1, rooms=rooms, dialogue_log=said), NAMES)
        self.assertNotIn("break the ice", talking)
        self.assertIn("Fire Pit with Abel", talking)

    def test_last_call_and_a_chat_in_progress(self):
        self.assertIn("Last call", casting_board.helping_hand(island(clock=3), NAMES))
        state = island(clock=1, rooms={"Beach": ["You", "Villain"]}, convos=[{"people": ["You", "Villain"]}])
        self.assertIn("talking with Selena", casting_board.helping_hand(state, NAMES))
        invited = island(clock=1, rooms={"Beach": ["You", "Villain"]},
                         convos=[{"people": ["Villain", "You"], "status": "pending"}])
        self.assertIn("Selena wants a private chat", casting_board.helping_hand(invited, NAMES))
        mine = island(clock=1, rooms={"Beach": ["You", "Villain"]}, convos=[{"people": ["You", "Villain"], "status": "pending"}])
        self.assertIn("you get the invitation back", casting_board.helping_hand(mine, NAMES))

    def test_the_ballot_hint_lists_only_legal_pairs(self):
        line = casting_board.helping_hand(island(phase="vote", immune_pairs=[0]), NAMES)
        self.assertIn("Pair 2 (Hailey & Selena)", line)
        self.assertNotIn("Abel", line)  # immune
        self.assertNotIn("Pair 3", line)  # your own pair

    def test_it_never_names_your_partner_before_the_pairs_are_announced(self):
        self.assertNotIn("Justin", casting_board.helping_hand(island(phase="pairing"), NAMES))

    def test_it_never_leaks_secrets(self):
        state = island(opinions={"Villain": {"You": -5}}, confessionals={"Villain": "SECRET"},
                       human_guesses=[{"guesser": "Villain", "guess": "You"}])
        for phase in ("intro", "pairing", "partner_chat", "island_hour", "notebook", "confessionals",
                      "vote", "elimination", "final_pitches", "jury_deliberation", "jury_vote", "finished"):
            line = casting_board.helping_hand(dict(state, phase=phase), NAMES) or ""
            for secret in ("SECRET", "Villain", "Loyalist", "Charmer", "Paranoid", "-5"):
                self.assertNotIn(secret, line, phase)

    def test_jurors_get_jury_help(self):
        line = casting_board.helping_hand(island(phase="island_hour", eliminated=["You", "Paranoid"]), NAMES)
        self.assertIn("jury", line)


class GroundingTests(unittest.TestCase):
    def test_contestants_know_how_many_votes_really_happened(self):
        self.assertIn("No elimination vote has happened yet", agents.game_progress({"round": 1}))
        self.assertIn("1 elimination vote has happened", agents.game_progress({"round": 2}))
        self.assertEqual(agents.game_progress({}), "")  # no round in the view: say nothing rather than guess

    def test_island_and_partner_lines_are_told_the_real_count(self):
        from unittest.mock import patch
        seen = []
        with patch.object(agents, "ask_ai", side_effect=lambda i, q, **k: seen.append(q) or "Hi."):
            agents.agent_say("Charmer", {"people": ["Charmer", "Villain"], "room": "Hammocks", "lines": []},
                             {"round": 1, "pairs": []})
            agents.agent_partner_line("Charmer", {"people": ["Charmer", "Loyalist"], "lines": [], "round": 1}, {})
        self.assertTrue(all("No elimination vote has happened yet" in q for q in seen))
        self.assertEqual(len(seen), 2)

    def test_contestants_decide_for_themselves_whether_to_walk_out(self):
        from unittest.mock import patch
        import llm
        weights = {"listen": 1, "say": 1, "start": 1, "join": 1, "leave": 1, "move": 1}
        convo = {"id": 2, "people": ["You", "Charmer"], "lines": [], "room": "Hot Tub"}
        game = {"convos": [convo], "rooms": {"Hot Tub": ["You", "Charmer"]}, "opinions": {}}
        legal = {"stay": True, "leave": True, "invited_by": "You"}  # Julia invited Abel: his turn
        asked = []
        with patch.object(llm, "FAKE_AI", False), patch.dict(agents.SHOW_NAMES, {"You": "Julia"}):
            for reply, expected in (("LEAVE", "leave"), ("STAY", "listen"), ("hmm", "listen")):
                with patch.object(agents, "ask_ai", side_effect=lambda i, q, **k: asked.append(q) or reply):
                    self.assertEqual(agents.choose_from_options("Charmer", game, legal, weights)["action"], expected)
        self.assertIn("Julia just pulled you aside", asked[0])

    def test_anyone_at_the_fire_pit_may_stay_quiet_but_a_private_chat_is_opened_by_its_inviter(self):
        from unittest.mock import patch
        seen = []
        with patch.object(agents, "ask_ai", side_effect=lambda i, q, **k: seen.append(q) or "PASS"):
            fire = agents.agent_say("Charmer", {"people": ["Charmer", "Villain"], "room": "Fire Pit", "lines": []},
                                    {"round": 1, "pairs": []}, may_pass=True)
            chat = agents.agent_say("Charmer", {"people": ["Charmer", "Villain"], "room": "Hammocks", "lines": []},
                                    {"round": 1, "pairs": []}, may_pass=True)
        self.assertEqual(fire, "PASS")
        self.assertIn("reply with exactly PASS", seen[0])
        self.assertNotIn("reply with exactly PASS", seen[1])
        self.assertNotEqual(chat, "PASS")  # the inviter's opening words, never a pass

    def test_a_turn_never_includes_talking(self):
        # Talking happens after everyone's turn (the Fire Pit conversation, private chats),
        # so an AI's turn is only ever stay, move or start a private chat.
        weights = {"listen": 1, "say": 50, "start": 1, "join": 1, "leave": 1, "move": 1}
        game = {"convos": [], "rooms": {"Fire Pit": ["Loyalist", "Paranoid"], "Beach": []}, "opinions": {}}
        legal = {"stay": True, "move_to": ["Beach"], "start_with": [], "invited_by": None, "leave": False}
        picks = {agents.choose_from_options("Loyalist", game, legal, weights)["action"] for _ in range(60)}
        self.assertLessEqual(picks, {"listen", "move"})
        self.assertNotIn("say", picks)

    def test_finalists_pitch_from_their_own_memories_to_a_named_jury(self):
        from unittest.mock import patch
        seen = []
        with patch.object(agents, "ask_ai", side_effect=lambda i, q, **k: seen.append(q) or "We showed up."):
            agents.agent_pair_pitch(("Loyalist", "Chaos Agent"), ["Caesar: Final!"],
                                    heard=["Dylan: Babe, I keep my word."], jurors=["Paranoid", "Villain"])
        self.assertIn("Dylan: Babe, I keep my word.", seen[0])
        self.assertIn("voted out: Justin and Selena", seen[0])

    def test_the_human_guess_never_forgets_the_introductions(self):
        from unittest.mock import patch
        import llm
        seen = []
        heard = ["Justin: Hi, I'm Justin, and I move a lot."] + [f"Abel: line {i}" for i in range(80)]
        with patch.object(llm, "FAKE_AI", False), \
                patch.object(agents, "ask_ai", side_effect=lambda i, q, **k: seen.append(q) or "Hm. HUMAN: Abel"):
            agents.agent_guess_human("Villain", heard, ["You", "Charmer", "Paranoid", "Villain"], 2)
        self.assertIn("Hi, I'm Justin", seen[0])

    def test_a_partner_who_already_named_a_pick_moves_on_instead_of_repeating_it(self):
        from unittest.mock import patch
        seen = []
        first = {"people": ["Charmer", "You"], "lines": [], "round": 1, "kind": "vote_huddle"}
        second = dict(first, lines=["Abel: I'm voting for Taylor.", "Julia: I'll back you."])
        with patch.object(agents, "ask_ai", side_effect=lambda i, q, **k: seen.append(q) or "Thanks."):
            agents.agent_partner_line("Charmer", first, {})
            agents.agent_partner_line("Charmer", second, {})
        self.assertIn("Say who you plan to vote to send home", seen[0])
        self.assertIn("Don't repeat your pick or your reasons", seen[1])
        self.assertNotIn("Say who you plan to vote to send home", seen[1])
        self.assertTrue(all(agents.NO_REPEAT in q for q in seen))

    def test_only_the_last_line_is_told_nobody_can_answer(self):
        from unittest.mock import patch
        seen = []
        lines = ["Abel: one.", "Justin: two.", "Abel: three."]
        with patch.object(agents, "ask_ai", side_effect=lambda i, q, **k: seen.append(q) or "Hi."):
            for so_far in (lines[:1], lines):
                agents.agent_partner_line("Charmer", {"people": ["Charmer", "Loyalist"], "lines": so_far,
                                                      "round": 1, "kind": "vote_huddle"}, {})
            for left in (2, 1):
                agents.agent_say("Charmer", {"people": ["Charmer", "Villain"], "room": "Hammocks",
                                             "lines": lines[:4 - left], "lines_left": left}, {"round": 1, "pairs": []})
            agents.agent_deliberation_line("Charmer", {"people": ["Charmer", "Loyalist"], "lines": lines},
                                           {}, [], [], "pair")
        told = ["THIS IS THE LAST LINE" in q for q in seen]
        self.assertEqual(told, [False, True, False, True, True])

    def test_the_pre_vote_check_in_knows_the_vote_is_next(self):
        from unittest.mock import patch
        seen = []
        with patch.object(agents, "ask_ai", side_effect=lambda i, q, **k: seen.append(q) or "Hi."):
            agents.agent_partner_line("Charmer", {"people": ["Charmer", "Loyalist"], "lines": [], "round": 1,
                                                  "kind": "vote_huddle"}, {})
            agents.agent_partner_line("Charmer", {"people": ["Charmer", "Loyalist"], "lines": [], "round": 1}, {})
        huddle, strategy = seen
        self.assertIn("the moment it ends, everyone goes to the bonfire and votes", huddle)
        self.assertIn("Name one person", huddle)
        self.assertNotIn("bonfire", strategy)  # the start-of-round chat is still before Island Time



class NotepadMemoryTests(unittest.TestCase):
    """Contestants reread their own growing notepad before they speak."""

    def test_the_notepad_keeps_everything_they_were_part_of_and_every_note(self):
        heard = ["Selena: Hi, I'm Selena, and I run a book club.", "Caesar: Bold!"] + \
                [f"Abel: line {i}" for i in range(50)]
        text = agents.memory_text(heard, ["Note one.", "Note two.", "Note three."], exclude=["Abel: line 49"])
        self.assertIn("Hi, I'm Selena", text)  # the intro survives however long the game gets
        self.assertIn("Abel: line 48", text)
        self.assertNotIn("Abel: line 49", text)  # already in the current conversation
        self.assertIn("Abel: line 5\n", text)  # nothing drops off: everything they were part of (Julia's call)
        self.assertIn("- Note one.", text)  # every note, not just the last two
        self.assertEqual(agents.memory_text([], []), "")

    def test_island_lines_see_their_own_earlier_chat_but_not_anyone_elses(self):
        import island
        from unittest.mock import patch
        from test_island import beach_conversation, NAMES as ISLAND_NAMES
        state, first = beach_conversation()
        island.conversation_line(state, first, "Villain", "MY-EARLIER-SECRET with Dylan.", ISLAND_NAMES)
        state["_heard"]["Charmer"].append("Somebody: OTHER-PRIVATE-CHAT")
        view = island.dialogue_view(state, "Villain")
        self.assertIn("MY-EARLIER-SECRET", " ".join(view["memory"]["heard"]))
        self.assertNotIn("OTHER-PRIVATE-CHAT", repr(view["memory"]))
        seen = []
        with patch.object(agents, "ask_ai", side_effect=lambda i, q, **k: seen.append(q) or "Hi."):
            agents.agent_say("Villain", {"people": ["Villain", "Charmer"], "room": "Hammocks", "lines": []}, view)
        self.assertIn("MY-EARLIER-SECRET", seen[0])

    def test_hidden_two_person_scenes_get_no_private_notepad(self):
        # one AI call writes both sides, so check what it is actually sent
        import island
        import island_engine
        from test_island import beach_conversation, NAMES as ISLAND_NAMES
        state, convo = beach_conversation()
        state["notes"]["Villain"] = ["VILLAIN-PRIVATE-NOTE"]
        state["_heard"]["Villain"].append("Selena: VILLAIN-PRIVATE-MEMORY")
        sent = []
        def offscreen(convo_view, view):
            sent.append(view)
            return "raw"
        speakers = convo["slots"][convo["slot_index"]:]
        services = {"island_offscreen": offscreen,
                    "decode_island_offscreen": lambda raw: [{"speaker": s, "text": "Hi."} for s in speakers]}
        self.assertTrue(island_engine._batch(state, services, convo, "Villain"))
        payload = repr(sent[0])
        self.assertEqual(sent[0]["memory"], {})
        self.assertNotIn("VILLAIN-PRIVATE-NOTE", payload)
        self.assertNotIn("VILLAIN-PRIVATE-MEMORY", payload)


class DemoSwitchTests(unittest.TestCase):
    def test_demo_switch_puts_the_human_first_and_normal_games_stay_random(self):
        import contextlib, io, os
        from unittest import mock
        import game
        def first_up(env):
            state = game.new_game()
            state["phase"] = "intro"
            with mock.patch.dict(os.environ, env, clear=False), contextlib.redirect_stdout(io.StringIO()):
                try:
                    game.step(state, game.load_services())
                except Exception:
                    pass
            return state.get("interview_order") or []
        orders = [first_up({"AGENT_ISLAND_DEMO": "1"}) for _ in range(5)]
        self.assertTrue(all(o and o[0] == "You" for o in orders))
        normal = [first_up({"AGENT_ISLAND_DEMO": "0"})[:1] for _ in range(12)]
        self.assertNotEqual(set(map(tuple, normal)), {("You",)})  # not always the human

    def test_the_demo_switch_belongs_to_one_game_not_the_whole_server(self):
        import contextlib, io, os
        from unittest import mock
        import game
        def first_up(flag):
            state = game.new_game()
            state["phase"] = "intro"
            if flag:
                state["demo_interview_first"] = True
            with mock.patch.dict(os.environ, {"AGENT_ISLAND_DEMO": "0"}), contextlib.redirect_stdout(io.StringIO()):
                try:
                    game.step(state, game.load_services())
                except Exception:
                    pass
            return state.get("interview_order") or []
        self.assertTrue(all(first_up(True)[:1] == ["You"] for _ in range(5)))
        others = [tuple(first_up(False)[:1]) for _ in range(12)]  # another visitor's game, same server
        self.assertNotEqual(set(others), {("You",)})
        app_source = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py"), encoding="utf-8").read()
        self.assertNotIn('os.environ["AGENT_ISLAND_DEMO"]', app_source)  # the welcome screen never sets it globally

    def test_the_preview_flag_forces_simulated_replies_at_every_call(self):
        import os
        from unittest import mock
        import llm
        with mock.patch.object(llm, "FAKE_AI", False), mock.patch.dict(os.environ, {"AGENT_ISLAND_PREVIEW": "1"}), \
                mock.patch.object(llm, "_call") as paid:
            reply = llm.ask_ai("You are a test.", "Say hi.", kind="test")
        self.assertFalse(paid.called)  # never reached the provider
        self.assertIsInstance(reply, str)


class WhoIsInTests(unittest.TestCase):
    """Sunday playtest: round-2 contestants still talked about Dylan (out) and told MJ
    "you've got immunity" after it had ended."""

    HEARD = ["Game: IMMUNITY: Abel & MJ", "Caesar: off you go", "Game: ELIMINATED: Taylor & Dylan"]

    def test_eliminated_and_expired_immunity_from_heard_lines(self):
        text = agents.game_progress({"round": 2}, heard=self.HEARD)
        self.assertIn("Already eliminated: Taylor, Dylan", text)
        self.assertIn("Nobody has immunity this round", text)
        self.assertNotIn("Immune this round", text)

    def test_current_immunity_still_shown_in_its_own_round(self):
        text = agents.game_progress({"round": 1}, heard=self.HEARD[:1])
        self.assertIn("Immune this round: Abel & MJ", text)

    def test_view_fields_win_over_lines(self):
        view = {"round": 2, "players": ["Charmer", "Observer"], "pairs": [["Charmer", "Observer"]],
                "immune_pairs": [], "memory": {"heard": self.HEARD}}
        text = agents.game_progress(view)
        self.assertIn("Already eliminated: Taylor, Dylan", text)
        self.assertIn("Any immunity from an earlier round is over", text)


class PitchIdeaTests(unittest.TestCase):
    """The human's AI partner privately suggests what the pair's one pitch should stress."""

    def final_state(self):
        import game
        state = game.new_game()
        state.update(phase="final_pitches", turn_index=0, pairs=[["You", "Charmer"], ["Observer", "Paranoid"]],
                     eliminated=["Villain", "Chaos Agent"],
                     _heard={"Charmer": ["Abel: the hammock chat"], "Observer": ["Zayn: SECRET beach talk"]},
                     notes={"Charmer": ["MJ is solid."], "Observer": ["Zayn's private note"]})
        return state

    def services(self, calls):
        def idea(partner, heard, notes, opinions, jurors):
            calls.append((partner, heard, notes, jurors))
            return "Tell them about the hammocks."
        return {"names": {}, "save_game": None, "pair_pitch": lambda pair, transcript: "We played fair.", "pitch_idea": idea}

    def test_made_once_from_the_partners_own_memory_and_kept(self):
        import game
        calls, state = [], self.final_state()
        services = self.services(calls)
        game.step(state, services)
        self.assertEqual(state["waiting_for"], "pitch")
        self.assertEqual(state["pitch_idea"], {"partner": "Charmer", "text": "Tell them about the hammocks."})
        game.step(state, services)  # a rerun asks again for the pitch: no second suggestion
        self.assertEqual(len(calls), 1)
        partner, heard, notes, jurors = calls[0]
        self.assertEqual((partner, heard, notes, jurors),
                         ("Charmer", ["Abel: the hammock chat"], ["MJ is solid."], ["Villain", "Chaos Agent"]))
        self.assertNotIn("SECRET", repr(calls))  # nobody else's private memory

    def test_a_failed_call_never_blocks_the_pitch(self):
        import game
        state = self.final_state()
        def broken(*args):
            raise RuntimeError("API down")
        game.step(state, {"names": {}, "save_game": None, "pair_pitch": lambda pair, transcript: "x", "pitch_idea": broken})
        self.assertEqual(state["waiting_for"], "pitch")
        self.assertIsNone(state["pitch_idea"])

    def test_writer_falls_back_when_the_model_says_nothing(self):
        old = agents.ask_ai
        agents.ask_ai = lambda *a, **k: ""
        try:
            self.assertEqual(agents.agent_pitch_idea("Charmer", ["Abel: hi"]), agents.PITCH_IDEA_FALLBACK)
        finally:
            agents.ask_ai = old


class FinalWordingTests(unittest.TestCase):
    """Meera's playtest: the turn loop, Last Call and the jury weren't clear."""

    def test_island_card_teaches_the_turn_loop(self):
        for standard in (False, True):
            points = " ".join(show_words.phase_guide("island_hour", standard=standard)["points"])
            self.assertIn("Take your turn", points)
            self.assertIn("Socialize", points)
            self.assertIn("not each hour", points)
            self.assertIn("doesn't use yours", points)
            self.assertIn("jury", points)

    def test_last_call_says_what_comes_next(self):
        guide = show_words.phase_guide("island_hour", last_call=True)
        self.assertIn("partner", guide["text"])
        self.assertNotIn("already going", " ".join([guide["text"]] + guide["points"]))

    def test_voted_out_player_is_welcomed_to_the_jury(self):
        guide = show_words.phase_guide("island_hour", voted_out=True)
        self.assertEqual(guide["title"], "Welcome to the jury!")
        self.assertIn("still win", " ".join(guide["points"]))

    def test_how_to_play_says_voted_out_players_are_not_done(self):
        import host
        text = " ".join(body for _, body in host.how_to_play(standard=True))
        self.assertIn("VOTED OUT", text)



class PrivateChatRuleTests(unittest.TestCase):
    def test_everyone_knows_a_private_chat_is_normal_not_a_red_flag(self):
        self.assertIn("pulling someone aside for a private chat is the normal way everyone talks",
                      agents.GAME_RULES)
        self.assertIn("pulling someone aside", agents.BASE_GAME_RULES)  # it survives the depth settings


class MemoryTrimTests(unittest.TestCase):
    def test_a_long_line_is_shortened_at_a_sentence_and_marked(self):
        line = ("Hailey: Fine, Caesar's the only one who roasted me on stage, so I'll give you one truth: I'm not "
                "locking in a name until I see who gets loud first, and Zayn's laugh inspector act is already getting "
                "loud. Stick with me, Dylan, because if we play this right, the vote is going to be the best episode "
                "of the season, and you don't want to miss it from the bench.")
        short = agents.trim_memory_line(line)
        self.assertTrue(short.endswith("already getting loud. [...]"), short)  # never "the vote is going to..."
        self.assertNotIn("the vote is going to", short)
        memory = agents.memory_text([line], [])  # memory itself now keeps every line whole
        self.assertIn("the best episode of the season, and you don't want to miss it from the bench.", memory)
        self.assertNotIn("[...]", memory)

    def test_island_lines_are_things_they_saw_not_a_log(self):
        """Julia's Quick game: Zayn said "the log says Dylan and then Julia both pulled Abel aside"."""
        memory = agents.memory_text(["Island: Dylan pulls Abel aside at the Hammocks."], [])
        self.assertIn("things you watched happen with your own eyes", memory)
        self.assertIn("never as a log", memory)

    def test_one_banned_pair_line_no_longer_wipes_out_the_announcement(self):
        from unittest.mock import patch
        import host
        reply = {"pairs": [{"names": ["Abel", "Selena"], "line": "Abel and Selena, the villain duo."},
                           {"names": ["Dylan", "Hailey"], "line": "Dylan and Hailey, chaos incoming."}],
                 "send_off": "Go find your partners!"}
        with patch.object(host, "ask_ai_json", return_value=reply), \
                patch.dict(agents.SHOW_NAMES, agents.DEFAULT_CAST):
            result = host.host_pick_pairs(["Charmer", "Villain", "Loyalist", "Chaos Agent"])
        self.assertIsNotNone(result)
        self.assertEqual(len(result["pair_lines"]), 2)
        self.assertIn("Abel and Selena, you're a pair.", result["announcement"])  # the filtered line, replaced
        self.assertIn("Dylan and Hailey, chaos incoming.", result["announcement"])

if __name__ == "__main__":
    unittest.main()


class IslandHelpSituationTests(unittest.TestCase):
    """Caesar's Island Time tip matches the room you're in and what you can still do."""

    def state(self, rooms, convos=(), moves=1, chats=1, clock=1, seats=3):
        return {"phase": "island_hour", "round": 1, "clock": clock, "rooms": rooms, "convos": list(convos),
                "settings": {"beats": 4, "fire_pit_seats": seats}, "moves_left": {"You": moves},
                "convos_left": {"You": chats}, "pairs": [("You", "Paranoid")], "players": ["You"], "eliminated": []}

    def tip(self, *args, **kwargs):
        return casting_board.helping_hand(self.state(*args, **kwargs), NAMES)

    def test_genuinely_alone(self):
        tip = self.tip({"Hot Tub": ["You"], "Beach": ["Villain"], "Fire Pit": [], "Hammocks": []})
        self.assertIn("You're alone at the Hot Tub", tip)

    def test_people_here_who_are_free(self):
        tip = self.tip({"Hot Tub": ["You", "Villain"], "Beach": [], "Fire Pit": [], "Hammocks": []})
        self.assertIn("Selena is here with you", tip)

    def test_people_here_who_are_already_paired_up_are_not_called_alone(self):
        rooms = {"Hot Tub": ["You", "Villain", "Loyalist"], "Beach": [], "Fire Pit": [], "Hammocks": []}
        tip = self.tip(rooms, convos=[{"people": ["Villain", "Loyalist"], "status": "active"}])
        self.assertNotIn("alone", tip)
        self.assertIn("Selena and Dylan are already in a private chat", tip)

    def test_company_but_no_invitations_left(self):
        tip = self.tip({"Hot Tub": ["You", "Villain"], "Beach": [], "Fire Pit": [], "Hammocks": []}, chats=0)
        self.assertIn("used your invitations", tip)
        self.assertNotIn("Invite one", tip)

    def test_out_of_moves_and_invitations(self):
        tip = self.tip({"Hot Tub": ["You"], "Beach": [], "Fire Pit": [], "Hammocks": []}, moves=0, chats=0)
        self.assertIn("used your moves and invitations", tip)

    def test_never_points_to_a_full_fire_pit(self):
        rooms = {"Hot Tub": ["You"], "Fire Pit": ["Villain", "Loyalist", "Charmer"], "Beach": ["Paranoid"], "Hammocks": []}
        tip = self.tip(rooms, seats=3)
        self.assertNotIn("Fire Pit has the most people", tip)
        self.assertIn("The Beach has the most people", tip)

    def test_no_moves_means_no_walking_advice(self):
        tip = self.tip({"Hot Tub": ["You"], "Beach": ["Villain", "Loyalist"], "Fire Pit": [], "Hammocks": []}, moves=0)
        self.assertNotIn("has the most people", tip)
        self.assertIn("out of moves", tip)

    def test_an_invitation_comes_first_even_in_the_final_hour(self):
        rooms = {"Hot Tub": ["You", "Villain"], "Beach": [], "Fire Pit": [], "Hammocks": []}
        tip = self.tip(rooms, convos=[{"people": ["Villain", "You"], "status": "pending"}], clock=3)
        self.assertIn("Selena wants a private chat", tip)


class IslandHelpUsesTheEngineRuleTests(unittest.TestCase):
    """Caesar's tip and the Your Turn buttons come from the same rule (island.can_invite)."""

    def test_never_suggests_inviting_someone_you_already_chatted_with(self):
        import island
        import test_island
        state = test_island.private_fixture()
        test_island.order(state, "You")
        state["_island"]["met_pairs"].append(sorted(("You", "Villain")))
        for room in state["rooms"]:  # just You and Selena at the Beach
            state["rooms"][room] = [p for p in state["rooms"][room] if p in ("You", "Villain")]
        options = island.action_options(state, "You")
        self.assertNotIn("Villain", options["start_with"])
        tip = casting_board.helping_hand(dict(state, phase="island_hour", clock=0), test_island.NAMES)
        self.assertNotIn("Invite one", tip)
        self.assertIn("already had your private chat", tip)
