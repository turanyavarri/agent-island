"""Julia's December notes: pronouns, coaching that adds instead of replacing, speech bubbles,
partner chats the agents know about, and Caesar saying "darling" less."""
import ast
import html
import unittest
from pathlib import Path
from types import SimpleNamespace

import agents
import game
import host
import show_words


class PronounTests(unittest.TestCase):
    def test_everyone_in_the_game_gets_a_pronoun_while_it_steps_then_the_prompts_go_back(self):
        services = game.load_services(connect_team=False)
        services["names"]["You"] = "Julia"
        services["pronouns"] = {"Julia": "she", "Abel": "he", "Taylor": "she"}
        before = (agents.GAME_RULES, agents.SCENE_RULES, host.HOST_PERSONALITY)
        with game.game_cast(services):
            for text in (agents.GAME_RULES, agents.SCENE_RULES, host.HOST_PERSONALITY):
                self.assertIn("Pronouns for everyone in this game: Abel (he), Julia (she), Taylor (she).", text)
        self.assertEqual((agents.GAME_RULES, agents.SCENE_RULES, host.HOST_PERSONALITY), before)

    def test_the_human_is_listed_like_everyone_else(self):
        line = agents.game_pronouns_line({"Zayn": "he", "Julia": "they", "Abel": "he"})
        self.assertIn("Abel (he), Julia (they), Zayn (he)", line)  # alphabetical: no telltale position
        self.assertEqual(agents.game_pronouns_line({}), "")
        self.assertEqual(agents.pronoun_label("they"), "they/them")


class AgentRulesTests(unittest.TestCase):
    def test_agents_know_the_game_sets_up_partner_chats(self):
        self.assertIn("private strategy chat before Island Time", agents.BASE_GAME_RULES)
        self.assertIn("never need to arrange to meet", agents.BASE_GAME_RULES)


class DarlingTests(unittest.TestCase):
    def test_caesar_says_darling_only_now_and_then(self):
        words = [value for value in vars(show_words).values() if isinstance(value, str)]
        words += [v for value in vars(show_words).values() if isinstance(value, dict)
                  for v in value.values() if isinstance(v, str)]
        self.assertLessEqual(sum("darling" in w.lower() for w in words), 4)
        self.assertIn("rarely", host.HOST_PERSONALITY)


class StageWordTests(unittest.TestCase):
    def test_interviews_mention_sizing_up_a_partner(self):
        self.assertIn("by your side", show_words.STAGE_BANNERS["casting"][2])

    def test_each_banner_line_starts_its_sentence_with_a_capital(self):
        for _, title, line in show_words.STAGE_BANNERS.values():
            self.assertTrue(title[0].isupper() and line[0].isupper(), line)
            self.assertTrue(line.endswith((".", "?", "!")), line)


def load_functions(names, namespace):
    tree = ast.parse(Path(__file__).with_name("app.py").read_text(encoding="utf-8"))
    nodes = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.Assign)) and
             (getattr(n, "name", None) in names or any(getattr(t, "id", None) in names for t in getattr(n, "targets", [])))]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "app.py", "exec"), namespace)
    return namespace


class Session(dict):
    __getattr__ = dict.__getitem__


class CoachingTests(unittest.TestCase):
    def test_a_coaching_question_is_added_to_what_you_typed(self):
        session = Session()
        ns = load_functions({"add_coaching"}, {"st": SimpleNamespace(session_state=session)})
        session["partner_line_draft"] = "Hi Selena!"
        ns["add_coaching"]("partner_line", "Who do you think we can trust?")
        self.assertEqual(session["partner_line_draft"], "Hi Selena! Who do you think we can trust?")
        ns["add_coaching"]("partner_line", "Who do you think we can trust?")  # twice: not added again
        self.assertEqual(session["partner_line_draft"], "Hi Selena! Who do you think we can trust?")
        session["partner_line_draft"] = ""
        ns["add_coaching"]("partner_line", "Should we split up?")
        self.assertEqual(session["partner_line_draft"], "Should we split up?")


class BubbleTests(unittest.TestCase):
    def setUp(self):
        session = Session(state={"players": ["You", "Villain"], "player_look": None},
                          services={"names": {"You": "Julia", "Villain": "Selena"}})
        names = {"SYSTEM_SPEAKERS", "bubble_face", "speaker_key", "bubble_row", "system_row", "line_html",
                 "typing_html", "role_of_name", "esc", "name_of", "avatar_color", "bubble_pronouns"}
        self.ns = load_functions(names, {"st": SimpleNamespace(session_state=session), "HUMAN_NAME": "You",
                                         "YOU_COLOR": "#fff", "AVATAR_COLORS": ["#000"], "html": html})

    def test_speech_is_a_bubble_and_narration_is_a_small_note(self):
        line = self.ns["line_html"]
        self.assertIn("ai-bub-row", line("Selena: Hi there!"))
        self.assertIn("ai-bub-row mine", line("Julia: Hello!"))  # yours on the right
        self.assertIn("ai-bub-row host", line("Caesar: Welcome back!"))
        self.assertIn("ai-sys", line("Island: Selena walks to the Beach."))
        self.assertIn("ai-sys", line("Island Time: 2 pm"))

    def test_the_typing_bubble_shows_three_dots(self):
        self.assertEqual(self.ns["typing_html"]("Villain").count("<i></i>"), 3)


class FinalPassTests(unittest.TestCase):
    def test_moves_already_written_come_together_in_one_click(self):
        class S(Session):
            def __setattr__(self, key, value):
                self[key] = value
        session = S(feed=[("line", "Caesar: Off you go!"), ("line", "Island: Selena walks from the Fire Pit to the Kitchen."),
                          ("line", "Island: Zayn walks from the Beach to the Hammocks."), ("line", "Zayn: Hello."),
                          ("line", "Island: Abel walks from the Kitchen to the Beach.")], shown=1)
        ns = load_functions({"is_move_notice", "reveal_next"}, {"st": SimpleNamespace(session_state=session)})
        ns["reveal_next"]()
        self.assertEqual(session["shown"], 3)  # both moves at once
        ns["reveal_next"]()
        self.assertEqual(session["shown"], 4)  # a line of dialogue is never swept along
        ns["reveal_next"]()
        self.assertEqual(session["shown"], 5)

    def test_every_island_action_says_it_uses_your_turn(self):
        for kind, action in show_words.ISLAND_ACTIONS.items():
            self.assertTrue(action["cost"].startswith("Uses your turn"), kind)
            self.assertNotEqual(action["cost"], "Free")

    def test_the_verdict_reads_right_for_the_player_and_a_replay(self):
        for key, (title, line) in show_words.REVEAL_RESULTS.items():
            for who in ({"who": "you", "Who": "You", "was": "were"}, {"who": "Julia", "Who": "Julia", "was": "was"}):
                text = line.format(**who)
                self.assertNotIn("You was", text)
                self.assertNotIn("you was", text)
                self.assertTrue(text[0].isupper(), text)


class NeutralRoleTests(unittest.TestCase):
    def test_secret_roles_are_described_without_a_gender(self):
        """Roles are dealt to contestants at random, whatever their pronouns, so a role can't say "guy"."""
        import re
        for role, text in agents.PERSONALITIES.items():
            self.assertFalse(re.search(r"\b(guy|man|woman|girl|girly|queen|king|sister|brother|lady)\b", text, re.I),
                             role)


    def test_a_replay_quotes_the_role_its_ais_were_actually_given(self):
        """The recorded games were played before the neutral wording: their reveal keeps the original text,
        and new games (which save role_wording) show the current text."""
        import json, importlib.util
        ns = load_functions({"role_tagline", "ROLE_OPENERS_BEFORE_NEUTRAL", "ROLE_WORDING"}, {"agents": agents})
        # a game recorded before the neutral wording (no role_wording saved) keeps its original text
        before = {"island_mode": "quick"}
        self.assertIn("queen bee", ns["role_tagline"]("Villain", before))
        self.assertIn("eldest-sister", ns["role_tagline"]("Strategist", before))
        # whichever Quick replay is installed quotes the wording its own game was played with
        recorded = json.loads(Path(__file__).with_name("replays").joinpath("quick.json").read_text(encoding="utf-8"))
        played = "social ringleader" if recorded.get("role_wording") else "queen bee"
        self.assertIn(played, ns["role_tagline"]("Villain", recorded))
        self.assertIn("social ringleader", ns["role_tagline"]("Villain", {"role_wording": ns["ROLE_WORDING"]}))
        self.assertIn("social ringleader", ns["role_tagline"]("Villain"))
        # the saved openers are exactly what each role's text said, apart from the gendered word
        for role, before in ns["ROLE_OPENERS_BEFORE_NEUTRAL"].items():
            now = agents.PERSONALITIES[role].split(". ")[0]
            self.assertLessEqual(len(set(before.split()) ^ set(now.split())), 4, role)
        self.assertIn('state["role_wording"] = 2  # = ROLE_WORDING', Path(__file__).with_name("app.py").read_text(encoding="utf-8"))
        self.assertEqual(ns["ROLE_WORDING"], 2)


class ShowSceneryTests(unittest.TestCase):
    def test_labels_and_buttons_never_push_or_cover_anything(self):
        """A 'Your partner' tag floats above the head, so it can't lift that person off the floor line;
        the notebook questions scroll in their own box above Save and Skip, so the buttons never cover one."""
        import re, scenes
        tag_rule = re.search(r"\.ai-scene-tag \{([^}]*)\}", scenes.SCENE_CSS).group(1)
        self.assertIn("position: absolute", tag_rule)
        self.assertIn("bottom: calc(100% + 3px)", tag_rule)
        self.assertIn("position: relative", re.search(r"\.ai-scene-person \{([^}]*)\}", scenes.SCENE_CSS).group(1))
        source = Path(__file__).with_name("app.py").read_text(encoding="utf-8")
        form = source[source.index("def notebook_form("):source.index("save_col, skip_col")]
        questions = form[form.index('st.container(key="notebook_questions")'):]
        for label in ("How much do you trust your partner?", "Who do you trust most?", "Which pair will go home?"):
            self.assertIn(label, questions)
        self.assertIn(".st-key-notebook_questions {{ flex: 1 1 0; min-height: 0; overflow-y: auto;", source)
        # your partner is marked on the face (a star badge), never by changing the name under it
        marked = scenes.mark_partner("<div class='ai-tile' style='background:#123'>face</div>")
        self.assertTrue(marked.startswith("<div class='ai-partner-mark'><div class='ai-tile'"))
        self.assertIn("class='ai-star'", marked)
        self.assertNotIn(' ★</div>"', source)
        self.assertIn("ai-partner-mark", scenes.scene_html("lounge", [("<div class='ai-tile'></div>", "Abel", "Your partner", False)]))
        self.assertEqual(source.count('"Your partner" if p == my_partner() else ""'), 2)  # the vote and the jury vote

    def test_every_scene_draws_empty_alone_and_crowded(self):
        import scenes
        tile = "<div class='ai-bub-tile'></div>"
        for kind in list(scenes.BACKDROPS) + ["Fire Pit", "Hot Tub"]:
            for n in (0, 1, 2, 7):
                html = scenes.scene_html(kind, [(tile, f"P{i}", "", False) for i in range(n)])
                self.assertEqual(html.count("ai-scene-person"), n, (kind, n))
                self.assertIn("ai-scene-cast", html)

    def test_new_games_have_a_hot_tub_and_old_recordings_keep_their_kitchen(self):
        import island
        import replay
        self.assertIn("Hot Tub", island.ROOMS)
        self.assertNotIn("Kitchen", island.ROOMS)
        self.assertEqual(island.rooms_for(["Fire Pit", "Kitchen"]), island.LEGACY_ROOMS)
        self.assertEqual(island.rooms_for(["Fire Pit", "Hot Tub"]), island.ROOMS)
        for mode in replay.available():  # the published recordings were played with a Kitchen
            record = replay.load(mode)
            rooms = replay.record_rooms(record)
            import json
            mentions_kitchen = '"Kitchen"' in json.dumps(record)  # a recording from before the Hot Tub
            self.assertEqual(rooms, island.LEGACY_ROOMS if mentions_kitchen else island.ROOMS)

    def test_every_scene_draws_and_never_invents_a_line(self):
        import scenes
        for kind in scenes.BACKDROPS:
            html_out = scenes.scene_html(kind, [("<i></i>", "Selena", "", False)])
            self.assertIn("<svg", html_out)
            self.assertNotIn("ai-scene-say", html_out)  # no bubble unless a line is passed in
        said = scenes.scene_html("stage", (), say=("Caesar", "<b>hi</b>", "left"))
        self.assertIn("&lt;b&gt;hi&lt;/b&gt;", said)

    def test_caesar_hosts_every_scene_without_a_darling(self):
        for key, line in show_words.HOST_LINES.items():
            self.assertTrue(line[0].isupper(), key)
            self.assertNotIn("darling", line.lower())


class ChatShowsWhatHappensAroundItTests(unittest.TestCase):
    """Julia's test run: in a private chat at the Hammocks, "Zayn pulls Taylor aside at the Hammocks"
    was revealed but drawn nowhere, so that Next looked dead."""

    def test_another_chat_starting_in_your_room_shows_in_yours_in_order(self):
        import ast
        source = Path(__file__).with_name("app.py").read_text(encoding="utf-8")
        node = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == "chat_entries")
        scope = {}
        exec(compile(ast.Module([node], []), "app.py", "exec"), scope)
        h = type("App", (), {"chat_entries": staticmethod(scope["chat_entries"])})
        convo = {"id": 4, "people": ["You", "Loyalist"]}
        here = [(1, "Island: Hailey pulls Julia aside at the Hammocks.", {"kind": "notice", "people": ["Loyalist", "You"]}),
                (2, "Island: Zayn pulls Taylor aside at the Hammocks.", {"kind": "notice", "people": ["Charmer", "Paranoid"]}),
                (3, "Hailey: Hi.", {"kind": "line", "convo": 4}),
                (4, "Zayn: Psst.", {"kind": "line", "convo": 5}),  # their private line: never yours
                (5, "Island: Zayn and Taylor finish their conversation at the Hammocks.", {"kind": "notice", "people": ["Charmer", "Paranoid"]})]
        self.assertEqual(h.chat_entries(here, convo, ["Hailey: Hi."]), [
            "Island: Hailey pulls Julia aside at the Hammocks.", "Island: Zayn pulls Taylor aside at the Hammocks.",
            "Hailey: Hi.", "Island: Zayn and Taylor finish their conversation at the Hammocks."])
        self.assertEqual(h.chat_entries([], convo, ["Hailey: Hi."]), ["Hailey: Hi."])  # no opening seen yet


class NoDeadClicksTests(unittest.TestCase):
    def test_every_next_click_changes_the_screen(self):
        """Julia sometimes had to click twice: a Next revealed a line the current screen didn't
        draw (Caesar's send-off after the partner chat). Play a whole Quick game and check."""
        try:
            from streamlit.testing.v1 import AppTest
        except ImportError:
            self.skipTest("Streamlit isn't installed")
        import ui_test_steps
        mode = "quick"
        at = AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=30).run()
        ui_test_steps.start_from_welcome(at, mode)
        dead = []
        looked_at_history = False
        def screen():
            return "\n".join(m.value for m in at.markdown) + "|".join(b.label for b in at.button)
        for turn in range(1500):
            state = at.session_state["state"]
            if state["phase"] == "finished" and any(b.label == "Open the reveal" for b in at.button): break
            card = next((b for b in at.button if b.key == "phase_card_continue"), None)
            if card: card.click().run(); continue
            nb = next((b for b in at.button if b.key == "feed_next"), None)
            if nb:
                before, fb = screen(), len(at.session_state["feed"])
                shown_b = at.session_state["shown"]
                nb.click().run()
                if screen() == before:
                    feed = at.session_state["feed"]
                    dead.append({"phase": state["phase"], "shown_phase_before": None, "added": feed[shown_b:at.session_state["shown"]], "feed_len": (fb, len(feed))})
                continue
            kind = state["waiting_for"]
            if kind == "name":
                at.text_input[0].set_value("Bella"); at.text_input[1].set_value("I once won a pie-eating contest.")
                for r in at.radio[:4]: r.set_value(r.options[0])
                label = "Join the island"
            elif kind == "jury_watch":
                at.button(key="watch_beach").click().run(); continue
            elif kind == "notebook":
                next(b for b in at.button if b.label == "Skip notebook").click().run(); continue
            elif kind in ("partner_line", "jury_line", "vote_huddle_line"):
                at.text_area[0].set_value("Let us compare the promises we heard."); next(b for b in at.button if b.label == "Send").click().run(); continue
            elif kind in ("intro", "speak", "confess", "pitch", "island_line"):
                at.text_area[0].set_value("I will support my partner.")
                label = {"intro": "Answer Caesar", "speak": "Say it", "confess": "Save confession", "pitch": "Deliver our pitch", "island_line": "Send"}[kind]
            elif kind == "vote_huddle":
                next(b for b in at.button if b.key == "join_vote_huddle").click().run(); continue
            elif kind == "jury_listen":
                at.radio(key=f"jury_listen_{state['round']}_{state['_pair_chat']['stage']}").set_value(0).run()
                next(b for b in at.button if b.key == "jury_listen_go").click().run(); continue
            elif kind == "partner_wish":
                at.button(key="wish_" + [p for p in state["players"] if p != "You"][0]).click().run(); label = "Send wish to Caesar ▸"
            elif kind == "island_action":
                history = next((b for b in at.button if b.key == "top_feed"), None)  # the Feed: everything you've heard
                if history is not None and not looked_at_history:  # looking back costs nothing
                    before_turn = (state["waiting_for"], dict(state["moves_left"]), dict(state["convos_left"]),
                                   len(at.session_state["feed"]))
                    history.click().run()
                    state = at.session_state["state"]
                    self.assertEqual((state["waiting_for"], dict(state["moves_left"]), dict(state["convos_left"]),
                                      len(at.session_state["feed"])), before_turn)
                    looked_at_history = True
                bs = list(at.button)
                talk = next((b for b in bs if (b.key or "").startswith("talk_")), None)
                stay = next((b for b in bs if b.key == "act_stay"), None)
                (talk or stay).click().run(); continue
            elif kind == "island_answer":
                at.button(key="answer_yes").click().run(); continue
            elif kind in ("vote", "jury_vote"):
                at.button(key=f"vote_pick_{game.eligible_pairs(state, 'You')[0]}" if kind == "vote" else "jury_pick_0").click().run()
                label = "Cast vote" if kind == "vote" else "Cast jury vote"
            else:
                raise AssertionError("unhandled " + kind)
            next(b for b in at.button if b.label == label).click().run()

        self.assertEqual(dead, [])
        self.assertTrue(looked_at_history, "never got to open the Feed on an Island Time turn")
        # The verdict as drawn, for all four endings (same finished game, the two outcome fields changed)
        at.button(key="open_reveal").click().run()
        state = at.session_state["state"]
        partner = next(p for pair in (state.get("round_history") or [{}])[0].get("pairs") or state["pairs"]
                       if "You" in pair for p in pair if p != "You")
        theirs = next(list(pair) for pair in state["pairs"] if "You" not in pair) if any(
            "You" not in pair for pair in state["pairs"]) else [p for p in state["cast"] if p not in ("You", partner)][:2]
        ours = ["You", partner]
        state.setdefault("features", {})["detection"] = True
        cases = {"both": (ours, ["You"], False), "jury": (ours, ours, True),
                 "secret": (theirs, ["You"], False), "none": (theirs, theirs, True)}
        for key, (jury_pair, winner, named) in cases.items():
            state.update(jury_winner=jury_pair, winner=winner, human_named=named)
            at.session_state["celebrated"] = set()
            at.run()
            page = " ".join(m.value for m in at.markdown)
            title = show_words.REVEAL_RESULTS[key][0]
            self.assertIn(html.escape(title), page, key)
            self.assertIn("The winning pair", page, key)  # the jury's pair is always named
            self.assertEqual("Secret mission winner" in page, key == "secret", key)  # (both: the pair includes you)
            self.assertEqual("class='ai-confetti'" in page, key != "none", key)  # no celebration without a win
            self.assertEqual("ai-finale won" in page, key != "none", key)
            self.assertNotIn("You was", page)
        wished = at.session_state["state"].get("player_partner_wish")
        self.assertIn(wished, at.session_state["state"]["cast"])  # the card you chose reached Caesar


if __name__ == "__main__":
    unittest.main()
