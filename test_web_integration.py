"""Headless Streamlit forms check; optional when UI dependencies are absent."""

import importlib.util
import unittest

import test_team_adapters as contract_tests


@unittest.skipUnless(importlib.util.find_spec("streamlit") and importlib.util.find_spec("pandas"),
                     "Install requirements.txt to run the Streamlit integration check.")
class WebIntegrationTests(unittest.TestCase):
    def test_quick_and_standard_finish_through_the_actual_web_forms(self):
        contract_tests.TeamAdapterTests.run_contract(self, '''
        from pathlib import Path
        from streamlit.testing.v1 import AppTest
        import ui_test_steps
        root = Path(game.__file__).parent
        for mode in ("quick", "standard"):
            at = AppTest.from_file(str(root / "app.py"), default_timeout=20).run()
            assert not at.exception, str(at.exception)
            assert "feed_skip" not in [b.key for b in at.button]
            ui_test_steps.start_from_welcome(at, mode)
            acknowledged = set()
            for turn in range(1000):
                assert not at.exception, str(at.exception)
                state = at.session_state["state"]
                assert not at.session_state["error"], at.session_state["error"]
                assert not state["blocked_reason"], state["blocked_reason"]
                if state["phase"] == "finished" and any(b.label == "Open the reveal" for b in at.button):
                    break
                card = next((b for b in at.button if b.key == "phase_card_continue"), None)
                if card:  # Caesar's card opens each phase
                    feed, shown = at.session_state["feed"], at.session_state["shown"]
                    header = next(i for i in range(shown - 1, -1, -1) if feed[i][0] == "phase")
                    acknowledged.add(at.session_state["phase_at"][header])
                    assert "feed_next" not in [b.key for b in at.button]
                    card.click().run()
                    continue
                next_button = next((b for b in at.button if b.key == "feed_next"), None)
                if next_button:
                    next_button.click().run()
                    continue
                kind = state["waiting_for"]
                if kind == "name":
                    at.text_input[0].set_value("Bella")
                    at.text_input[1].set_value("I once won a pie-eating contest.")
                    for radio in at.radio[:3]:
                        radio.set_value(radio.options[0])
                    label = "Join the island"
                elif kind == "jury_watch":  # pick a different room each hour, then watch it
                    rooms = at.radio(key=f"jury_room_{state['round']}_{state['clock']}")
                    rooms.set_value(["Fire Pit", "Beach", "Kitchen", "Hammocks"][state["clock"] % 4]).run()
                    next(b for b in at.button if b.label.startswith("Watch the ")).click().run()
                    continue
                elif kind == "notebook":
                    next(b for b in at.button if b.label == "Skip notebook").click().run()
                    continue
                elif kind in ("partner_line", "jury_line", "vote_huddle_line"):
                    at.text_area[0].set_value("Let us compare the promises we heard.")
                    next(b for b in at.button if b.label == "Send").click().run()
                    continue
                elif kind in ("intro", "speak", "confess", "pitch", "island_line"):
                    at.text_area[0].set_value("I will support my partner and remember our promises.")
                    label = {"intro": "Answer Caesar", "speak": "Say it", "confess": "Save confession",
                             "pitch": "Deliver our pitch", "island_line": "Send"}[kind]
                elif kind == "vote_huddle":
                    next(b for b in at.button if b.key == "join_vote_huddle").click().run()  # no skip: the check-in is part of every round
                    continue
                elif kind == "jury_listen":  # listen in on the first pair's check-in
                    at.radio(key=f"jury_listen_{state['round']}_{state['_pair_chat']['stage']}").set_value(0).run()
                    next(b for b in at.button if b.key == "jury_listen_go").click().run()
                    continue
                elif kind == "partner_wish":
                    candidates = [p for p in state["players"] if p != "You"]
                    at.radio(key="partner_wish_choice").set_value(candidates[0])
                    label = "Send wish to Caesar"
                elif kind == "island_action":
                    # buttons live in the room cards: "Walk here" (key walk_<room>), "Talk to X", stay/leave
                    buttons = list(at.button)
                    walk = next((b for b in buttons if b.key == "walk_beach"), None)
                    talk = next((b for b in buttons if b.label.startswith("Talk to ")), None)
                    stay = next((b for b in buttons if b.label in ("Stay and listen", "Stay put and listen", "Stay in the conversation", "Stay here")), None)
                    pick = walk if (state["clock"] == 0 and walk) else (talk or stay)
                    assert pick is not None, [b.label for b in buttons]
                    pick.click().run()
                    continue
                elif kind in ("vote", "jury_vote"):
                    # the button stays disabled until a pair is picked (no accidental default vote)
                    assert next(b for b in at.button if b.label in ("Cast vote", "Cast jury vote")).disabled
                    at.radio[0].set_value(game.eligible_pairs(state, "You")[0] if kind == "vote" else 0).run()
                    label = "Cast vote" if kind == "vote" else "Cast jury vote"
                else:
                    raise AssertionError(f"Unhandled input: {kind}")
                next(b for b in at.button if b.label == label).click().run()
            else:
                raise AssertionError("The interface did not finish within 250 clicks.")
            assert at.session_state["saved"]
            assert state["island_policies"] == {"private_visibility": "participants", "quota_policy": "starter"}
            assert {"intro", "pairing", "partner_chat", "island_hour", "last_call", "confessionals",
                    "vote_huddle", "vote", "elimination", "final_pitches", "jury_deliberation",
                    "jury_vote", "final_guesses"} <= acknowledged, acknowledged
            assert state["winner"]
            assert state["jury_winner"]
            assert len(state["human_guesses"]) == len(state["required_guesses"])
            card = next((b for b in at.button if b.key == "phase_card_continue"), None)
            if card:
                card.click().run()
            next(b for b in at.button if b.label == "Open the reveal").click().run()
            assert not at.exception, str(at.exception)
            assert len(at.tabs) == 8  # a live game: the reveal's own tabs only
            assert any(tab.label.endswith(" Who wanted whom") for tab in at.tabs)
            wish = next(row for row in state["reveal_data"]["partner_wishes"] if row["wisher"] == "You")
            assert wish["wish"] == state["player_partner_wish"]
        records = [json.loads(p.read_text(encoding="utf-8")) for p in Path("games").glob("*/*.json")]
        assert len(records) == 2 and all(row["status"] == "finished" for row in records)
        for row in records:  # an hourly map snapshot, for replays (replay.rooms_at)
            hours = {(snap["round"], snap["clock"]) for snap in row["room_snapshots"]}
            assert hours == {(past["round"], clock) for past in row["round_history"]
                             for clock in range(row["settings"]["beats"])}, sorted(hours)

        # The same two games as replays: watch each one through to its reveal.
        import replay
        replay.REPLAY_FOLDER = str(Path("replays").resolve())
        Path("replays").mkdir()
        for record in records:  # simulated here; real games are checked in make_replay.py
            # Something said at the Fire Pit while the player was elsewhere, about the player
            record["dialogue_log"].append({"round": 1, "clock": 2, "speaker": "Paranoid", "scope": "room",
                                           "text": "Bella just gave me a plan, so who wants me quiet?",
                                           "listeners": ["Paranoid", "Loyalist"], "room": "Fire Pit"})
            Path(replay.replay_path(record["island_mode"])).write_text(json.dumps(record), encoding="utf-8")
        assert replay.available() == ["standard", "quick"]
        for mode in ("quick", "standard"):
            at = AppTest.from_file(str(root / "app.py"), default_timeout=20).run()
            assert not at.exception, str(at.exception)
            at.button(key=f"replay_{mode}").click().run()
            assert not at.exception, str(at.exception)
            checkpoints = replay.build_checkpoints(replay.load(mode))
            assert len(checkpoints) > 3, len(checkpoints)
            at.button(key="replay_next").click().run()
            at.toggle(key="replay_unheard").set_value(True).run()
            for _ in checkpoints[2:]:
                at.button(key="replay_next").click().run()
                assert not at.exception, str(at.exception)
            assert at.button(key="replay_next").disabled
            at.button(key="replay_reveal").click().run()
            assert not at.exception, str(at.exception)
            assert len(at.tabs) == 11  # the 8 reveal tabs, then the board and both notebooks
            labels = [tab.label for tab in at.tabs]
            assert [label.split(" ", 1)[1] for label in labels[8:]] == ["Casting board", "Caesar's notebook", "Bella's notebook"], labels
            text = " ".join(m.value for m in at.markdown)
            assert "What Caesar noticed" in text or "keeping" in text, "Caesar's notebook is empty"
            assert "Round 1" in text, "the player's notebook is empty"
            overheard = [e.label for e in at.expander if e.label.startswith("Round 1 · Fire Pit, 2 pm")]
            assert overheard and overheard[0].endswith("mentions you"), [e.label for e in at.expander]
            top = " ".join(m.value for m in at.markdown)
            assert "Win #1 · the jury vote" in top and "Win #2 · the secret mission" in top
            import show_words
            import reveal as reveal_rules  # the headline follows the recorded outcome, whichever of the four it is
            expected = show_words.REVEAL_RESULTS[reveal_rules.final_outcome(replay.load(mode))["key"]][0]
            import html
            assert html.escape(expected) in top, expected
            at.button(key="end_reveal").click().run()
            at.button(key="replay_leave").click().run()
            assert not at.exception, str(at.exception)
            assert "replay_mode" not in at.session_state
        ''', timeout=240)


if __name__ == "__main__":
    unittest.main()