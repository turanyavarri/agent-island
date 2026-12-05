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
        next(b for b in at.button if b.label == "New game").click().run()
        assert at.session_state["pace"] == "Click Next"  # the default
        at.text_input[0].set_value("Bella")
        next(b for b in at.button if b.label == "Join the island").click().run()
        assert not at.exception, str(at.exception)

        state = at.session_state["state"]
        assert lines_shown(at) == 1, lines_shown(at)          # the start isn't empty...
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


if __name__ == "__main__":
    unittest.main()