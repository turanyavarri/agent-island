"""Replays and the public preview: no API key needed to watch or try the game."""

import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import llm
import make_replay
import replay


def line(round_number, clock, speaker, text, listeners, scope="public", room=None, participants=None, convo=None):
    entry = {"round": round_number, "clock": clock, "speaker": speaker, "text": text, "scope": scope,
             "listeners": listeners, "room": room}
    if participants is not None:
        entry["participants"] = participants
        entry["convo_id"] = convo
    return entry


EVERYONE = ["You", "Charmer", "Villain", "Observer"]


def sample_record(**changes):
    record = {
        "phase": "finished", "ai_mode": "real", "island_mode": "quick", "model": "claude-haiku-5-5",
        "saved_at": "2026-12-08T19:30:00", "cast": EVERYONE, "player_display_name": "Julia",
        "show_names": {"You": "You", "Charmer": "Abel", "Villain": "Selena", "Observer": "Zayn"},
        "settings": {"beats": 4}, "pairing_announcement": "Zayn keeps the hood closed.",
        "winner": ["Observer", "You"], "pairs": [["Observer", "You"], ["Charmer", "Villain"]],
        "action_notices": [
            {"round": 1, "clock": 0, "kind": "move", "people": ["You"], "room": "Beach", "visible_to": ["You"]},
            {"round": 1, "clock": 0, "kind": "move", "people": ["Villain"], "room": "Kitchen", "visible_to": ["Villain"]},
        ],
        "dialogue_log": [
            line(0, None, "Caesar", "And we're live!", EVERYONE),
            line(0, None, "You", "Hi, I'm Julia.", EVERYONE),
            line(0, None, "Caesar", "Zayn keeps the hood closed.", EVERYONE),
            line(1, None, "Game", "IMMUNITY: Zayn & Julia", EVERYONE),
            line(1, 0, "Caesar", "Everyone to your spots!", EVERYONE),
            line(1, 0, "Villain", "Just the two of us, Abel.", ["Villain", "Charmer"], "private", "Kitchen",
                 ["Villain", "Charmer"], 7),
            line(1, 0, "You", "Who do you trust?", ["You", "Observer"], "private", "Beach", ["You", "Observer"], 8),
            line(1, 0, "Observer", "Nobody yet.", ["You", "Observer"], "private", "Beach", ["You", "Observer"], 8),
            line(1, 2, "Caesar", "Last call, darlings!", EVERYONE),
            line(1, None, "Observer", "Same answer as before.", ["You", "Observer"], "private", "vote_huddle",
                 ["You", "Observer"], 9),
            line(1, 4, "Caesar", "The votes are in.", EVERYONE),
            line(1, None, "Charmer", "Selena, I'm not voting for them.", ["Charmer", "Villain"], "jury"),
            line(1, 4, "Game", "THE JURY'S CHOICE: Zayn & Julia", EVERYONE),
        ],
    }
    record.update(changes)
    return record


def titles(scenes):
    return [scene["title"] for scene in scenes]


def texts(scenes):
    return [item["text"] for scene in scenes for item in scene["items"]]


class SceneTests(unittest.TestCase):
    def test_human_view_skips_what_the_human_never_heard(self):
        scenes = replay.build_scenes(sample_record())
        self.assertNotIn("Just the two of us, Abel.", texts(scenes))
        self.assertNotIn("Selena, I'm not voting for them.", texts(scenes))
        self.assertIn("Nobody yet.", texts(scenes))
        self.assertFalse(any(item.get("unheard") for scene in scenes for item in scene["items"]))

    def test_unheard_lines_are_included_and_marked(self):
        scenes = replay.build_scenes(sample_record(), show_unheard=True)
        items = [item for scene in scenes for item in scene["items"]]
        secret = next(item for item in items if item["text"] == "Just the two of us, Abel.")
        self.assertTrue(secret["unheard"])
        label = next(item for item in items if item["kind"] == "label" and item["unheard"])
        self.assertEqual(label["text"], "Private chat: Selena & Abel · Kitchen (the human never heard this)")
        self.assertIn("Jury deliberation", titles(scenes))

    def test_scenes_follow_the_game(self):
        scenes = replay.build_scenes(sample_record(), show_unheard=True)
        self.assertEqual(titles(scenes), [
            "Casting · meet the islanders", "The pairing", "Round 1", "Round 1 · 12 PM", "Round 1 · 2 PM",
            "Round 1 · partner check-in before the vote", "Round 1 · 4 PM · the vote", "Jury deliberation",
            "The verdict"])

    def test_names_banners_moves_and_fake_rooms(self):
        scenes = replay.build_scenes(sample_record())
        items = [item for scene in scenes for item in scene["items"]]
        self.assertIn({"kind": "line", "speaker": "Julia", "text": "Hi, I'm Julia.", "host": False, "unheard": False}, items)
        self.assertIn({"kind": "banner", "text": "IMMUNITY: Zayn & Julia"}, items)
        self.assertIn({"kind": "notice", "text": "Julia walks to the Beach"}, items)
        self.assertNotIn("Selena walks to the Kitchen", texts(scenes))  # the human couldn't see that move
        huddle = next(item for item in items if item["kind"] == "label" and "Same" not in item["text"]
                      and "Zayn" in item["text"] and "Beach" not in item["text"])
        self.assertEqual(huddle["text"], "Private chat: Julia & Zayn")  # vote_huddle isn't a place

    def test_summary_and_state(self):
        record = sample_record()
        self.assertEqual(replay.summary(record),
                         "Quick game · 4 contestants · Julia played the human · claude-haiku-5-5 · 2026-12-08")
        state = replay.as_state(record)
        self.assertEqual(state["winner"], ("Observer", "You"))
        self.assertEqual(state["pairs"][0], ("Observer", "You"))
        self.assertEqual(record["winner"], ["Observer", "You"])  # the loaded record is left alone


class MakeReplayTests(unittest.TestCase):
    def save(self, folder, record):
        path = Path(folder) / "game.json"
        path.write_text(json.dumps(record), encoding="utf-8")
        return str(path)

    def test_copies_a_finished_real_game_to_its_mode(self):
        with tempfile.TemporaryDirectory() as folder:
            path = make_replay.make_replay(self.save(folder, sample_record()), folder=os.path.join(folder, "replays"))
            self.assertTrue(path.endswith(os.path.join("replays", "quick.json")))
            self.assertEqual(replay.available(os.path.join(folder, "replays")), ["quick"])
            self.assertEqual(replay.load("quick", os.path.join(folder, "replays"))["player_display_name"], "Julia")

    def test_refuses_simulated_or_unfinished_games(self):
        with tempfile.TemporaryDirectory() as folder:
            for changes, reason in (({"ai_mode": "fake"}, "simulated"), ({"phase": "vote"}, "isn't finished"),
                                    ({"dialogue_log": []}, "no dialogue log")):
                with self.assertRaisesRegex(ValueError, reason):
                    make_replay.make_replay(self.save(folder, sample_record(**changes)), folder=folder)
            self.assertEqual(replay.available(folder), [])


class KeyTests(unittest.TestCase):
    def test_has_key_follows_the_provider_key(self):
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "  "}), patch.object(llm, "AI_PROVIDER", "anthropic"):
            self.assertFalse(llm.has_key())
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "sk-test"}), patch.object(llm, "AI_PROVIDER", "anthropic"):
            self.assertTrue(llm.has_key())


@unittest.skipUnless(importlib.util.find_spec("streamlit"), "Install requirements.txt to run the app checks.")
class PreviewScreenTests(unittest.TestCase):
    def welcome(self, key):
        from streamlit.testing.v1 import AppTest
        env = {"ANTHROPIC_API_KEY": key} if key else {}
        with patch.dict(os.environ, env, clear=False):
            if not key:
                os.environ.pop("ANTHROPIC_API_KEY", None)
            with patch.object(llm, "AI_PROVIDER", "anthropic"):
                return AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=30).run()

    def test_without_a_key_simulated_replies_are_locked_on(self):
        at = self.welcome(None)
        self.assertFalse(at.exception)
        toggle = at.toggle(key="w_fake")
        self.assertTrue(toggle.value)
        self.assertTrue(toggle.disabled)
        self.assertTrue(any("Interactive preview" in m.value for m in at.markdown))

    def test_with_a_key_the_presenter_can_choose(self):
        at = self.welcome("sk-test")
        self.assertFalse(at.exception)
        self.assertFalse(at.toggle(key="w_fake").disabled)
        self.assertFalse(any("Interactive preview" in m.value for m in at.markdown))


if __name__ == "__main__":
    unittest.main()
