"""CAESAR'S REASONS (Julia: "i do wish at the end we had a reveal for caesar's rationale for his
decisions"): every call he made, explained after the show from only what he knew at the time."""
import os
import unittest

os.environ.setdefault("FAKE_AI", "1")

import caesar_reasons as cr

NAMES = {"You": "Julia", "Chaos Agent": "Abel", "Loyalist": "Taylor", "Observer": "Dylan",
         "Villain": "Hailey", "Paranoid": "Zayn"}
PAIRS = [["You", "Chaos Agent"], ["Loyalist", "Observer"], ["Villain", "Paranoid"]]
ANNOUNCE = "Julia and Abel, Taylor and Dylan, Hailey and Zayn. Off you go!"
IMMUNITY = "Hailey and Zayn, you're safe tonight. I have my reasons."
TIE = "Taylor and Dylan, I'm sending you home: you kept your notes to yourselves."


def game():
    return {
        "show_names": NAMES, "round": 2, "pairs": PAIRS[:2],
        "interview_log": {"You": ["Julia: Hi, I'm Julia."], "Loyalist": ["Taylor: I take notes."]},
        "partner_wishes": [{"wisher": "You", "wish": "Loyalist", "granted": False}],
        "pairing_announcement": ANNOUNCE,
        "transcript": ["Julia: Hi, I'm Julia.", "Taylor: I take notes.", f"Caesar: {ANNOUNCE}",
                       f"Caesar: {IMMUNITY}", "Dylan: Round one at the Fire Pit.", f"Caesar: {TIE}",
                       "Game: ELIMINATED: Taylor & Dylan", "Abel: Round two talk, after the vote."],
        "round_history": [{"round": 1, "pairs": PAIRS, "immune_pairs": [2]}, {"round": 2, "pairs": PAIRS[:2], "immune_pairs": []}],
        "caesar_rankings": {"1": {"ranking": [2, 0, 1], "pairs": PAIRS}},
        "_host_predictions": [{"round": 1, "pair_number": 0, "pairs": PAIRS},
                              {"round": 2, "pair_number": 0, "pairs": PAIRS[:2]}],
        "caesar_trace": [{"moment": "immunity", "line": IMMUNITY}, {"moment": "tie-break", "line": TIE}],
        "jury_spokespeople": [{"person": "Observer", "pair": ["Loyalist", "Observer"]}],
        "pair_chats": [{"kind": "jury_pair", "people": ["Loyalist", "Observer"], "lines": ["Taylor: Jury talk."]}],
    }


class CaesarReasonsTests(unittest.TestCase):
    def test_every_call_is_found_with_only_what_he_knew_then(self):
        found = {c["moment"] + str(c["round"]): c for c in cr.calls(game())}
        self.assertEqual(set(found), {"pairing1", "immunity1", "prediction2", "spokesperson2", "tie-breakNone"})
        self.assertIn("Julia & Abel", found["pairing1"]["decision"])
        self.assertIn("He granted 0 of 1 partner wishes", found["pairing1"]["decision"])
        self.assertIn("Julia wanted Taylor (not granted)", "\n".join(found["pairing1"]["known"]))  # he saw the wish
        self.assertIn("Immunity to Hailey & Zayn", found["immunity1"]["decision"])
        self.assertIn("secret bet that Julia & Abel", found["immunity1"]["decision"])
        # no hindsight: the immunity call knows nothing said after it; round 2's bet nothing after round 1's vote
        self.assertNotIn("Dylan: Round one at the Fire Pit.", found["immunity1"]["known"])
        self.assertIn("Game: ELIMINATED: Taylor & Dylan", found["prediction2"]["known"])
        self.assertNotIn("Abel: Round two talk, after the vote.", found["prediction2"]["known"])
        self.assertEqual(found["spokesperson2"]["known"], ["Taylor: Jury talk."])  # that pair's own chat
        self.assertEqual(found["tie-breakNone"]["reason"], TIE)  # said on air: used as is
        self.assertIn("who went home", found["tie-breakNone"]["decision"])

    def test_explain_asks_for_each_call_and_keeps_on_air_reasons(self):
        asked = []
        def ask(question):
            asked.append(question)
            return {"reason": "Because of what they said."}
        rows = cr.explain(game(), ask=ask)
        self.assertEqual(len(asked), 4)  # pairing, immunity, round 2 bet, spokesperson; not the tie-break
        self.assertTrue(all("No hindsight" in q for q in asked))
        self.assertTrue(all("This call really happened" in q for q in asked))  # never "I didn't place a bet"
        bet = next(q for q in asked if "privately bet that Julia & Abel would go home" in q)
        self.assertIn("never said it on air", bet)
        pick = next(q for q in asked if "Why Dylan?" in q)
        self.assertIn("you picked Dylan, not Taylor", pick)
        self.assertIn("not how they voted", pick)  # the pick, not the vote
        tie = next(r for r in rows if r["moment"] == "tie-break")
        self.assertEqual((tie["reason"], tie["on_air"]), (TIE, True))

    def test_a_rejected_reply_gets_one_more_try_and_says_why(self):
        replies = iter([{"reason": "word " * 140}, {"reason": "Because they bickered."}] * 10)
        rows = cr.explain(game(), ask=lambda q: next(replies))
        self.assertTrue(all(r["reason"] in ("Because they bickered.", TIE) for r in rows))
        rows = cr.explain(game(), ask=lambda q: {"reason": "word " * 140})
        pairing = next(r for r in rows if r["moment"] == "pairing")
        self.assertEqual(pairing["reason"], cr.NO_REASON)
        self.assertEqual(pairing["_problems"], ["too long (140 words)"] * 2)

    def test_a_bad_or_revealing_reason_is_never_shown(self):
        for reply in ({"reason": "Julia is clearly the human."}, None, {"reason": "word " * 140}):
            rows = cr.explain(game(), ask=lambda q, reply=reply: reply)
            self.assertTrue(all(r["reason"] in (cr.NO_REASON, TIE) for r in rows), reply)

    def test_the_script_needs_live_ai(self):
        import explain_caesar, llm
        if llm.FAKE_AI:
            self.assertEqual(explain_caesar.main(["nothing.json"]), 1)


if __name__ == "__main__":
    unittest.main()
