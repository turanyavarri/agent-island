"""Jury notices follow their original round; the map reveals activity, not words."""
import ast
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import casting_board
import island
import island_engine
import test_island


class JuryVisibilityTests(unittest.TestCase):
    def state(self):
        state = test_island.fixture()
        state["players"].remove("You")
        for people in state["rooms"].values():
            if "You" in people:
                people.remove("You")
        state["eliminated"] = ["You"]
        state["round_history"] = [{"round": 1, "eliminated": ["You", "Charmer"]}]
        state["round"] = 2
        state["events"] = []
        state["_heard"]["You"] = []
        state["_notice_cursor"] = 0
        return state

    def notice(self, round_, visible=None):
        return {"round": round_, "clock": 1, "kind": "start", "people": ["Villain", "Loyalist"],
                "room": "Beach", "visible_to": visible or ["Villain", "Loyalist"]}

    def test_backlogged_hidden_notices_do_not_unlock_after_elimination(self):
        state = self.state()
        state["action_notices"] = [self.notice(1)]
        island_engine.flush_notices(state, test_island.NAMES)
        self.assertEqual(state["events"], [])
        self.assertFalse(state.get("event_meta"))  # becoming a juror unlocks no record of what you missed
        self.assertEqual(state["_heard"]["You"], [])
        self.assertFalse(casting_board.human_can_see(state, state["action_notices"][0]))

    def test_next_round_notices_are_delivered_once_without_private_words(self):
        state = self.state()
        state["action_notices"] = [self.notice(2)]
        island_engine.flush_notices(state, test_island.NAMES)
        self.assertEqual(len(state["events"]), 1)
        self.assertIn("Selena", state["events"][0])
        self.assertEqual(state["_heard"]["You"], state["events"])
        island_engine.flush_notices(state, test_island.NAMES)
        self.assertEqual(len(state["events"]), 1)
        self.assertEqual(island_engine.watched_room(state), "Fire Pit")  # until the juror picks a room
        self.assertFalse(any("WORDS" in e for e in state["events"]))

    def test_previously_observed_notice_remains_authorized(self):
        state = self.state()
        state["action_notices"] = [self.notice(1, ["You", "Villain", "Loyalist"])]
        island_engine.flush_notices(state, test_island.NAMES)
        self.assertEqual(len(state["events"]), 1)
        self.assertEqual(len(state["_heard"]["You"]), 1)

    def test_jury_map_keeps_all_rooms_without_allowing_actions(self):
        state = self.state()
        state["waiting_for"] = "jury_watch"
        tree = ast.parse(Path(__file__).with_name("app.py").read_text(encoding="utf-8"))
        wanted = {"show_island", "island_moment", "map_rooms", "ROOM_SLOT"}
        nodes = [n for n in tree.body if (isinstance(n, ast.FunctionDef) and n.name in wanted) or
                 (isinstance(n, ast.Assign) and any(getattr(t, "id", None) in wanted for t in n.targets))]
        rendered = []
        st = SimpleNamespace(session_state=SimpleNamespace(state=state),
                             container=lambda **kw: nullcontext(), markdown=lambda *a, **kw: None,
                             columns=lambda n: [nullcontext() for _ in range(n)])
        namespace = {"st": st, "island": island, "island_engine": island_engine, "HUMAN_NAME": "You",
                     "room_card": lambda state, room, mine, moment, talking: rendered.append((room, mine, moment["actions"])),
                     "players_turn": lambda: False}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "app.py", "exec"), namespace)
        with patch.object(island, "agent_view", side_effect=AssertionError("Jurors cannot act.")):
            namespace["show_island"]()
        self.assertEqual([r[0] for r in rendered], list(island.ROOMS))
        self.assertTrue(all(actions == [] for _, _, actions in rendered))  # a juror can't act
        self.assertEqual([room for room, mine, _ in rendered if mine], ["Fire Pit"])  # the room they watch



class JurorWatchesARoomTests(unittest.TestCase):
    """A juror picks a room each hour and hears everything said there, invisibly."""

    def watch_island_time(self, room):
        """A juror watches one room through a whole Island Time in which Selena pulls Dylan aside
        at the Beach (a hidden chat). Returns the state and what the juror was asked."""
        import test_engine
        state = JuryVisibilityTests().state()
        state["features"] = {"detection": True}
        state.update(phase="island_hour", dialogue_log=[], private_log=[])
        adapters = test_engine.full_island_services(hidden=True)
        adapters["names"] = dict(test_island.NAMES)
        adapters["island_offscreen"] = lambda convo, shared: [  # the engine's speaking order
            {"speaker": who, "text": (f"HIDDEN-{i}" if convo["kind"] == "private" else f"FIRE-{i}")}
            for i, who in enumerate(convo["slots"][convo["slot_index"]:])]
        adapters["decode_island_offscreen"] = lambda value: value
        answer, provided, asked = None, False, 0
        for _ in range(300):
            island_engine.advance(state, adapters, answer, provided)
            self.assertFalse(state.get("blocked_reason"))
            if state["phase"] != "island_hour":
                return state, asked
            watching = state.get("waiting_for") == "jury_watch"
            asked += watching
            answer, provided = (room, True) if watching else (None, False)
        raise AssertionError("Island Time never ended.")

    def test_the_juror_hears_everything_in_the_room_they_watch(self):
        state, asked = self.watch_island_time("Beach")
        self.assertGreater(asked, 1)  # asked every hour
        hidden = [r for r in state["dialogue_log"] if r["text"].startswith("HIDDEN-")]
        self.assertEqual(len(hidden), 4)
        self.assertTrue(all(r.get("watched") for r in hidden))
        self.assertEqual([e for e in state["events"] if "HIDDEN-" in e],
                         ["Selena: HIDDEN-0", "Dylan: HIDDEN-1", "Selena: HIDDEN-2", "Dylan: HIDDEN-3"])
        self.assertTrue(all(c.get("visible_to_player") for c in state["private_log"]))  # not "missed" in the reveal
        # each watched line is filed as watched, in the room the juror watched, at its own hour
        records = {state["events"][r["at"]]: r for r in state["event_meta"] if r["at"] < len(state["events"])}
        for event in (e for e in state["events"] if "HIDDEN-" in e):
            self.assertEqual((records[event]["scope"], records[event]["room"]), ("watched", "Beach"))
        # Invisible: nobody on the island gains a listener, a memory or a hint that someone watched
        self.assertTrue(all(r["listeners"] == ["Villain", "Loyalist"] for r in hidden))
        for name, memory in state["_heard"].items():
            if name not in ("You", "Villain", "Loyalist"):
                self.assertFalse(any("HIDDEN-" in line for line in memory), name)

    def test_the_juror_hears_nothing_from_rooms_they_are_not_watching(self):
        state, _ = self.watch_island_time("Hot Tub")
        self.assertFalse(any("HIDDEN-" in e for e in state["events"]))
        self.assertFalse(any(r.get("watched") for r in state["dialogue_log"]))
        self.assertFalse(any("HIDDEN-" in line for line in state["_heard"]["You"]))

    def test_a_juror_can_only_pick_a_real_room(self):
        state = test_island.fixture()
        state["players"].remove("You")
        for people in state["rooms"].values():
            if "You" in people:
                people.remove("You")
        state.setdefault("features", {})["detection"] = True
        state["waiting_for"] = "jury_watch"
        with self.assertRaises(ValueError):
            island_engine._advance(state, {"names": test_island.NAMES}, "The Moon", True)

    def test_the_replay_counts_a_watched_line_as_heard(self):
        import replay
        row = {"round": 2, "clock": 1, "speaker": "Villain", "text": "Psst.", "scope": "private",
               "listeners": ["Villain", "Loyalist"], "room": "Hot Tub", "convo_id": 3,
               "participants": ["Villain", "Loyalist"]}
        heard = replay.build_scenes({"dialogue_log": [dict(row, watched=True)], "show_names": test_island.NAMES})
        unheard = replay.build_scenes({"dialogue_log": [row], "show_names": test_island.NAMES})
        self.assertTrue(any(item.get("text") == "Psst." for scene in heard for item in scene["items"]))
        self.assertFalse(any(item.get("text") == "Psst." for scene in unheard for item in scene["items"]))


class JurorListensInTests(unittest.TestCase):
    """A juror may listen in on one pair's strategy chat and one pair's check-in each round, invisibly."""

    def test_the_juror_hears_one_pairs_check_in_and_nobody_knows(self):
        from test_final_stretch import drive
        state, waits = drive("standard", force_eliminate_human=True, listen=0)
        self.assertIn("jury_listen", waits)
        self.assertEqual(waits.count("jury_listen"), 2)  # the round's strategy chats, then its check-ins
        for kind in ("partner", "vote_huddle"):
            later = [c for c in state["pair_chats"] if c["kind"] == kind and "You" not in c["people"]
                     and c["round"] > 1]
            heard = [c for c in later if c.get("visible_to_player")]
            self.assertEqual(len(heard), 1, kind)  # exactly the pair they chose
            rows = [r for r in state["dialogue_log"] if r.get("watched") and r.get("room") == kind]
            self.assertEqual(len(rows), len(heard[0]["lines"]))
            self.assertTrue(all("You" not in r["listeners"] for r in rows))  # invisible
            self.assertTrue(all(line in state["_heard"]["You"] for line in heard[0]["lines"]))
            for chat in later:
                if chat is not heard[0]:
                    self.assertFalse(any(line in state["_heard"]["You"] for line in chat["lines"]))

    def test_skipping_hears_nothing_and_only_real_pairs_can_be_picked(self):
        from test_final_stretch import drive
        state, waits = drive("standard", force_eliminate_human=True, listen=None)
        self.assertIn("jury_listen", waits)
        self.assertFalse(any(r.get("watched") and r.get("room") in ("partner", "vote_huddle") for r in state["dialogue_log"]))
        with self.assertRaises(Exception):
            drive("standard", force_eliminate_human=True, listen=99)

if __name__ == "__main__":
    unittest.main()
