"""The screen's small words: name messages, the stay label and Island Time costs."""

import unittest

import human
import show_words
from agents import SHOW_NAMES


class ScreenWordsTests(unittest.TestCase):
    def test_name_messages_say_what_is_wrong(self):
        contestant = next(name for role, name in SHOW_NAMES.items() if role != "You")
        self.assertEqual(human.name_message(contestant), show_words.NAME_TAKEN.format(name=contestant))
        self.assertEqual(human.name_message("Caesar"), show_words.NAME_RESERVED)
        self.assertEqual(human.name_message("B3lla"), show_words.NAME_INVALID)
        self.assertEqual(human.name_message(""), show_words.NAME_INVALID)
        self.assertEqual(human.name_message("Bella"), "")
        self.assertTrue(human.is_valid_player_name("Mary-Jo"))
        self.assertFalse(human.is_valid_player_name(contestant.lower()))

    def test_stay_is_one_word_everywhere(self):
        # The spec's three actions are Stay, Move and Start private chat.
        for room in ("Fire Pit", "Beach", "Hot Tub", "Hammocks", None):
            self.assertEqual(human.stay_label(room), "Stay")
        view = {"action_options": {"stay": True}, "rooms": {"Beach": ["You"]}, "convos": []}
        self.assertIn(("Stay", {"kind": "stay"}), human.island_menu(view))

    def test_every_action_has_a_cost(self):
        for kind in ("chat", "move", "stay", "listen", "leave"):
            self.assertTrue(show_words.ISLAND_ACTIONS[kind]["cost"])


if __name__ == "__main__":
    unittest.main()