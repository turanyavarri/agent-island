"""Click Next pacing: the engine moves one line at a time, never more.

Checks the Screen Plan's most important screen change:
- after Join the island the stage already shows a line (the start isn't empty),
  but the engine hasn't raced ahead to the player's interview;
- every Next shows exactly one more line, and only runs the engine when no
  written line is waiting (it never advances twice or rewrites a line);
- the answer box only appears when it's really the player's turn;
- a phase with a card (the interviews) opens with Caesar's card and a Continue button.
"""

import importlib.util
import unittest

import test_team_adapters as contract_tests


@unittest.skipUnless(importlib.util.find_spec("streamlit") and importlib.util.find_spec("pandas"),
                     "Install requirements.txt to run the Streamlit check.")
class ClickNextTests(unittest.TestCase):
    def test_each_next_shows_exactly_one_new_line(self):
        contract_tests.TeamAdapterTests.run_contract(self, '''
        from pathlib import Path
        from streamlit.testing.v1 import AppTest
        import ui_test_steps
        steps = []
        real_step = game.step
        def counted(state, services, answer=game.NO_INPUT):
            steps.append(state["phase"])
            return real_step(state, services, answer)
        game.step = counted

        def lines_shown(at):
            feed = at.session_state["feed"]
            return sum(1 for kind, _ in feed[:at.session_state["shown"]] if kind == "line")

        at = AppTest.from_file(str(Path(game.__file__).with_name("app.py")), default_timeout=20).run()
        assert not at.exception, str(at.exception)
        ui_test_steps.start_from_welcome(at)
        assert at.session_state["pace"] == "Click Next"  # the default
        at.text_input[0].set_value("Bella")
        at.text_input[1].set_value("I once won a pie-eating contest.")
        for radio in at.radio[:4]:  # pronouns, then the three casting picks
            radio.set_value(radio.options[0])
        next(b for b in at.button if b.label == "Join the island").click().run()
        assert not at.exception, str(at.exception)

        state = at.session_state["state"]
        assert lines_shown(at) == 1, lines_shown(at)  # the opening is visible without racing to the interview
        assert state["waiting_for"] is None                    # ...and the engine didn't run ahead
        assert "feed_next" in {b.key for b in at.button}

        seen_turn = seen_card = False
        for _ in range(60):
            assert not at.exception, str(at.exception)
            buttons = {b.key: b for b in at.button}
            if "phase_card_continue" in buttons:
                assert "feed_next" not in buttons  # Caesar's card first, then the lines
                seen_card = True
                buttons["phase_card_continue"].click().run()
                continue
            state = at.session_state["state"]
            if state["waiting_for"] == "intro" and "feed_next" not in buttons:
                seen_turn = True
                break
            # the answer box is hidden until it's the player's turn
            assert not any(b.label == "Answer Caesar" for b in at.button)
            before_lines, before_steps = lines_shown(at), len(steps)
            waiting_line = at.session_state["shown"] < len(at.session_state["feed"])
            buttons["feed_next"].click().run()
            after = lines_shown(at)
            assert after <= before_lines + 1, (before_lines, after)  # never two lines at once
            if waiting_line:
                assert len(steps) == before_steps  # a written line was waiting: no engine call
        assert seen_turn, "never reached the player's interview"
        assert seen_card, "the interviews never opened with Caesar's card"
        assert any(b.label == "Answer Caesar" for b in at.button)
        ''')

    def test_interview_and_pair_screens(self):
        contract_tests.TeamAdapterTests.run_contract(self, '''
        from pathlib import Path
        from streamlit.testing.v1 import AppTest
        import ui_test_steps
        at = AppTest.from_file(str(Path(game.__file__).with_name("app.py")), default_timeout=20).run()
        ui_test_steps.start_from_welcome(at)
        at.text_input[0].set_value("Bella")
        at.text_input[1].set_value("I once won a pie-eating contest.")
        for radio in at.radio[:4]:  # pronouns, then the three casting picks
            radio.set_value(radio.options[0])
        next(b for b in at.button if b.label == "Join the island").click().run()
        html = lambda: " ".join(m.value for m in at.markdown)
        saw_interview = saw_saved = False
        for _ in range(150):
            assert not at.exception, str(at.exception)
            state = at.session_state["state"]
            buttons = {b.key: b for b in at.button}
            if "interview 1 of" in html().lower():
                saw_interview = True
                assert "ai-iv-door" in html()
            if "Saved to Caesar's casting board" in html():
                saw_saved = True
            if "Here are your pairs" in html():
                break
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
        assert saw_interview and saw_saved
        assert "Pair 1" in html() and "YOUR PAIR" in html()
        # Caesar's line for each pair goes on its card (fake mode pairs at random, so add some)
        state = at.session_state["state"]
        state["pairing_lines"] = [f"Line for pair {i + 1}." for i in range(len(state["pairs"]))]
        state["pairing_send_off"] = "Off you go, darlings."
        at.run()
        assert "Line for pair 1." in html() and "Off you go, darlings." in html()
        ''')

    def test_partner_chat_on_stage_with_coaching_and_result_cards(self):
        contract_tests.TeamAdapterTests.run_contract(self, '''
        from pathlib import Path
        from streamlit.testing.v1 import AppTest
        import ui_test_steps
        at = AppTest.from_file(str(Path(game.__file__).with_name("app.py")), default_timeout=20).run()
        ui_test_steps.start_from_welcome(at)
        at.text_input[0].set_value("Bella")
        at.text_input[1].set_value("I juggle.")
        for radio in at.radio[:4]:  # pronouns, then the three casting picks
            radio.set_value(radio.options[0])
        next(b for b in at.button if b.label == "Join the island").click().run()
        html = lambda: " ".join(m.value for m in at.markdown)
        for _ in range(200):
            assert not at.exception, str(at.exception)
            state = at.session_state["state"]
            buttons = {b.key: b for b in at.button}
            if state["waiting_for"] == "partner_line" and "feed_next" not in buttons and "phase_card_continue" not in buttons:
                break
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
        assert "Private chat with" in html()          # the chat is on the stage
        assert any(b.key == "coach_0" for b in at.button)  # Caesar's coaching beside it
        import show_words
        at.text_area[0].set_value("Hi partner!")  # typed but not sent yet
        next(b for b in at.button if b.key == "coach_0").click().run()
        assert not at.exception, str(at.exception)
        # the suggestion is added after what you typed; your unsent words are kept
        assert at.text_area[0].value == "Hi partner! " + show_words.PARTNER_COACHING[0], at.text_area[0].value
        assert at.session_state["state"]["waiting_for"] == "partner_line"  # nothing was sent
        ''')

    def test_result_lines_become_cards(self):
        contract_tests.TeamAdapterTests.run_contract(self, '''
        import ast
        from pathlib import Path
        source = Path(game.__file__).with_name("app.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        wanted = {"role_of_name", "faces", "totals_html", "special_event_html", "esc", "avatar", "avatar_color", "name_of"}
        code = ast.Module([n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in wanted], [])
        class Session(dict):
            __getattr__ = dict.get
        names = {"Villain": "Abel", "Loyalist": "Dylan", "You": "Bella"}
        session = Session(services={"names": names},
                          state={"players": ["Villain", "Loyalist", "You"], "eliminated": []})
        st = type("St", (), {"session_state": session})
        namespace = {"st": st, "html": __import__("html"), "game": game, "HUMAN_NAME": "You", "YOU_COLOR": "#000",
                     "AVATAR_COLORS": ["#111"]}
        exec(compile(code, "app_parts", "exec"), namespace)
        totals = namespace["special_event_html"]("Vote totals:\\nPair 1 (Abel & Dylan): 2 votes\\nPair 2 (Bella & Zed): 0 votes")
        assert "ai-tally" in totals and "2 votes" in totals and "0 votes" in totals
        out = namespace["special_event_html"]("ELIMINATED: Abel & Dylan")
        assert "Eliminated" in out and "They join the jury" in out and out.count("ai-tile") == 2
        assert "Immunity" in namespace["special_event_html"]("Game: IMMUNITY: Abel & Dylan")
        assert "The winners" in namespace["special_event_html"]("Game: WINNERS: Abel & Dylan")
        assert namespace["special_event_html"]("Caesar: hello") is None
        ''')

    def test_a_click_during_a_slow_step_waits_instead_of_getting_stuck(self):
        """Streamlit starts a new copy of the page when you click during a slow AI call. That copy
        used to draw "Caesar is thinking" with no Next button and stay that way forever."""
        contract_tests.TeamAdapterTests.run_contract(self, '''
        import threading, time
        from pathlib import Path
        from streamlit.testing.v1 import AppTest
        import ui_test_steps
        at = AppTest.from_file(str(Path(game.__file__).with_name("app.py")), default_timeout=20).run()
        ui_test_steps.start_from_welcome(at)
        at.text_input[0].set_value("Bella")
        at.text_input[1].set_value("I juggle.")
        for radio in at.radio[:4]:  # pronouns, then the three casting picks
            radio.set_value(radio.options[0])
        next(b for b in at.button if b.label == "Join the island").click().run()
        gate = at.session_state["engine_gate"]
        gate.acquire()  # another copy of the page is in the middle of a step
        threading.Thread(target=lambda: (time.sleep(1.0), gate.release())).start()
        at.run()
        assert not at.exception, str(at.exception)
        assert not gate.locked()
        keys = {b.key for b in at.button}
        assert "feed_next" in keys or "phase_card_continue" in keys, keys  # never stuck without a way on
        ''')

    def test_welcome_picks_the_game_first_then_how_to_play(self):
        contract_tests.TeamAdapterTests.run_contract(self, '''
        from pathlib import Path
        from streamlit.testing.v1 import AppTest
        at = AppTest.from_file(str(Path(game.__file__).with_name("app.py")), default_timeout=20).run()
        keys = {b.key for b in at.button}
        labels = {b.label for b in at.button}
        assert {"pick_quick", "pick_standard"} <= keys            # step 1: only the game choice
        assert "Let's play!" not in labels and "New game" not in labels
        assert not at.selectbox                                    # no second mode box in the sidebar
        next(b for b in at.button if b.key == "pick_standard").click().run()
        assert "pick_quick" not in {b.key for b in at.button}      # step 2: How to Play
        next(b for b in at.button if b.key == "change_mode").click().run()
        assert "pick_standard" in {b.key for b in at.button}       # changed my mind: back to step 1
        next(b for b in at.button if b.key == "pick_standard").click().run()
        while not any(b.key == "welcome_page_done" for b in at.button):
            next(b for b in at.button if b.key == "welcome_page_next").click().run()
        assert any("twice" in m.value for m in at.markdown)        # Standard's How to Play
        next(b for b in at.button if b.key == "welcome_page_done").click().run()
        assert at.session_state["mode"] == "standard" and at.session_state["state"]["waiting_for"] == "name"
        next(b for b in at.button if b.key == "top_new").click().run()   # mid-game: asks first
        assert "state" in at.session_state                                # nothing lost yet
        at.button(key="new_game_cancel").click().run()
        assert "state" in at.session_state                                # "Keep playing" keeps the game
        next(b for b in at.button if b.key == "top_new").click().run()
        at.button(key="new_game_confirm").click().run()                   # back to the choice
        assert "state" not in at.session_state
        assert "pick_quick" in {b.key for b in at.button}
        ''')


if __name__ == "__main__":
    unittest.main()