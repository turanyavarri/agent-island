"""Tests for screen_extras.py (Turanya's screen helpers). No AI calls."""
import os
import tempfile
import unittest

os.environ["FAKE_AI"] = "1"

import game
import human
import island
import llm
import screen_extras as extras
import show_words

NAMES = {"Charmer": "Abel", "Villain": "Selena", "Loyalist": "Dylan", "Chaos Agent": "Hailey",
         "Paranoid": "Justin", "Observer": "Zayn", "Strategist": "Taylor", "You": "Tess"}


def notice(kind, people, room="Beach", origin=None):
    return {"round": 1, "clock": 1, "kind": kind, "people": people, "room": room,
            "origin": origin, "visible_to": people}


def island_state():
    """Island Time set up straight from Bella's engine (no AI calls), waiting on the player."""
    human.set_player_name("Tess")
    state = game.new_game()
    state.update(round=1, pairs=[("You", "Charmer"), ("Villain", "Loyalist"), ("Observer", "Chaos Agent")])
    island.prepare(state, "quick", private_visibility="participants", quota_policy="starter")
    state["waiting_for"] = "island_action"
    state["opinions"] = {p: {"You": 3} for p in state["players"] if p != "You"}
    return state


class NoticeTests(unittest.TestCase):
    def test_the_player_is_never_a_capital_you_mid_sentence(self):
        line = extras.notice_line(notice("start", ["Villain", "You"]), NAMES)
        self.assertIn("aside", line)
        self.assertNotIn("You", line)
        self.assertIn(" you aside", line)
        replay = extras.notice_line(notice("start", ["Villain", "You"]), NAMES, human="Julia")
        self.assertIn(" Julia aside", replay)

    def test_julias_wording_and_pronouns(self):
        self.assertEqual(extras.notice_line(notice("move", ["Villain"], origin="Fire Pit"), NAMES),
                         "Selena's turn: she walks to the Beach.")
        self.assertEqual(extras.notice_line(notice("start", ["Charmer", "Loyalist"]), NAMES),
                         "Abel's turn: he pulls Dylan aside at the Beach.")
        self.assertEqual(extras.notice_line(notice("leave", ["Chaos Agent", "Charmer"]), NAMES),
                         "Hailey walks away from Abel.")
        self.assertEqual(extras.notice_line(notice("finished", ["Charmer", "Villain"]), NAMES),
                         "Abel and Selena finish their chat at the Beach.")

    def test_players_own_moves_say_you(self):
        self.assertEqual(extras.notice_line(notice("move", ["You"]), NAMES), "You walk to the Beach.")
        self.assertEqual(extras.notice_line(notice("start", ["You", "Villain"]), NAMES),
                         "You pull Selena aside at the Beach.")

    def test_every_engine_notice_kind_has_a_line(self):
        for kind in ("move", "start", "leave", "finished", "time_up"):
            self.assertTrue(extras.notice_line(notice(kind, ["Charmer", "Villain"]), NAMES))


class PlayTests(unittest.TestCase):
    def test_turn_banner_and_hints_from_a_real_game(self):
        state = island_state()
        banner = extras.turn_banner_text(state)
        self.assertTrue(banner.startswith(("Your turn", "You're talking with", "Last call")), banner)
        state["waiting_for"] = None
        self.assertEqual(extras.turn_banner_text(state), "")

        hints = extras.relationship_hints(state, NAMES)
        self.assertLessEqual(len(hints), 2)
        for hint in hints:
            self.assertFalse(any(ch.isdigit() for ch in hint), "hints never show the score")

    def test_hints_only_for_people_near_you(self):
        state = {"players": ["You", "Charmer", "Villain"], "convos": [],
                 "rooms": {"Beach": ["You", "Charmer"], "Hot Tub": ["Villain"]},
                 "opinions": {"Charmer": {"You": 4}, "Villain": {"You": -5}}}
        hints = extras.relationship_hints(state, NAMES)
        self.assertEqual(hints, [show_words.relationship_hint("Abel", 4)])

    def test_who_youre_talking_with_comes_first_and_only_if_still_here(self):
        opinions = {"Charmer": {"You": 4}, "Villain": {"You": -5}, "Loyalist": {"You": 1}}
        state = {"players": ["You", "Charmer", "Villain", "Loyalist"],
                 "rooms": {"Beach": ["You", "Charmer", "Villain", "Loyalist"]}, "opinions": opinions,
                 "convos": [{"kind": "private", "room": "Beach", "people": ["You", "Loyalist"]}]}
        hints = extras.relationship_hints(state, NAMES)
        self.assertEqual(len(hints), 2)  # never more than two
        self.assertEqual(hints[0], show_words.relationship_hint(NAMES["Loyalist"], 1))  # your chat partner first
        # they walked off: the people still here instead
        state["rooms"] = {"Beach": ["You", "Charmer", "Villain"], "Hot Tub": ["Loyalist"]}
        hints = extras.relationship_hints(state, NAMES)
        self.assertNotIn(show_words.relationship_hint(NAMES["Loyalist"], 1), hints)
        # alone: nothing
        state["rooms"] = {"Beach": ["You"], "Hot Tub": ["Charmer", "Villain", "Loyalist"]}
        self.assertEqual(extras.relationship_hints(state, NAMES), [])

    def test_no_hints_after_youre_voted_out(self):
        state = {"players": ["Charmer"], "rooms": {"Beach": ["Charmer"]}, "convos": [],
                 "opinions": {"Charmer": {"You": 4}}}
        self.assertEqual(extras.relationship_hints(state, NAMES), [])

    def test_last_call_is_the_final_hour_only(self):
        state = {"phase": "island_hour", "clock": 3, "settings": {"beats": 4}}
        self.assertTrue(extras.last_call_now(state))
        state["clock"] = 2
        self.assertFalse(extras.last_call_now(state))

    def test_quips_rotate_and_stay_put_between_redraws(self):
        self.assertEqual(extras.waiting_quip(3), extras.waiting_quip(3))
        self.assertIn(extras.waiting_quip(0), show_words.WAITING_QUIPS)
        self.assertNotEqual(extras.waiting_quip(0), extras.waiting_quip(1))


class ProducerAndCastingTests(unittest.TestCase):
    def test_relationship_words_and_dashes(self):
        state = {"opinions": {"Charmer": {"You": 4, "Villain": None}, "Villain": {"You": -5, "Charmer": 0}}}
        table = extras.opinion_words_table(state, lambda p: NAMES[p])
        self.assertEqual(table["Abel"]["Tess"], "loves")
        self.assertEqual(table["Abel"]["Abel"], "—")
        self.assertEqual(table["Abel"]["Selena"], "—")
        self.assertEqual(table["Selena"]["Tess"], "can't stand")

    def test_cut_off_rows_read_the_token_log(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "token_log.csv")
            with open(path, "w") as file:
                file.write("time,kind,prompt_tokens,completion_tokens,total_tokens,seconds,result,fake\n")
                file.write("2026-12-04 21:00:00,host_say,900,500,1400,2.1,cut,0\n")
                file.write("2026-12-04 21:00:05,agent_say,800,40,840,1.0,ok,0\n")
            rows = extras.cut_off_rows(path)
        self.assertEqual([row["Call"] for row in rows], ["host_say"])
        self.assertEqual(extras.cut_off_rows("/no/such/file.csv"), [])

    def test_fun_fact_is_short_optional_and_saved(self):
        state = {}
        self.assertEqual(extras.save_fun_fact(state, "   "), "")
        self.assertNotIn("player_fun_fact", state)
        extras.save_fun_fact(state, "I  once won a\npie-eating contest")
        self.assertEqual(state["player_fun_fact"], "I once won a pie-eating contest")
        self.assertLessEqual(len(extras.clean_fun_fact("x" * 500)), extras.FUN_FACT_MAX)


if __name__ == "__main__":
    unittest.main()