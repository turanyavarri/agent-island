"""A new random cast each game: names (with their faces and pronouns) dealt to personalities."""

import importlib.util
import random
import unittest

import agents
import pixel_avatars
import screen_extras
import test_team_adapters as contract_tests


class DealTests(unittest.TestCase):
    def test_every_name_is_dealt_once_and_the_deal_changes(self):
        deals = {tuple(agents.deal_cast(random.Random(seed)).items()) for seed in range(20)}
        self.assertGreater(len(deals), 1)
        for deal in deals:
            deal = dict(deal)
            self.assertEqual(set(deal), set(agents.DEFAULT_CAST))
            self.assertEqual(sorted(deal.values()), sorted(agents.DEFAULT_CAST.values()))

    def test_faces_and_pronouns_go_with_the_name_not_the_personality(self):
        self.assertEqual(pixel_avatars.contestant_svg("Villain", "Hailey"),
                         pixel_avatars.contestant_svg("Chaos Agent", "Hailey"))
        self.assertEqual(screen_extras._pronoun("Villain", {"Villain": "Justin"}), "he")
        self.assertEqual(screen_extras._pronoun("Paranoid", {"Paranoid": "Selena"}), "she")

    def test_the_fixed_cast_is_still_there_for_evaluations(self):
        before = dict(agents.SHOW_NAMES)
        try:
            agents.use_cast({"Villain": "Hailey", "Chaos Agent": "Selena"})
            self.assertEqual(agents.SHOW_NAMES["Villain"], "Hailey")
            self.assertEqual(agents.PRONOUNS["Villain"], "she")
            agents.use_cast(None)
            self.assertEqual({r: agents.SHOW_NAMES[r] for r in agents.DEFAULT_CAST}, agents.DEFAULT_CAST)
            self.assertIn("Dylan (he), Zayn (he), Taylor (she)", agents.pronouns_text())
        finally:
            agents.SHOW_NAMES.update(before)


@unittest.skipUnless(importlib.util.find_spec("streamlit") and importlib.util.find_spec("pandas"),
                     "Install requirements.txt to run the Streamlit check.")
class TwoGamesAtOnceTests(unittest.TestCase):
    def test_two_games_on_one_server_keep_their_own_casts(self):
        contract_tests.TeamAdapterTests.run_contract(self, '''
        from pathlib import Path
        from streamlit.testing.v1 import AppTest
        import ui_test_steps
        root = Path(game.__file__).parent

        def click(at, player):
            """One player action, the way the web integration test plays."""
            state = at.session_state["state"]
            if state["phase"] == "finished":
                return False
            for key in ("phase_card_continue", "feed_next"):
                button = next((b for b in at.button if b.key == key), None)
                if button:
                    button.click().run()
                    return True
            kind = state["waiting_for"]
            if kind == "name":
                at.text_input[0].set_value(player)
                at.text_input[1].set_value("I once won a pie-eating contest.")
                for radio in at.radio[:4]:  # pronouns, then the three casting picks
                    radio.set_value(radio.options[0])
                label = "Join the island"
            elif kind == "jury_watch":
                next(b for b in at.button if b.label.startswith("Watch the ")).click().run()
                return True
            elif kind == "notebook":
                label = "Skip notebook"
            elif kind in ("partner_line", "jury_line", "vote_huddle_line", "island_line"):
                at.text_area[0].set_value("Let us compare the promises we heard.")
                label = "Send"
            elif kind in ("intro", "speak", "confess", "pitch"):
                at.text_area[0].set_value("I will support my partner and remember our promises.")
                label = {"intro": "Answer Caesar", "speak": "Say it", "confess": "Save confession",
                         "pitch": "Deliver our pitch"}[kind]
            elif kind == "vote_huddle":
                next(b for b in at.button if b.key == "join_vote_huddle").click().run()
                return True
            elif kind == "jury_listen":
                next(b for b in at.button if b.key == "jury_listen_go").click().run()
                return True
            elif kind == "partner_wish":
                at.button(key="wish_" + [p for p in state["players"] if p != "You"][0]).click().run()  # choose on the card
                label = "Send wish to Caesar ▸"
            elif kind == "island_action":
                stay = next(b for b in at.button if b.key == "act_stay")
                stay.click().run()
                return True
            elif kind == "island_answer":
                at.button(key="answer_yes").click().run()
                return True
            elif kind in ("vote", "jury_vote"):
                at.button(key=f"vote_pick_{game.eligible_pairs(state, 'You')[0]}" if kind == "vote" else "jury_pick_0").click().run()
                label = "Cast vote" if kind == "vote" else "Cast jury vote"
            else:
                raise AssertionError(f"Unhandled input: {kind}")
            button = next(b for b in at.button if b.label == label)
            assert not button.disabled, (kind, label, [(r.label, r.options, r.value) for r in at.radio], game.eligible_pairs(state, "You"))
            button.click().run()
            return True

        games = {}
        for player in ("Bella", "Julia"):
            at = AppTest.from_file(str(root / "app.py"), default_timeout=20).run()
            ui_test_steps.start_from_welcome(at, "quick")
            games[player] = at
        casts = {p: dict(at.session_state["services"]["names"]) for p, at in games.items()}
        roles = [r for r in games["Bella"].session_state["state"]["cast"] if r != "You"]

        for _ in range(600):  # take turns, one click each, like two people on the preview at once
            moved = [click(at, player) for player, at in games.items()]
            for at in games.values():
                assert not at.exception, str(at.exception)
                assert not at.session_state["error"], at.session_state["error"]
            if not any(moved):
                break
        else:
            raise AssertionError("The two games did not finish.")

        for player, at in games.items():
            state = at.session_state["state"]
            names = at.session_state["services"]["names"]
            assert names["You"] == player
            for role, lines in state["interview_log"].items():  # written mid-step, under each game's own cast
                assert lines[0].startswith(names[role] + ": "), (player, role, lines[0])
            assert all(line.startswith(names[role] + ": ") for role in roles
                       for line in state["interview_log"][role][::2])
        saved = sorted(Path("games").glob("*/*.json"))
        assert len(saved) == 2
        import json
        for path in saved:
            record = json.loads(path.read_text(encoding="utf-8"))
            player = record["player_display_name"]
            expected = {r: casts[player][r] for r in record["cast"] if r != "You"}
            assert {r: n for r, n in record["show_names"].items() if r != "You"} == expected, (player, record["show_names"])
        ''', timeout=300)


if __name__ == "__main__":
    unittest.main()
