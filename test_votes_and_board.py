"""Every vote sends a pair home (the jury's too), the immunity reminder, and the casting board."""
import io
import contextlib
import importlib.util
import unittest

import casting_board
import game
import show_words


NAMES = {"You": "Bella", "Charmer": "Abel", "Villain": "Selena", "Loyalist": "Dylan"}


class EveryVoteSendsAPairHome(unittest.TestCase):
    def test_send_home_choice_becomes_the_engines_ballot_both_ways(self):
        self.assertEqual(game.jury_ballot_for(0), 1)  # send pair 1 home -> keep pair 2
        self.assertEqual(game.jury_ballot_for(1), 0)  # send pair 2 home -> keep pair 1
        for bad in (2, -1, True, "0", None):
            with self.assertRaises(ValueError):
                game.jury_ballot_for(bad)

    def final(self, human_sends_home):
        state = game.new_game()
        state["cast"] = ["You", "Charmer", "Villain", "Loyalist"]
        state["players"] = ["Villain", "Loyalist", "Charmer", "You"]
        state["pairs"] = [("Villain", "Loyalist"), ("Charmer", "You")]
        state["eliminated"] = ["You"]  # a one-person jury: no tie to break
        state["island_mode"] = "quick"  # with the guess service below, detection (the secret win) is on
        state["jury_votes"] = {"You": game.jury_ballot_for(human_sends_home)}
        state["phase"] = "final_result"
        with contextlib.redirect_stdout(io.StringIO()):
            game.step(state, {"names": NAMES, "guess_human": lambda *a, **k: None})
        return state

    def test_the_pair_the_jury_sends_home_loses_in_the_engine(self):
        self.assertEqual(self.final(human_sends_home=0)["winner"], ("Charmer", "You"))
        self.assertEqual(self.final(human_sends_home=1)["winner"], ("Villain", "Loyalist"))

    def test_jury_result_is_the_jurys_choice_not_the_final_winner(self):
        state = self.final(human_sends_home=0)
        self.assertIn("THE JURY'S CHOICE, LAST PAIR STANDING: Abel & Bella", state["transcript"][-1])
        self.assertIn("Pair 1 (Selena & Dylan): 1 vote to send home", "\n".join(state["events"]))
        self.assertEqual(state["phase"], "final_guesses")  # the secret win is still to settle
        self.assertEqual(show_words.phase_guide("final_result")["key"], "jury_result")

    def test_the_terminal_jury_vote_also_sends_a_pair_home(self):
        state = game.new_game()
        state["pairs"] = [("Villain", "Loyalist"), ("Charmer", "You")]
        state["waiting_for"] = "jury_vote"
        prompts = []
        services = {"names": NAMES, "human_speak": lambda prompt: prompts.append(prompt) or "1"}
        with contextlib.redirect_stdout(io.StringIO()) as out:
            ballot = game.read_player_input(state, services)
        self.assertEqual(ballot, 1)  # sent pair 1 home, so the ballot keeps pair 2
        self.assertIn("pair home", prompts[0])
        self.assertIn("send one more pair home", out.getvalue())

    def test_jury_words_say_send_home(self):
        self.assertIn("go home", show_words.INPUT_TIPS["jury_vote"]["label"])
        self.assertNotIn("crown", (show_words.TIPS["jury_vote"] + show_words.YOUR_JOB["jury_vote"]).lower())

    def test_immune_pairs_are_named_on_the_ballot(self):
        self.assertEqual(show_words.immune_note(["Dylan & Selena"]),
                         "Dylan & Selena are immune this round, so they're not on the ballot.")
        self.assertEqual(show_words.immune_note([]), "")

    def test_immunity_blocks_round_1_ballots_only(self):
        state = game.new_game()
        state["players"] = ["You", "Charmer", "Villain", "Loyalist", "Observer", "Strategist"]
        state["pairs"] = [("You", "Charmer"), ("Villain", "Loyalist"), ("Observer", "Strategist")]
        state["immune_pairs"] = [1]
        self.assertEqual(game.eligible_pairs(state, "You"), [2])
        state["immune_pairs"] = []  # cleared right after round 1's elimination
        self.assertEqual(game.eligible_pairs(state, "You"), [1, 2])

    def test_no_immunity_card_when_the_round_has_none(self):
        self.assertIsNone(show_words.phase_guide("round_twist", immunity=False))  # Quick, or round 2
        self.assertEqual(show_words.phase_guide("round_twist", immunity=True)["key"], "immunity")
        self.assertEqual(show_words.phase_guide("island_hour", last_call=True)["key"], "last_call")


EVERYTHING = casting_board.EVERYTHING


def after_interviews():
    state = game.new_game()
    state["players"] = state["cast"] = ["You", "Charmer", "Villain", "Loyalist"]
    state["phase"] = "island_hour"
    state["round"] = 1
    state["interview_order"] = ["Villain", "You", "Charmer", "Loyalist"]
    state["interview_log"] = {
        "Villain": ["Selena: Hi, I'm Selena, and I run a book club.", "Caesar: Selena, who picks the books?",
                    "Selena: I do, obviously.", "Caesar: Bold, darling!"],
        "You": ["Bella: Hi, I'm Bella.", "Caesar: Bella, why are you here?", "Bella: For fun.", "Caesar: Lovely."],
        "Charmer": ["Abel: Hi, I'm Abel.", "Caesar: Abel, friends?", "Abel: Always.", "Caesar: Bold, darling!"],
        "Loyalist": ["Dylan: Hi, I'm Dylan.", "Caesar: Dylan, loyal?", "Dylan: Always.", "Caesar: Noted."],
    }
    state["interview_self_intros"] = {r: log[0].split(": ", 1)[1] for r, log in state["interview_log"].items()}
    state["caesar_notebook"] = {r: {"observation": f"{r} read.", "quote": "x", "storyline": "A story.",
                                    "aside": "Watch.", "source_lines": [log[-1]]}
                                for r, log in state["interview_log"].items()}
    state["caesar_notebook"]["Villain"].update(observation="Likes control.", quote="I do, obviously",
                                               storyline="Clashes with a free spirit.", aside="Watch her.")
    state["pairs"] = [("You", "Villain"), ("Charmer", "Loyalist")]
    state["pairing_announcement"] = "Here are your pairs!"
    state["action_notices"] = []
    return state


def all_interviews(state):
    return [line for role in state["interview_order"] for line in state["interview_log"][role]]


def board(state, shown=EVERYTHING, names=NAMES):
    return {c["name"]: c for c in casting_board.casting_board(state, names, shown) if c["name"]}


class CastingBoardTests(unittest.TestCase):
    def test_cards_keep_the_interview_order_and_the_glance_fields(self):
        cards = casting_board.casting_board(after_interviews(), NAMES, EVERYTHING)
        self.assertEqual([c["name"] for c in cards], ["Selena", "Bella", "Abel", "Dylan"])
        selena = cards[0]
        self.assertEqual((selena["partner"], selena["your_partner"], selena["status"], selena["read"], selena["latest"]),
                         ("Bella", True, "active", "Likes control.", "No recent sightings"))
        self.assertEqual(selena["profile"]["caesar"], {"observation": "Likes control.",
                                                       "storyline": "Clashes with a free spirit.", "aside": "Watch her."})
        self.assertEqual(len(selena["profile"]["interview"]), 4)
        self.assertTrue(cards[1]["is_you"])
        self.assertEqual(casting_board.casting_board(dict(after_interviews(), interview_order=[]), NAMES, EVERYTHING), [])

    def test_shown_must_be_given(self):
        with self.assertRaises(TypeError):
            casting_board.casting_board(after_interviews(), NAMES)  # forgetting it never silently shows all
        with self.assertRaises(ValueError):
            casting_board.casting_board(after_interviews(), NAMES, None)

    def test_your_partner_can_also_be_immune(self):
        state = after_interviews()
        state["immune_pairs"] = [0]  # You & Selena
        selena = board(state)["Selena"]
        self.assertTrue(selena["your_partner"] and selena["immune"])
        self.assertEqual(selena["status_text"], "Immune this round")

    def test_voted_out_contestants_keep_their_partner_and_say_on_the_jury(self):
        cards = board(eliminate(after_interviews(), ("Charmer", "Loyalist"), round_=1))
        self.assertEqual((cards["Abel"]["partner"], cards["Abel"]["status_text"]), ("Dylan", "On the jury"))
        self.assertEqual(cards["Dylan"]["partner"], "Abel")

    def test_nothing_shows_before_the_player_has_read_it(self):
        state = after_interviews()
        shown = ["Selena: Hi, I'm Selena, and I run a book club.", "Caesar: Selena, who picks the books?"]
        cards = board(state, shown)
        self.assertEqual(list(cards), ["Selena"])  # every other door is still closed
        selena = cards["Selena"]
        self.assertEqual(len(selena["profile"]["interview"]), 2)  # answer and reaction not read yet
        self.assertIsNone(selena["read"])  # Caesar's card waits for his reaction
        self.assertIsNone(selena["partner"])  # the pairing hasn't been read yet...
        self.assertFalse(selena["your_partner"])  # ...so neither has "your partner"
        shown = all_interviews(state) + ["Caesar: Here are your pairs!"]
        selena = board(state, shown)["Selena"]
        self.assertEqual((selena["read"], selena["partner"], selena["your_partner"]), ("Likes control.", "Bella", True))

    def test_doors_stay_closed_until_their_interview_is_on_screen_whatever_the_engine_phase(self):
        state = after_interviews()  # the engine is already in Island Time
        cards = casting_board.casting_board(state, NAMES, all_interviews(state)[:4])
        self.assertEqual([c["status"] for c in cards], ["active", "coming_up", "coming_up", "coming_up"])
        self.assertFalse(cards[1]["is_you"])  # closed doors all look the same, yours included

    def test_a_repeated_caesar_reaction_never_opens_the_wrong_card(self):
        state = after_interviews()  # Caesar says "Bold, darling!" to Selena AND to Abel
        shown = all_interviews(state)[:11]  # through Abel's answer, not his reaction
        self.assertIsNone(board(state, shown)["Abel"]["read"])
        self.assertIsNotNone(board(state, all_interviews(state)[:12])["Abel"]["read"])

    def test_a_filtered_note_never_leaves_a_blank_card(self):
        state = after_interviews()
        state["caesar_notebook"]["Villain"].pop("observation")  # e.g. he called her "villainous"
        self.assertEqual(board(state)["Selena"]["read"], "Clashes with a free spirit.")
        state["caesar_notebook"]["Villain"] = None  # nothing of his note was usable
        self.assertEqual(board(state)["Selena"]["read"], "Caesar is keeping his read on Selena to himself.")
        shown = all_interviews(state)[:3]  # still waits until his reaction is on screen
        self.assertIsNone(board(state, shown)["Selena"]["read"])
        del state["caesar_notebook"]["Villain"]  # his note isn't written yet
        self.assertIsNone(board(state)["Selena"]["read"])

    def test_the_interview_screen_follows_the_intro_not_a_repeated_reaction(self):
        state = after_interviews()
        order, logs, lines = state["interview_order"], state["interview_log"], all_interviews(state)
        self.assertIsNone(casting_board.interview_on_stage(order, logs, []))
        self.assertEqual(casting_board.interview_on_stage(order, logs, lines[:4]), ("Villain", 4))
        self.assertEqual(casting_board.interview_on_stage(order, logs, lines[:9]), ("Charmer", 1))
        # Abel's answer is on screen, his "Bold, darling!" (same as Selena's) isn't yet
        self.assertEqual(casting_board.interview_on_stage(order, logs, lines[:11]), ("Charmer", 3))
        self.assertEqual(casting_board.interview_on_stage(order, logs, lines[:12]), ("Charmer", 4))

    def test_a_short_line_never_matches_inside_a_longer_one(self):
        state = after_interviews()
        state["dialogue_log"] = [
            {"speaker": "Abel", "text": "I agree with Selena.", "scope": "private", "listeners": ["You", "Charmer"]},
            {"speaker": "Selena", "text": "I agree.", "scope": "private", "listeners": ["You", "Villain"]},
        ]
        cards = board(state, all_interviews(state) + ["Abel: I agree with Selena."])
        self.assertEqual(cards["Selena"]["profile"]["with_you"], [])  # "I agree." isn't on screen yet
        self.assertEqual(cards["Abel"]["profile"]["with_you"], ["Abel: I agree with Selena."])

    def test_immunity_lasts_on_screen_until_that_rounds_elimination_is_shown(self):
        state = after_interviews()
        state["immune_pairs"] = [1]
        state = eliminate(state, ("You", "Villain"), round_=1)
        state["round_history"][-1]["immune_pairs"] = [1]
        state["immune_pairs"] = []  # the engine already cleared it
        shown = all_interviews(state) + ["Game: IMMUNITY: Abel & Dylan"]
        self.assertTrue(board(state, shown)["Abel"]["immune"])
        self.assertFalse(board(state, shown + ["ELIMINATED: Bella & Selena"])["Abel"]["immune"])

    def test_finalists_wait_for_the_last_elimination_on_screen(self):
        state = eliminate(after_interviews(), ("You", "Villain"), round_=1)
        state["phase"] = "final_pitches"  # the engine is already at the final
        self.assertEqual(board(state, all_interviews(state))["Abel"]["status"], "active")
        self.assertEqual(board(state, all_interviews(state) + ["ELIMINATED: Bella & Selena"])["Abel"]["status"],
                         "finalist")

    def test_notebook_cards_follow_the_same_pacing(self):
        state = after_interviews()
        for role, entry in state["caesar_notebook"].items():
            entry["id"] = "interview_" + role
        lines = all_interviews(state)
        # Abel's reaction "Bold, darling!" is Selena's too: his card waits for the second one
        self.assertEqual([c["name"] for c in casting_board.notebook_cards(state, NAMES, lines[:11])], ["Bella", "Selena"])
        self.assertEqual([c["name"] for c in casting_board.notebook_cards(state, NAMES, lines[:12])][0], "Abel")
        self.assertNotIn("quote", repr(casting_board.notebook_cards(state, NAMES, lines)))
        # "referenced" lights up only once the announcement that used the card is on screen
        state["caesar_trace"] = [{"moment": "pairing", "line": "Selena, meet Bella.", "cited": ["interview_Villain"]}]
        marked = lambda shown: [c["name"] for c in casting_board.notebook_cards(state, NAMES, shown) if c["referenced"]]
        self.assertEqual(marked(lines), [])
        self.assertEqual(marked(lines + ["Caesar: Selena, meet Bella."]), ["Selena"])
        state["caesar_trace"].append({"moment": "elimination", "line": "Goodbye, darlings.", "cited": []})
        self.assertEqual(marked(lines + ["Caesar: Selena, meet Bella.", "Caesar: Goodbye, darlings."]), [])
        state["caesar_trace"].append({"moment": "immunity", "line": "Secret.", "cited": ["interview_Charmer"]})
        self.assertEqual(marked(lines + ["Caesar: Secret."]), [])  # private moments never light anything
        # unpaced: the latest decision in time order, even when an earlier line is repeated
        state["caesar_trace"] = [{"moment": "pairing", "line": "A.", "cited": ["interview_Villain"]},
                                 {"moment": "elimination", "line": "B.", "cited": ["interview_Loyalist"]},
                                 {"moment": "tie-break", "line": "A.", "cited": ["interview_Charmer"]}]
        self.assertEqual(marked(casting_board.EVERYTHING), ["Abel"])

    def test_each_pair_shows_when_its_own_card_is_read(self):
        state = after_interviews()
        state["pairing_lines"] = ["Bella and Selena, a sweet start.", "Abel and Dylan, a loyal mess."]
        cards = board(state, all_interviews(state) + ["Caesar: Bella and Selena, a sweet start."])
        self.assertEqual(cards["Selena"]["partner"], "Bella")
        self.assertIsNone(cards["Abel"]["partner"])  # pair 2's card not read yet

    def test_pair_cards_keep_their_original_order_after_an_elimination(self):
        state = after_interviews()
        state["pairing_lines"] = ["Bella and Selena, a sweet start.", "Abel and Dylan, a loyal mess."]
        state = eliminate(state, ("You", "Villain"), round_=1)  # state["pairs"] shrinks to Abel & Dylan
        cards = board(state, all_interviews(state) + ["Caesar: Bella and Selena, a sweet start."])
        self.assertIsNone(cards["Abel"]["partner"])  # Abel's own card still unread
        self.assertEqual(cards["Selena"]["partner"], "Bella")

    def test_immunity_shows_when_its_announcement_is_read(self):
        state = after_interviews()
        state["immune_pairs"] = [1]
        self.assertFalse(board(state, all_interviews(state))["Abel"]["immune"])
        self.assertTrue(board(state, all_interviews(state) + ["Game: IMMUNITY: Abel & Dylan"])["Abel"]["immune"])

    def test_round_2_elimination_waits_for_its_own_line(self):
        state = after_interviews()
        state["cast"] = state["players"] = ["You", "Charmer", "Villain", "Loyalist", "Observer", "Strategist"]
        state["interview_order"] += ["Observer", "Strategist"]
        state["interview_log"].update(Observer=["Zayn: Hi, I'm Zayn.", "Caesar: Q?", "Zayn: A.", "Caesar: Hm."],
                                      Strategist=["Taylor: Hi, I'm Taylor.", "Caesar: Q2?", "Taylor: A2.", "Caesar: Hm2."])
        state["pairs"] = [("You", "Villain"), ("Charmer", "Loyalist"), ("Observer", "Strategist")]
        names = dict(NAMES, Observer="Zayn", Strategist="Taylor")
        state = eliminate(state, ("Observer", "Strategist"), round_=1)
        state = eliminate(state, ("Charmer", "Loyalist"), round_=2)
        shown = all_interviews(state) + ["ELIMINATED: Zayn & Taylor"]
        cards = board(state, shown, names)
        self.assertEqual(cards["Zayn"]["status"], "on_jury")
        self.assertNotEqual(cards["Abel"]["status"], "on_jury")  # round 2's line not read yet
        cards = board(state, shown + ["ELIMINATED: Abel & Dylan"], names)
        self.assertEqual(cards["Abel"]["status"], "on_jury")

    def test_during_interviews_unrevealed_doors_have_no_name(self):
        state = after_interviews()
        state["phase"], state["turn_index"] = "intro", 1
        cards = casting_board.casting_board(state, NAMES, all_interviews(state)[:5])
        self.assertEqual([c["status"] for c in cards], ["introduced", "on_stage", "coming_up", "coming_up"])
        self.assertEqual([c["name"] for c in cards[2:]], [None, None])

    def test_sightings_say_the_round_and_wait_until_read(self):
        state = after_interviews()
        state["action_notices"] = [
            {"round": 1, "clock": 1, "kind": "move", "people": ["Villain"], "room": "Beach",
             "origin": "Kitchen", "visible_to": ["You", "Villain"]},
            {"round": 1, "clock": 2, "kind": "start", "people": ["Villain", "Charmer"], "room": "Hammocks",
             "visible_to": ["Villain", "Charmer"]},  # the player wasn't there
        ]
        selena = board(state)["Selena"]
        self.assertTrue(selena["latest"].startswith("Round 1 · 1 pm · "))
        self.assertEqual([len(r["items"]) for r in selena["profile"]["activity"]], [1])
        self.assertEqual(board(state, all_interviews(state))["Selena"]["latest"], "No recent sightings")

    def test_a_repeated_notice_waits_for_its_own_turn(self):
        import screen_extras
        state = after_interviews()
        move = {"round": 1, "clock": 1, "kind": "move", "people": ["Villain"], "room": "Beach",
                "origin": "Kitchen", "visible_to": ["You", "Villain"]}
        state["action_notices"] = [move, dict(move, round=2)]  # the same walk, word for word, in round 2
        text = screen_extras.notice_line(move, NAMES)
        selena = board(state, all_interviews(state) + [text])["Selena"]
        self.assertEqual([r["round"] for r in selena["profile"]["activity"]], [1])
        selena = board(state, all_interviews(state) + [text, text])["Selena"]
        self.assertEqual([r["round"] for r in selena["profile"]["activity"]], [2, 1])

    def test_becoming_a_juror_never_unlocks_what_you_missed(self):
        state = after_interviews()
        missed = {"round": 1, "clock": 1, "kind": "start", "people": ["Villain", "Charmer"], "room": "Hammocks",
                  "visible_to": ["Villain", "Charmer"]}
        later = dict(missed, round=2)
        state["action_notices"] = [missed, later]
        state = eliminate(state, ("You", "Villain"), round_=1)
        self.assertFalse(casting_board.human_can_see(state, missed))  # round 1: they were still playing
        self.assertTrue(casting_board.human_can_see(state, later))  # round 2: watching from the jury box
        self.assertEqual([r["round"] for r in board(state)["Abel"]["profile"]["activity"]], [2])

    def test_bad_immunity_numbers_are_ignored(self):
        state = after_interviews()
        state["immune_pairs"] = [-1, 9]
        self.assertFalse(any(c["immune"] for c in board(state).values()))

    def test_private_lines_with_you_only_and_only_once_read(self):
        state = after_interviews()
        state["dialogue_log"] = [
            {"speaker": "Selena", "text": "I don't trust him.", "scope": "private", "listeners": ["You", "Villain"]},
            {"speaker": "Selena", "text": "SECRET-ELSEWHERE", "scope": "private", "listeners": ["Villain", "Charmer"]},
            {"speaker": "Selena", "text": "I don't trust him.", "scope": "private", "listeners": ["You", "Villain"]},
        ]
        self.assertEqual(board(state)["Selena"]["profile"]["with_you"],
                         ["Selena: I don't trust him.", "Selena: I don't trust him."])
        # the same words said again later stay hidden until the second time is on screen
        selena = board(state, all_interviews(state) + ["Selena: I don't trust him."])["Selena"]
        self.assertEqual(selena["profile"]["with_you"], ["Selena: I don't trust him."])

    def test_no_secrets_on_any_card(self):
        state = after_interviews()
        state["confessionals"] = {"Villain": "SECRET-CONFESSION"}
        state["opinions"] = {"Villain": {"You": 5}}
        text = repr(casting_board.casting_board(state, NAMES, EVERYTHING))
        for secret in ("SECRET-CONFESSION", "'Villain'", "'Charmer'", "'Loyalist'", "I do, obviously'", "quote", "opinions"):
            self.assertNotIn(secret, text)  # no role, not even as a key, and never the saved quote


def eliminate(state, pair, round_):
    """What the engine does at an elimination: the pair leaves pairs and players, joins the
    jury, and round_history keeps the round's pairs and who went home."""
    state["round_history"] = list(state.get("round_history") or []) + [
        {"round": round_, "pairs": [tuple(p) for p in state["pairs"]], "eliminated": list(pair)}]
    state["pairs"] = [p for p in state["pairs"] if tuple(p) != tuple(pair)]
    state["players"] = [p for p in state["players"] if p not in pair]
    state["eliminated"] = list(state.get("eliminated") or []) + list(pair)
    return state


@unittest.skipUnless(importlib.util.find_spec("streamlit") and importlib.util.find_spec("pandas"),
                     "Install requirements.txt to run the Streamlit check.")
class NotebookPanelTests(unittest.TestCase):
    def test_the_notebook_panel_opens_with_the_boards_pacing(self):
        import test_team_adapters as contract_tests
        contract_tests.TeamAdapterTests.run_contract(self, '''
        from pathlib import Path
        from streamlit.testing.v1 import AppTest
        import ui_test_steps
        at = AppTest.from_file(str(Path(game.__file__).with_name("app.py")), default_timeout=20).run()
        ui_test_steps.start_from_welcome(at)
        at.text_input[0].set_value("Bella")
        at.text_input[1].set_value("I juggle.")  # the fun fact and the three picks are required
        for radio in at.radio[:4]:  # pronouns, then the three casting picks
            radio.set_value(radio.options[0])
        next(b for b in at.button if b.label == "Join the island").click().run()
        html = lambda: " ".join(m.value for m in at.markdown)
        for _ in range(150):
            assert not at.exception, str(at.exception)
            state = at.session_state["state"]
            if "Here are your pairs" in html():
                break
            buttons = {b.key: b for b in at.button}
            if "phase_card_continue" in buttons:
                buttons["phase_card_continue"].click().run()
            elif "feed_next" in buttons:
                buttons["feed_next"].click().run()
            elif state["waiting_for"] == "intro":
                at.text_area[0].set_value("Trust matters to me.")
                next(b for b in at.button if b.label == "Answer Caesar").click().run()
            elif state["waiting_for"] == "partner_wish":
                next(b for b in at.button if b.label == "Send wish to Caesar ▸").click().run()
            else:
                raise AssertionError(state["waiting_for"])
        next(b for b in at.button if b.key == "top_caesar").click().run()
        assert not at.exception, str(at.exception)
        assert any(e.label == "🚪 Open profile" for e in at.expander)  # profiles unlock as their interviews are read
        ''')


if __name__ == "__main__":
    unittest.main()
