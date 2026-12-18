"""Screen-level checks for features that once existed in helper code but had dropped off the screen:
THE ISLAND'S READ, Caesar's helping hand in Island Time, Room history, the talking line on the
map, and who you're talking to (pronouns, your partner) in a private chat. A helper passing its unit
tests doesn't prove the player can see it; these tests look at what the app actually draws."""
import html
import os
import re
import unittest
from pathlib import Path

os.environ.setdefault("FAKE_AI", "1")


def markdown(at):
    return "\n".join(m.value for m in at.markdown)


class RestoredFeaturesTests(unittest.TestCase):
    def setUp(self):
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
        self.at = AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=30).run()
        ui_test_steps.start_from_welcome(self.at, "quick")

    def play_until(self, wanted, steps=900):
        """Click through a Quick game as a player would until wanted(at, state) is true."""
        at = self.at
        for _ in range(steps):
            state = at.session_state["state"]
            if wanted(at, state):
                return state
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
                at.text_area[0].set_value("I love a bonfire."); next(b for b in at.button if b.label == "Answer Caesar").click().run()
            elif kind == "partner_wish":
                at.button(key="wish_" + [p for p in state["players"] if p != "You"][0]).click().run()
                next(b for b in at.button if b.label == "Send wish to Caesar ▸").click().run()
            elif kind in ("partner_line", "island_line"):
                at.text_area[0].set_value("Who do you trust?"); next(b for b in at.button if b.label == "Send").click().run()
            elif kind == "island_answer":
                at.button(key="answer_yes").click().run()
            elif kind == "island_action":  # look for company: chat if someone's here, else walk to the busiest room
                bs = list(at.button)
                talk = next((b for b in bs if (b.key or "").startswith("talk_")), None)
                stay = next(b for b in bs if b.key == "act_stay")
                walks = {b.key: b for b in bs if (b.key or "").startswith("walk_")}
                busiest = sorted(((len(p), r) for r, p in state["rooms"].items() if "You" not in p), reverse=True)
                walk = next((walks[k] for _, r in busiest for k in walks
                             if k == "walk_" + r.lower().replace(" ", "")), None)
                (talk or walk or stay).click().run()
            else:
                self.fail("the game left Island Time before the check: " + str(kind))
        self.fail("never reached the state to check")

    def test_meet_the_next_contestant_only_after_the_whole_interview(self):
        """The Next button said "Meet Dylan" while Zayn had only introduced himself and heard Caesar's
        question: his answer and Caesar's reaction were still to come."""
        at = self.at
        labels = 0
        for _ in range(400):
            state = at.session_state["state"]
            if state["phase"] not in ("name", "opening", "intro"):
                break
            nb = next((b for b in at.button if b.key == "feed_next"), None)
            if nb is not None and nb.label.startswith("Meet "):
                labels += 1
                order, logs = state["interview_order"], state["interview_log"]
                shown = [t for k, t in at.session_state["feed"][:at.session_state["shown"]] if k == "line"]
                nxt = next(p for p in order if at.session_state["services"]["names"].get(p) == nb.label[5:].rstrip(" ▸"))
                before = order[order.index(nxt) - 1]
                self.assertEqual(len(logs[before]), 4, logs[before])  # intro, question, answer, reaction
                self.assertTrue(all(line in shown for line in logs[before]))
            card = next((b for b in at.button if b.key == "phase_card_continue"), None)
            if card:
                card.click().run(); continue
            if nb is not None:
                nb.click().run(); continue
            kind = state["waiting_for"]
            if kind == "name":
                at.text_input[0].set_value("Bella"); at.text_input[1].set_value("I once won a pie-eating contest.")
                for r in at.radio[:4]:
                    r.set_value(r.options[0])
                next(b for b in at.button if b.label == "Join the island").click().run()
            elif kind == "intro":
                at.text_area[0].set_value("I love a bonfire."); next(b for b in at.button if b.label == "Answer Caesar").click().run()
            else:
                break
        self.assertGreater(labels, 0)

    def test_the_cast_list_includes_you_and_points_to_the_casting_board(self):
        at = self.at
        for _ in range(200):
            state = at.session_state["state"]
            shown = markdown(at)
            if "class='ai-met-list'" in shown and "<b>You</b>" in shown.split("class='ai-met-list'", 1)[1]:
                break
            card = next((b for b in at.button if b.key == "phase_card_continue"), None)
            nb = next((b for b in at.button if b.key == "feed_next"), None)
            if card:
                card.click().run()
            elif nb:
                nb.click().run()
            elif state["waiting_for"] == "name":
                at.text_input[0].set_value("Bella"); at.text_input[1].set_value("I once won a pie-eating contest.")
                for r in at.radio[:4]:
                    r.set_value(r.options[0])
                next(b for b in at.button if b.label == "Join the island").click().run()
            elif state["waiting_for"] == "intro":
                at.text_area[0].set_value("I love a bonfire."); next(b for b in at.button if b.label == "Answer Caesar").click().run()
            else:
                break
        listing = re.search(r"ai-met-list'>.*", shown, re.S).group(0)
        self.assertIn("<b>You</b>", listing)  # the player is part of the cast
        # once you've been interviewed, your row has Caesar's impression of you, as the casting board does
        import casting_board
        for _ in range(60):
            mine = re.search(r"<b>You</b>.*?ai-met-line'>(.*?)</div>", markdown(at), re.S)
            if mine and "coming up" not in mine.group(1) and "On stage" not in mine.group(1):
                break
            nb = next((b for b in at.button if b.key in ("feed_next", "phase_card_continue")), None)
            if nb:
                nb.click().run()
            elif at.session_state["state"]["waiting_for"] == "intro":  # your own interview, if it's last
                at.text_area[0].set_value("I love a bonfire."); next(b for b in at.button if b.label == "Answer Caesar").click().run()
            else:
                break
        state, names = at.session_state["state"], at.session_state["services"]["names"]
        me = next(c for c in casting_board.casting_board(state, names, casting_board.EVERYTHING)
                  if c.get("name") == names.get("You", "You"))
        self.assertTrue(me.get("read"))  # the fake game gives everyone a read, you included
        # (the fake game gives everyone the same read, which the list leaves out once two people have
        # it: it says nothing. The test above, with a read each, checks yours is shown.)
        self.assertIn(mine.group(1), (me["read"].replace("'", "&#x27;"), "You&#x27;ve been interviewed"))
        self.assertIn("casting board", listing)
        self.assertNotIn("…", listing)  # a few words, never a cut-off sentence

    def test_after_a_chat_with_you_their_read_shows_and_moves_how_they_feel(self):
        """Julia: "after every conversation with someone I want to get their read on me"."""
        import random, llm  # a fixed game: by chance, a game can pass without a chat that includes you
        random.seed(11)
        llm._fake_rng.seed(11)
        at = self.at

        def read_in_view(at, state):
            if not state.get("island_reads") or state["waiting_for"] == "island_action":
                return False
            row = state["island_reads"][-1]
            room = next((r for r, people in (state.get("rooms") or {}).items() if "You" in people), None)
            return (row["round"] == state["round"] and room and row["observer"] in state["rooms"][room]
                    and "YOU ARE HERE" in markdown(at))

        state = self.play_until(read_in_view)
        row = state["island_reads"][-1]
        names = at.session_state["services"]["names"]
        shown = markdown(at)
        self.assertIn(html.escape(f"{names[row['observer']]}: \u201c{row['text']}\u201d", quote=True), shown)
        nudges = [e for e in state["_island"]["opinion_events"]
                  if e["reason"] == "chat_read" and e["observer"] == row["observer"] and e["target"] == "You"]
        self.assertTrue(nudges)  # the read's change is real (a 0 is logged too, as no change)
        chat = next(c for c in state["private_log"] + [] if c["id"] == row["convo_id"]) \
            if any(c["id"] == row["convo_id"] for c in state["private_log"]) else None
        if chat:
            self.assertIn("You", chat["people"])  # only chats you were in

    def test_first_impressions_show_yours_and_the_last_ones_before_moving_on(self):
        import host, casting_board, ui_test_steps
        from streamlit.testing.v1 import AppTest
        original = host.host_interview_close

        def close(name, lines, answers, earlier=None):  # a different read for each, like a live game
            result = original(name, lines, answers, earlier)
            if result.get("entry"):
                result["entry"]["observation"] = f"A read on {name}."
            return result
        host.host_interview_close = close
        self.addCleanup(setattr, host, "host_interview_close", original)
        at = AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=30).run()
        ui_test_steps.start_from_welcome(at, "quick")
        self.at = at

        def last_one_done(at, state):
            order, logs = state.get("interview_order") or [], state.get("interview_log") or {}
            if not order or len(logs.get(order[-1]) or []) < 4 or "class='ai-met-list'" not in markdown(at):
                return False
            seen = [t for k, t in at.session_state["feed"][:at.session_state["shown"]] if k == "line"]
            return logs[order[-1]][-1] in seen

        state = self.play_until(last_one_done)
        self.assertTrue(last_one_done(self.at, state), "never saw the last interview finish")
        listing = re.search(r"ai-met-list'>.*", markdown(self.at), re.S).group(0)
        self.assertNotIn("On stage now", listing)
        for person in state["interview_order"]:
            self.assertIn(f"A read on {person}.", listing)  # everyone's, yours ("You") and the last one's too

    def test_your_turn_shows_the_islands_read_on_you_and_caesars_help(self):
        import screen_extras, casting_board, show_words
        at = self.at

        def my_turn_with_company(at, state):
            if state["waiting_for"] != "island_action":
                return False
            room = next(r for r, people in state["rooms"].items() if "You" in people)
            return len(state["rooms"][room]) > 1

        state = self.play_until(my_turn_with_company)
        names = at.session_state["services"]["names"]
        hints = screen_extras.relationship_hints(state, names)
        self.assertTrue(hints)  # someone is here with you, so there's a read
        shown = markdown(at)
        self.assertIn("The Island's Read", shown)
        read = re.search(r"<div class='ai-read'>.*?</div>", shown, re.S).group(0)
        for hint in hints[:2]:
            self.assertIn(hint.replace("'", "&#x27;"), read)
        self.assertLessEqual(read.count("ai-read-hint'"), 2)
        self.assertNotRegex(html.unescape(re.sub(r"<[^>]+>", "", read)), r"\d")  # words only, never a score
        tip = casting_board.helping_hand(state, names)
        self.assertIn(show_words.HELPING_HAND, shown)
        self.assertIn(tip.replace("'", "&#x27;"), shown)
        self.assertNotIn("nobody's said anything yet", shown)  # the old pre-turns wording is gone

    def test_the_read_stays_up_all_island_time_but_caesars_help_is_for_your_turn(self):
        import screen_extras, show_words
        at = self.at

        def waiting_with_company(at, state):
            if state["waiting_for"] == "island_action" or state.get("graduated") or "You" not in state.get("players", []):
                return False
            drawn = markdown(at)
            if not any(m in drawn for m in ("YOU ARE HERE", "Only you and", "Everyone sitting at the Fire Pit hears this")):
                return False  # not in Island Time
            room = next((r for r, people in (state.get("rooms") or {}).items() if "You" in people), None)
            if not room or len(state["rooms"][room]) < 2:
                return False
            return bool(screen_extras.relationship_hints(state, at.session_state["services"]["names"]))

        state = self.play_until(waiting_with_company)
        shown = markdown(at)
        if not waiting_with_company(at, state):
            self.skipTest("no moment off-turn with company in this seed")
        self.assertTrue("The Island's Read" in shown, "no read off-turn")
        read = re.search(r"<div class='ai-read'>.*?</div>", shown, re.S).group(0)
        self.assertLessEqual(read.count("ai-read-hint'"), 2)
        self.assertNotRegex(html.unescape(re.sub(r"<[^>]+>", "", read)), r"\d")
        self.assertNotIn(f"{show_words.HELPING_HAND}</span>", shown)  # not your turn: no action advice

    def test_room_history_is_free_and_only_holds_what_you_saw_there(self):
        at = self.at
        state = self.play_until(lambda at, s: s["waiting_for"] == "island_action" and s["clock"] >= 1)
        before = (state["waiting_for"], dict(state["moves_left"]), dict(state["convos_left"]),
                  len(at.session_state["feed"]), at.session_state["shown"])
        at.button(key="here_history").click().run()
        state = at.session_state["state"]
        self.assertEqual((state["waiting_for"], dict(state["moves_left"]), dict(state["convos_left"]),
                          len(at.session_state["feed"]), at.session_state["shown"]), before)
        room = next(r for r, people in state["rooms"].items() if "You" in people)
        drawn = markdown(at)
        self.assertIn(f"seen and heard at the {room}", " ".join(c.value for c in at.caption) + drawn)
        history = re.search(r"ai-room-history'.*", drawn, re.S)
        text = html.unescape(re.sub(r"<[^>]+>", " ", history.group(0))) if history else ""
        here = {row.get("text") for row in state.get("dialogue_log") or [] if row.get("room") == room}
        for row in state.get("dialogue_log") or []:  # nothing said in another room (simulated lines repeat: skip those)
            if row.get("room") != room and len(row.get("text", "")) > 12 and row["text"] not in here:
                self.assertNotIn(row["text"], text)
        for kind, line in at.session_state["feed"][at.session_state["shown"]:]:
            if kind == "line" and len(line) > 20:
                self.assertNotIn(line.partition(": ")[2], text)

    def test_the_feed_is_a_free_structured_record_of_only_what_you_saw(self):
        at = self.at
        state = self.play_until(lambda at, s: s["waiting_for"] == "island_action" and s["clock"] >= 2)
        before = (state["waiting_for"], dict(state["moves_left"]), dict(state["convos_left"]),
                  len(at.session_state["feed"]), at.session_state["shown"])
        at.button(key="top_feed").click().run()
        state = at.session_state["state"]
        self.assertEqual((state["waiting_for"], dict(state["moves_left"]), dict(state["convos_left"]),
                          len(at.session_state["feed"]), at.session_state["shown"]), before)
        drawn = markdown(at)
        record = re.search(r"ai-feed-record'.*", drawn, re.S)
        self.assertIsNotNone(record)
        text = html.unescape(re.sub(r"<[^>]+>", " ", record.group(0)))
        self.assertIn("🕐", text)  # Island Time is split into its hours
        for kind, line in at.session_state["feed"][at.session_state["shown"]:]:  # nothing you haven't been shown
            if kind == "line" and len(line) > 20:
                self.assertNotIn(line.partition(": ")[2], text)
        hidden = [row for row in state.get("dialogue_log") or [] if "You" not in (row.get("listeners") or [])
                  and row.get("scope") != "public"]
        here = {row.get("text") for row in state.get("dialogue_log") or [] if "You" in (row.get("listeners") or [])}
        for row in hidden:  # nobody else's private words (simulated lines repeat: skip those you also heard)
            if len(row.get("text", "")) > 12 and row["text"] not in here:
                self.assertNotIn(row["text"], text)

    def test_the_map_says_who_is_talking_and_the_chat_header_says_who_you_are_with(self):
        import random, llm  # a fixed game: by chance, a game can pass without a single chat that includes you
        random.seed(11)
        llm._fake_rng.seed(11)
        at = self.at

        def in_a_private_chat(at, state):
            return any(c.get("status") == "active" and c["kind"] == "private" and "You" in c["people"]
                       for c in state.get("convos") or [])

        state = self.play_until(in_a_private_chat)
        convo = next(c for c in state["convos"] if c.get("status") == "active" and "You" in c["people"])
        other = next(p for p in convo["people"] if p != "You")
        names = at.session_state["services"]["names"]
        import agents
        shown = markdown(at)
        here = [c for c in state["convos"] if c.get("status") == "active" and c["room"] == convo["room"]]
        expected = f"You &amp; {names[other]} talking" if len(here) == 1 else f"{len(here)} conversations"
        self.assertIn(expected, shown)  # the map's one line about it
        pron = agents.pronoun_label(agents.NAME_PRONOUNS.get(names[other]))
        self.assertIn(f"Private chat with {names[other]} <span class='ai-pron'>({pron})</span>", shown)
        partner = next(b if a == "You" else a for a, b in state["pairs"] if "You" in (a, b))
        self.assertEqual("Your partner</span>" in shown.split("Private chat with", 1)[1].split("</div>", 1)[0],
                         other == partner)
        self.assertNotIn("🔒 Everyone sitting", shown)  # the lock is for private chats only


if __name__ == "__main__":
    unittest.main()
