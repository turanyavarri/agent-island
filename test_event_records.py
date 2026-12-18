"""Every event the player is shown carries its own record (island.tag_event): an id, the round, the
hour, the room and who could hear it. Room history, "This hour here" and the Feed sort events by
those records, never by matching words, so identical lines in different rooms, hours or rounds are
never mixed up, and nothing the player missed is ever credited to them."""
import ast
import os
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("FAKE_AI", "1")

import island


def load(names, namespace):
    tree = ast.parse(Path(__file__).with_name("app.py").read_text(encoding="utf-8"))
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "app.py", "exec"), namespace)
    return namespace


class Session(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


def line(text, room, round_number, clock, scope="public", event_id=1):
    return ("line", text), {"id": event_id, "kind": "line", "round": round_number, "clock": clock,
                            "room": room, "scope": scope}


class HistoryByRecordTests(unittest.TestCase):
    def setup_feed(self, rows, shown=None, round_number=1):
        """rows: (feed entry, record or None). Builds the session the app's helpers read."""
        feed, meta = [], {}
        for entry, record in rows:
            if record is not None:
                meta[len(feed)] = record
            feed.append(entry)
        session = Session(feed=feed, feed_meta=meta, shown=len(feed) if shown is None else shown,
                          state={"round": round_number})
        ns = {"st": SimpleNamespace(session_state=session)}
        load({"seen_events", "in_room", "this_hour_here", "room_history_entries", "current_phase_start"}, ns)
        return ns

    def test_same_words_in_two_rooms_stay_in_their_own_rooms(self):
        a, ra = line("Selena: I agree.", "Beach", 1, 0, event_id=1)
        b, rb = line("Selena: I agree.", "Hammocks", 1, 2, scope="watched", event_id=2)
        ns = self.setup_feed([(("phase", "Island Time"), None), (a, ra), (b, rb)])
        self.assertEqual(ns["room_history_entries"]("Beach"), [((1, 0), "Selena: I agree.")])
        self.assertEqual(ns["room_history_entries"]("Hammocks"), [((1, 2), "Selena: I agree.")])

    def test_a_line_you_never_saw_is_never_credited_to_you(self):
        # Selena said it at the Beach where you heard it, and later at the Hammocks where you weren't:
        # only the first ever reached your feed, so only the Beach has it.
        a, ra = line("Selena: I agree.", "Beach", 1, 0)
        ns = self.setup_feed([(("phase", "Island Time"), None), (a, ra)])
        self.assertEqual(ns["room_history_entries"]("Hammocks"), [])
        self.assertEqual(len(ns["room_history_entries"]("Beach")), 1)

    def test_same_words_in_two_rounds_keep_their_own_round_and_hour(self):
        a, ra = line("Abel: Trust me.", "Beach", 1, 1, event_id=1)
        b, rb = line("Abel: Trust me.", "Beach", 2, 3, event_id=2)
        ns = self.setup_feed([(a, ra), (("phase", "Island Time"), None), (b, rb)], round_number=2)
        self.assertEqual([when for when, _ in ns["room_history_entries"]("Beach")], [(1, 1), (2, 3)])

    def test_not_yet_shown_lines_stay_out(self):
        a, ra = line("Abel: First.", "Beach", 1, 0, event_id=1)
        b, rb = line("Abel: Second.", "Beach", 1, 0, event_id=2)
        ns = self.setup_feed([(("phase", "Island Time"), None), (a, ra), (b, rb)], shown=2)
        self.assertEqual([t for _, t in ns["room_history_entries"]("Beach")], ["Abel: First."])
        self.assertEqual([t for _, t, _ in ns["this_hour_here"]("Beach")], ["Abel: First."])

    def test_this_hour_here_is_this_room_and_this_hour_only(self):
        rows = [(("phase", "Island Time"), None),
                line("Abel: Noon, Beach.", "Beach", 1, 0, event_id=1),
                (("line", "Island Time: 1 pm"), {"id": 2, "kind": "clock", "round": 1, "clock": 1, "room": None}),
                line("Dylan: One, Hammocks.", "Hammocks", 1, 1, event_id=3),
                (("line", "Island: Zayn walks from the Beach to the Hot Tub."),
                 {"id": 4, "kind": "notice", "round": 1, "clock": 1, "room": "Hot Tub", "origin": "Beach"}),
                line("Abel: One, Beach.", "Beach", 1, 1, event_id=5),
                (("line", "Caesar: Last call, islanders!"), {"id": 6, "kind": "announce", "round": 1, "clock": 1, "room": None})]
        ns = self.setup_feed(rows)
        self.assertEqual([t for _, t, _ in ns["this_hour_here"]("Beach")],
                         ["Island Time: 1 pm", "Island: Zayn walks from the Beach to the Hot Tub.",
                          "Abel: One, Beach.", "Caesar: Last call, islanders!"])
        self.assertEqual([t for _, t, _ in ns["this_hour_here"]("Hammocks")],
                         ["Island Time: 1 pm", "Dylan: One, Hammocks.", "Caesar: Last call, islanders!"])


class EngineRecordTests(unittest.TestCase):
    def test_tag_event_describes_the_event_just_added(self):
        state = {"events": ["Abel: Hi."], "round": 2, "clock": 3}
        row = island.tag_event(state, "line", room="Beach", scope="public", speaker="Charmer")
        self.assertEqual((row["at"], row["kind"], row["round"], row["clock"], row["room"]), (0, "line", 2, 3, "Beach"))
        state["events"].append("Island Time: 4 pm")
        second = island.tag_event(state, "clock")
        self.assertEqual(second["id"], row["id"] + 1)
        self.assertIsNone(island.tag_event({"events": []}, "line"))  # nothing to describe


class PlayedGameRecordTests(unittest.TestCase):
    """A whole simulated Quick game through the app: every record is filed once, in order, with the
    round, hour and room the game logged, and only for lines the player could hear."""

    def test_records_in_a_played_game(self):
        try:
            from streamlit.testing.v1 import AppTest
        except ImportError:
            self.skipTest("Streamlit isn't installed")
        import agents  # the app names the player in the shared cast: put it back afterwards
        saved = dict(agents.SHOW_NAMES), dict(agents.PRONOUNS)

        def restore():
            agents.SHOW_NAMES.clear(); agents.SHOW_NAMES.update(saved[0])
            agents.PRONOUNS.clear(); agents.PRONOUNS.update(saved[1])
        self.addCleanup(restore)
        import ui_test_steps
        at = AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=30).run()
        ui_test_steps.start_from_welcome(at, "quick")
        snapshots = []
        for step in range(900):
            state = at.session_state["state"]
            if state["phase"] not in ("name", "opening", "intro", "pairing", "partner_chat", "island_hour", "talk") \
                    and state.get("round", 1) >= 1 and any(m.get("kind") == "clock" for m in (at.session_state["feed_meta"] or {}).values()):
                break
            if step % 25 == 0:
                at.run()  # an extra rerun must never file a record twice
                snapshots.append(dict(at.session_state["feed_meta"]))
            card = next((b for b in at.button if b.key == "phase_card_continue"), None)
            if card:
                card.click().run(); continue
            nb = next((b for b in at.button if b.key == "feed_next"), None)
            if nb:
                nb.click().run(); continue
            kind = state["waiting_for"]
            if kind == "name":
                at.text_input[0].set_value("Bella"); at.text_input[1].set_value("I once won a pie-eating contest.")
                for r in at.radio[:4]:
                    r.set_value(r.options[0])
                next(b for b in at.button if b.label == "Join the island").click().run()
            elif kind == "intro":
                at.text_area[0].set_value("Hello."); next(b for b in at.button if b.label == "Answer Caesar").click().run()
            elif kind == "partner_wish":
                at.button(key="wish_" + [p for p in state["players"] if p != "You"][0]).click().run()
                next(b for b in at.button if b.label == "Send wish to Caesar ▸").click().run()
            elif kind in ("partner_line", "island_line"):
                at.text_area[0].set_value("Who do you trust?"); next(b for b in at.button if b.label == "Send").click().run()
            elif kind == "island_answer":
                at.button(key="answer_yes").click().run()
            elif kind == "island_action":
                bs = list(at.button)
                talk = next((b for b in bs if (b.key or "").startswith("talk_")), None)
                (talk or next(b for b in bs if b.key == "act_stay")).click().run()
            else:
                break
        meta = at.session_state["feed_meta"]
        feed = at.session_state["feed"]
        state = at.session_state["state"]
        self.assertTrue(meta)
        ids = [m["id"] for _, m in sorted(meta.items())]
        self.assertEqual(len(ids), len(set(ids)))  # each event filed exactly once
        self.assertEqual(ids, sorted(ids))  # and in the order it happened
        for snap in snapshots:  # later runs only add; nothing filed earlier moves or changes
            for index, record in snap.items():
                self.assertEqual(meta[index], record)
        names = at.session_state["services"]["names"]
        log = state.get("dialogue_log") or []
        for index, record in meta.items():
            self.assertEqual(feed[index][0], "line")
            if record["kind"] == "line" and record.get("scope") in ("public", "private"):
                self.assertIn("You", record["people"])  # a line you were part of
                speaker, _, words = feed[index][1].partition(": ")
                self.assertTrue(any(row.get("speaker") == record["speaker"] and row.get("text") == words
                                    and row.get("round") == record["round"] and row.get("clock") == record["clock"]
                                    and row.get("room") == record["room"] for row in log),
                                f"no logged line matches {feed[index][1]!r} {record}")
            if record["kind"] == "notice":
                notice = next(n for n in state["action_notices"]
                              if n["round"] == record["round"] and n["clock"] == record["clock"]
                              and n["room"] == record["room"] and n["kind"] == record["notice"])
                self.assertIsNotNone(notice)
            self.assertNotEqual(record.get("scope"), "watched")  # never on the jury in this game


if __name__ == "__main__":
    unittest.main()


class InterruptedDeliveryTests(unittest.TestCase):
    """Streamlit can stop a run at any session-state access. drain_engine_events reads everything it
    needs before it changes the feed, so a run stopped there and run again delivers each line once."""

    def test_a_rerun_stopping_delivery_never_duplicates_lines_or_loses_records(self):
        class Stop(Exception):
            pass

        class Interrupting(Session):
            stop_on = {"feed_meta"}

            def setdefault(self, key, default=None):
                if key in self.stop_on:
                    self.stop_on.discard(key)
                    raise Stop(key)  # the first time: as if Streamlit stopped this run right here
                return super().setdefault(key, default)

        session = Interrupting(feed=[], phase_at={}, last_call_headers=set(),
                               engine_delivery={"revision": 0, "done": True})
        ns = load({"drain_engine_events"}, {
            "st": SimpleNamespace(session_state=session), "record_moves": lambda state: None,
            "screen_extras": SimpleNamespace(last_call_now=lambda state: False)})
        state = {"step_revision": 1, "phase": "island_hour", "round": 1,
                 "events": ["Abel: Hello.", "Island: Dylan walks from the Beach to the Hot Tub."],
                 "event_meta": [{"at": 0, "id": 7, "kind": "line", "round": 1, "clock": 0, "room": "Beach"},
                                {"at": 1, "id": 8, "kind": "notice", "round": 1, "clock": 0, "room": "Hot Tub", "origin": "Beach"}]}
        with self.assertRaises(Stop):
            ns["drain_engine_events"](state)
        self.assertEqual(session["feed"], [])  # stopped before anything changed
        self.assertEqual(ns["drain_engine_events"](state), 2)  # the next run delivers it
        self.assertEqual(ns["drain_engine_events"](state), 0)  # ...once
        self.assertEqual([t for _, t in session["feed"]], state["events"])
        self.assertEqual({i: m["id"] for i, m in session["feed_meta"].items()}, {0: 7, 1: 8})


class FeedNavigationTests(unittest.TestCase):
    def ns(self, feed, meta=None, state=None):
        import html
        session = Session(feed=feed, feed_meta=meta or {}, shown=len(feed), state=state or {"settings": {"beats": 4}})
        ns = {"st": SimpleNamespace(session_state=session), "esc": html.escape, "ROOM_ICON": {},
              "name_of": lambda p: p, "HUMAN_NAME": "You", "special_event_html": lambda t: None,
              "line_html": lambda line, note="": f"[{line}]{note}",
              "notebook_tags": lambda: {"Remember the pie contest?": "Bella's interview"},
              "human": SimpleNamespace(island_clock=lambda v: f"{12 + v['clock'] - (12 if v['clock'] else 0)}h")}
        return load({"feed_sections", "feed_hours", "feed_hour_label", "feed_convo_label", "feed_record_html",
                     "caesar_note", "seen_events"}, ns)

    def test_last_call_stays_inside_its_island_time(self):
        feed = [("phase", "ISLAND TIME · ROUND 1"), ("line", "Abel: Hi."), ("phase", "Last call"),
                ("line", "Caesar: Last call, islanders!"), ("phase", "NOTEBOOK")]
        ns = self.ns(feed)
        self.assertEqual([title for title, _ in ns["feed_sections"]()], ["Island Time · Round 1", "Notebook"])
        body = ns["feed_record_html"](ns["seen_events"](0)[:4])
        self.assertIn("Last call: the final hour of Island Time", body)  # an announcement, not a new part

    def test_no_made_up_noon(self):
        meta = {1: {"id": 1, "kind": "clock", "round": 1, "clock": 3}, 2: {"id": 2, "kind": "line", "round": 1, "clock": 3, "room": "Beach"}}
        ns = self.ns([("phase", "Last call"), ("line", "Island Time: 3 pm"), ("line", "Abel: Late.")], meta)
        self.assertEqual(ns["feed_hours"](ns["seen_events"](0)), [3])

    def test_caesars_notes_stay_in_the_feed(self):
        ns = self.ns([("line", "Caesar: Remember the pie contest?")],
                     state={"settings": {"beats": 4}, "island_citations": {"Caesar: The vote is close.": 1}})
        self.assertIn("From Caesar's notebook · Bella&#x27;s interview", ns["feed_record_html"](ns["seen_events"](0)))
        ns = self.ns([("line", "Caesar: The vote is close.")],
                     state={"settings": {"beats": 4}, "island_citations": {"The vote is close.": 1}})
        self.assertIn("From earlier on the island", ns["feed_record_html"](ns["seen_events"](0)))


class WhoIsTypingTests(unittest.TestCase):
    """The "…" bubble: in Island Time it's the island moving on (or the person speaking next in your
    own chat), never your partner from the morning's strategy chat."""

    def ns(self, phase, convos=()):
        partner_chat = {"people": ["You", "Strategist"]}
        session = Session(state={"convos": list(convos)})
        return load({"replying_now"}, {"st": SimpleNamespace(session_state=session), "HUMAN_NAME": "You",
                                       "island": island, "shown_phase": lambda: phase,
                                       "my_partner_chat": lambda: partner_chat})["replying_now"]

    def test_island_time_shows_the_island_not_your_partner(self):
        self.assertEqual(self.ns("island_hour")(), "Island")
        self.assertEqual(self.ns("last_call")(), "Island")

    def test_your_own_chat_shows_whoever_speaks_next(self):
        convo = {"people": ["Villain", "You"], "status": "active", "kind": "private",
                 "slots": ["Villain", "You", "Villain", "You"], "slot_index": 0}
        self.assertEqual(self.ns("island_hour", [convo])(), "Villain")

    def test_the_partner_chat_still_shows_your_partner(self):
        self.assertEqual(self.ns("partner_chat")(), "Strategist")
        self.assertIsNone(self.ns("vote")())


class FirePitCarriesOnTests(unittest.TestCase):
    def test_earlier_fire_pit_talk_you_heard_shows_across_rounds(self):
        import html
        feed = [("line", "Abel: Round one."), ("line", "Dylan: Private bit."), ("line", "Selena: Earlier today."),
                ("line", "Hailey: Right now.")]
        meta = {0: {"id": 1, "kind": "line", "scope": "public", "room": "Fire Pit", "round": 1, "clock": 2},
                1: {"id": 2, "kind": "line", "scope": "private", "room": "Beach", "round": 1, "clock": 2},
                2: {"id": 3, "kind": "line", "scope": "public", "room": "Fire Pit", "round": 2, "clock": 0},
                3: {"id": 4, "kind": "line", "scope": "public", "room": "Fire Pit", "round": 2, "clock": 1}}
        state = {"round": 2, "clock": 1, "settings": {"beats": 6}}
        session = Session(feed=feed, feed_meta=meta, shown=len(feed), state=state)
        ns = load({"earlier_fire_pit_html", "seen_events", "feed_hour_label"},
                  {"st": SimpleNamespace(session_state=session), "esc": html.escape,
                   "line_html": lambda t, **k: f"[{t}]",
                   "human": SimpleNamespace(island_clock=lambda v: f"h{v['clock']}")})
        out = ns["earlier_fire_pit_html"](state)
        self.assertIn("[Abel: Round one.]", out)  # last round's Fire Pit: still there
        self.assertIn("Round 1 · h2", out)
        self.assertIn("[Selena: Earlier today.]", out)
        self.assertNotIn("Private bit", out)  # never a private chat
        self.assertNotIn("Right now", out)  # this hour is the conversation itself
