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



ROOT = Path(__file__).resolve().parent


class RealRecordingTests(unittest.TestCase):
    """The two committed replays (real games), not sample records."""

    def recordings(self):
        for mode in ("quick", "standard"):
            yield mode, replay.load(mode)

    def test_both_recordings_load_and_validate(self):
        for mode, record in self.recordings():
            self.assertEqual(replay.problems(record, mode), [], mode)

    def test_every_hour_of_every_round_has_a_checkpoint(self):
        for mode, record in self.recordings():
            ids = [cp["id"] for cp in replay.build_checkpoints(record)]
            self.assertEqual(len(ids), len(set(ids)), mode)
            beats = record["settings"]["beats"]
            for past in record["round_history"]:
                for clock in range(beats):
                    self.assertIn(f"r{past['round']}-h{clock}", ids, mode)
                for stage in ("strategy", "checkin", "vote"):
                    self.assertIn(f"r{past['round']}-{stage}", ids, mode)
            self.assertEqual(ids[:3], ["picks", "casting", "pairing"])
            self.assertEqual(ids[-3:], ["final-pitches", "final-jury", "final-verdict"])

    def test_every_recorded_line_is_placed_exactly_once_in_order(self):
        for mode, record in self.recordings():
            placed = [index for cp in replay.build_checkpoints(record) for index, _ in cp["entries"]]
            self.assertEqual(sorted(placed), list(range(len(record["dialogue_log"]))), mode)

    def test_nothing_from_later_shows_up_early(self):
        for mode, record in self.recordings():
            for cp in replay.build_checkpoints(record):
                for _, entry in cp["entries"]:
                    if cp["round"] and cp["kind"] not in ("pitches", "jury", "verdict"):
                        self.assertEqual(entry.get("round"), cp["round"], (mode, cp["id"]))
                    if cp["kind"] == "hour":
                        self.assertEqual(entry.get("clock"), cp["clock"], (mode, cp["id"]))
                    if replay._is_verdict(entry):
                        self.assertEqual(cp["id"], "final-verdict", mode)

    def test_vote_totals_and_eliminations_come_from_round_history(self):
        # whichever games are installed: the replay's numbers are the ones its game recorded
        for mode, record in self.recordings():
            for past in record["round_history"]:
                totals = [past["totals"].get(str(i), 0) for i in range(len(past["pairs"]))]
                self.assertEqual([votes for _, votes in replay.vote_rows(record, past["round"])], totals, mode)
                self.assertEqual(replay.round_record(record, past["round"])["eliminated"], past["eliminated"], mode)
        standard = replay.load("standard")
        out = next((past["round"] for past in standard["round_history"] if "You" in past["eliminated"]), None)
        if out is not None:
            self.assertEqual(replay.out_in_round(standard), out)  # the player goes on to the jury
        history = standard["round_history"]
        if len(history) > 1 and history[0].get("immune_pairs"):
            self.assertEqual(replay.round_record(standard, 2).get("immune_pairs"), [])  # immunity doesn't carry over

    def test_recorded_names_are_used_not_the_demo_day_cast(self):
        for mode in ("quick", "standard"):
            record = replay.load(mode)
            for role, name in (record.get("show_names") or {}).items():
                self.assertEqual(replay.names(record)[role], name, mode)
            self.assertEqual(replay.names(record)["You"], "Julia")

    def test_the_rebuilt_map_agrees_with_every_line_said_in_a_room(self):
        for mode, record in self.recordings():
            for past in record["round_history"]:
                for clock in range(record["settings"]["beats"]):
                    rooms, unknown, _ = replay.rooms_at(record, past["round"], clock)
                    self.assertEqual(unknown, [], (mode, past["round"], clock))
                    where = {p: room for room, people in rooms.items() for p in people}
                    for entry in record["dialogue_log"]:
                        if (entry.get("round"), entry.get("clock")) == (past["round"], clock) \
                                and entry.get("room") in replay.ROOMS and entry.get("scope") in ("private", "room"):
                            self.assertEqual(where.get(entry["speaker"]), entry["room"], (mode, entry["text"][:40]))
            last = record["round_history"][-1]["round"]
            rooms, _, _ = replay.rooms_at(record, last, record["settings"]["beats"] - 1)
            self.assertEqual({k: sorted(v) for k, v in rooms.items()},
                             {k: sorted(v) for k, v in record["rooms"].items()}, mode)

    def test_a_saved_snapshot_wins_over_rebuilding(self):
        record = replay.load("quick")
        snap = {"Fire Pit": ["You"], "Beach": [], "Kitchen": [], "Hammocks": []}
        record["room_snapshots"] = [{"round": 1, "clock": 0, "rooms": snap}]
        self.assertEqual(replay.rooms_at(record, 1, 0)[0], snap)
        self.assertNotEqual(replay.rooms_at(record, 1, 1)[0], snap)  # older hours still rebuild

    def test_an_unrecorded_room_is_marked_unknown_not_guessed(self):
        record = replay.load("standard")
        record["action_notices"] = [n for n in record["action_notices"] if n.get("round") != 1]
        record["dialogue_log"] = [e for e in record["dialogue_log"] if e.get("round") != 1]
        record["room_snapshots"] = [s for s in record.get("room_snapshots") or [] if s.get("round") != 1]  # newer games save the map hourly
        rooms, unknown, _ = replay.rooms_at(record, 1, 0)
        self.assertEqual(sorted(unknown), sorted(replay.roster_for(record, 1)))
        self.assertFalse(any(rooms.values()))

    def test_the_board_and_notebooks_open_as_they_were_at_that_moment(self):
        import casting_board
        record = replay.load("standard")
        checkpoints = replay.build_checkpoints(record)
        ids = [cp["id"] for cp in checkpoints]
        state, names = replay.as_state(record), replay.names(record)
        def card(at, name):
            cards = casting_board.casting_board(state, names, replay.snapshot_lines(record, checkpoints, ids.index(at)))
            return next(c for c in cards if c["name"] == name)
        first = record["round_history"][0]
        partner = next(p for pair in first["pairs"] if "You" in pair for p in pair if p != "You")
        immune = names[first["pairs"][first["immune_pairs"][0]][0]] if first.get("immune_pairs") else None
        out_first = [names[p] for p in first["eliminated"]]
        later = next(names[p] for past in record["round_history"][1:] for p in past["eliminated"])  # out in round 2
        self.assertIsNone(card("casting", "Julia")["partner"])          # no pairs yet
        self.assertEqual(card("pairing", "Julia")["partner"], names[partner])
        if immune:
            self.assertEqual(card("pairing", immune)["status_text"], "Still in")
            self.assertIn("Immune", card("r1-start", immune)["status_text"])
        self.assertEqual(card("r1-h5", "Julia")["status_text"], "Still in")  # not out before the vote
        self.assertEqual(card("r1-vote", out_first[0])["status_text"], "On the jury")
        self.assertEqual(card("r1-vote", later)["status_text"], "Still in")  # round 2 hasn't happened
        self.assertEqual(replay.snapshot_notebook(record, checkpoints, ids.index("r1-h5")), [])
        self.assertEqual([n["round"] for n in replay.snapshot_notebook(record, checkpoints, ids.index("r1-notebook"))], [1])

    def test_the_full_transcript_is_paced_to_the_moment(self):
        record = replay.load("quick")
        checkpoints = replay.build_checkpoints(record)
        ids = [cp["id"] for cp in checkpoints]
        self.assertEqual(replay.snapshot_record(record, checkpoints, 0)["dialogue_log"], [])  # the casting card
        at_casting = replay.snapshot_record(record, checkpoints, ids.index("casting"))["dialogue_log"]
        self.assertTrue(at_casting and all(e["round"] == 0 for e in at_casting))
        before_vote = replay.snapshot_record(record, checkpoints, ids.index("r1-checkin"))["dialogue_log"]
        self.assertFalse(any("eliminated pair is" in e["text"] for e in before_vote))
        self.assertEqual(len(replay.snapshot_record(record, checkpoints, len(ids) - 1)["dialogue_log"]),
                         len(record["dialogue_log"]))

    def test_all_four_endings_come_from_the_records(self):
        """Fixtures shaped like the engine's real states: jury_winner is the jury's pair, and after a
        secret win round_flow replaces winner with the human alone."""
        import reveal
        base = {"features": {"detection": True}, "round_history": [{"round": 1, "eliminated": ["Villain", "Observer"]}]}
        ours, theirs = ["You", "Loyalist"], ["Charmer", "Paranoid"]
        cases = {"both": {"jury_winner": ours, "winner": ["You"], "human_named": False},
                 "jury": {"jury_winner": ours, "winner": ours, "human_named": True},
                 "secret": {"jury_winner": theirs, "winner": ["You"], "human_named": False},
                 "none": {"jury_winner": theirs, "winner": theirs, "human_named": True}}
        for key, fields in cases.items():
            result = reveal.final_outcome(dict(base, **fields))
            self.assertEqual(result["key"], key, key)
            self.assertEqual(list(result["jury_pair"]), fields["jury_winner"], key)
        undecided = reveal.final_outcome(dict(base, jury_winner=theirs, winner=theirs, human_named=None))
        self.assertEqual((undecided["key"], undecided["secret_won"]), ("none", False))
        off = reveal.final_outcome(dict(base, features={}, jury_winner=theirs, winner=theirs, human_named=False))
        self.assertEqual(off["key"], "none")
        legacy = reveal.final_outcome(dict(base, winner=ours, human_named=True))  # no jury_winner saved
        self.assertEqual(legacy["key"], "jury")
        for mode in ("quick", "standard"):  # whichever games are installed: the ending their records give
            record = replay.load(mode)
            jury, secret = "You" in (record.get("jury_winner") or []), record.get("human_named") is False
            key = "both" if jury and secret else "jury" if jury else "secret" if secret else "none"
            out = next((past["round"] for past in record["round_history"] if "You" in past["eliminated"]), None)
            result = reveal.final_outcome(record)
            self.assertEqual(result["key"], key, mode)
            if out is not None:
                self.assertEqual(result["out_round"], out, mode)
            named = {g["guesser"] for g in record.get("human_guesses") or [] if g.get("guess") == "You"}
            self.assertEqual(result["named_by"], len(named), mode)  # everyone who ever named the human

    def test_public_replays_leave_out_debug_fields(self):
        for mode, record in self.recordings():
            self.assertFalse(make_replay.DEBUG_FIELDS & set(record), mode)


class ReplayScreenTests(unittest.TestCase):
    """Watching a replay through the real app: every checkpoint, no AI, files untouched."""

    def test_watch_both_replays_without_any_ai_call(self):
        try:
            from streamlit.testing.v1 import AppTest
        except ImportError:
            self.skipTest("Streamlit isn't installed")
        before = {mode: Path(replay.replay_path(mode)).read_bytes() for mode in ("quick", "standard")}
        never = lambda *a, **k: (_ for _ in ()).throw(AssertionError("a replay called the AI"))
        with patch.object(llm, "ask_ai", never), patch.object(llm, "ask_ai_json", never):
            for mode in ("quick", "standard"):
                at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
                at.button(key=f"replay_{mode}").click().run()
                self.assertFalse(at.exception, at.exception)
                ids = [cp["id"] for cp in replay.build_checkpoints(replay.load(mode))]
                for number, cp in enumerate(ids):
                    self.assertEqual(at.session_state.replay_cp, cp)
                    if number == 5:  # the hidden-chats switch never moves you to another moment
                        at.toggle(key="replay_unheard").set_value(True).run()
                        self.assertEqual(at.session_state.replay_cp, cp)
                    if number < len(ids) - 1:
                        at.button(key="replay_next").click().run()
                        self.assertFalse(at.exception, (mode, cp, at.exception))
                self.assertTrue(at.button(key="replay_next").disabled)
                at.button(key="replay_prev").click().run()
                self.assertEqual(at.session_state.replay_cp, ids[-2])
                at.selectbox(key="replay_jump").set_value(ids[3]).run()
                self.assertEqual(at.session_state.replay_cp, ids[3])
                for key in ("replay_board", "replay_caesar", "replay_mine"):  # the interactive snapshot
                    at.button(key=key).click().run()
                    self.assertFalse(at.exception, (mode, key, at.exception))
                text = " ".join(m.value for m in at.markdown)
                at.button(key="replay_reveal").click().run()
                self.assertFalse(at.exception, at.exception)
                at.button(key="reveal_open").click().run()
                self.assertEqual(len([b for b in at.button if b.key and b.key.startswith("reveal_nav_")]), 13)  # 9 discoveries incl. Caesar's reasons, board, 2 notebooks, wrap
                at.button(key="end_reveal").click().run()
                self.assertEqual(at.session_state.replay_cp, ids[3])  # back where you were
                at.button(key="replay_leave").click().run()
                self.assertNotIn("replay_mode", at.session_state)
        after = {mode: Path(replay.replay_path(mode)).read_bytes() for mode in ("quick", "standard")}
        self.assertEqual(before, after)

    def test_no_partner_in_the_top_bar_before_the_pairing(self):
        try:
            from streamlit.testing.v1 import AppTest
        except ImportError:
            self.skipTest("Streamlit isn't installed")
        record = replay.load("quick")
        first = record["round_history"][0]["pairs"]
        partner = replay.names(record)[next(p for pair in first if "You" in pair for p in pair if p != "You")]
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
        at.button(key="replay_quick").click().run()
        for expected_partner in (False, False, True):  # the casting card, the interviews, the pairing
            top = " ".join(m.value for m in at.markdown if "ai-phase" in m.value)
            self.assertEqual(f"Partner: {partner}" in top, expected_partner, (at.session_state.replay_cp, top))
            at.button(key="replay_next").click().run()

    def test_the_closing_card_leads_to_the_other_replay_or_home(self):
        try:
            from streamlit.testing.v1 import AppTest
        except ImportError:
            self.skipTest("Streamlit isn't installed")
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
        at.button(key="replay_quick").click().run()
        at.button(key="replay_reveal").click().run()
        at.button(key="reveal_open").click().run()
        at.button(key="reveal_nav_wrap").click().run()
        self.assertIn("Watch the Standard replay", at.button(key="wrap_another").label)
        at.button(key="wrap_another").click().run()
        self.assertFalse(at.exception, at.exception)
        self.assertEqual(at.session_state.replay_mode, "standard")
        self.assertEqual(at.session_state.replay_cp, "picks")  # starts from the top
        at.button(key="replay_reveal").click().run()
        at.button(key="reveal_open").click().run()
        at.button(key="reveal_nav_wrap").click().run()
        at.button(key="wrap_home").click().run()
        self.assertFalse(at.exception, at.exception)
        self.assertNotIn("replay_mode", at.session_state)

    def test_the_wording_no_longer_says_every_line_was_ai(self):
        source = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertNotIn("Every line below was written by the AI", source)
        self.assertIn("AI-written conversations", source)

if __name__ == "__main__":
    unittest.main()
