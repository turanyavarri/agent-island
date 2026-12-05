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
             "rooms": {"Fire Pit": [], "Beach": [], "Kitchen": [], "Hammocks": []}, "convos": [],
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
        self.assertTrue(any("2 moves and 2 private chats" in p for p in second["points"]))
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


class HelpingHandTests(unittest.TestCase):
    def test_it_reads_the_map_and_your_allowances(self):
        state = island(rooms={"Fire Pit": ["You", "Charmer", "Loyalist"], "Beach": [], "Kitchen": [],
                              "Hammocks": ["Paranoid", "Villain", "Chaos Agent"]})
        line = casting_board.helping_hand(state, NAMES)
        self.assertIn("Fire Pit with Abel and Dylan", line)
        self.assertIn("Your partner Justin is at the Hammocks", line)
        state = island(clock=1, rooms={"Fire Pit": [], "Beach": ["You", "Villain"], "Kitchen": [], "Hammocks": []})
        self.assertIn("Selena is here with you", casting_board.helping_hand(state, NAMES))

    def test_last_call_and_a_chat_in_progress(self):
        self.assertIn("Last call", casting_board.helping_hand(island(clock=3), NAMES))
        state = island(clock=1, rooms={"Beach": ["You", "Villain"]}, convos=[{"people": ["You", "Villain"]}])
        self.assertIn("talking with Selena", casting_board.helping_hand(state, NAMES))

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


if __name__ == "__main__":
    unittest.main()
