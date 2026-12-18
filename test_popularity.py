"""Offline checks for private popularity-weighted scheduling."""

from copy import deepcopy
import random
import unittest
from unittest.mock import patch

import island
from popularity import action_order, popularity_scores, popularity_weights
from test_island import fixture


class PopularityTests(unittest.TestCase):
    def test_only_other_active_ai_count(self):
        opinions = {"A": {"You": -5, "B": 2}, "B": {"You": 1, "A": -3},
                    "Eliminated": {"You": 5, "A": 5, "B": 5},
                    "You": {"A": 5, "B": 5}}
        self.assertEqual(popularity_scores(opinions, ["You", "A", "B"]),
                         {"You": -4, "A": -3, "B": 2})

    def test_negative_scores_and_adjustable_formula(self):
        scores = {"A": -4, "B": -3, "C": 2}
        self.assertEqual(popularity_weights(scores), {"A": 1, "B": 2, "C": 7})
        self.assertEqual(popularity_weights(scores, minimum_weight=2, popularity_scale=0.5),
                         {"A": 2, "B": 2.5, "C": 5})
        self.assertEqual(popularity_weights(scores, popularity_scale=0), dict.fromkeys(scores, 1))
        self.assertEqual(popularity_weights({"A": -5, "B": -5}), {"A": 1, "B": 1})

    def test_invalid_settings_and_missing_scores_fail(self):
        for kwargs in ({"minimum_weight": 0}, {"popularity_scale": -1},
                       {"minimum_weight": float("inf")}, {"popularity_scale": True}):
            with self.assertRaises(ValueError):
                popularity_weights({"A": 1}, **kwargs)
        for value in (None, True, 6, 1.5):
            with self.assertRaises(ValueError):
                popularity_scores({"A": {"You": value}}, ["You", "A"])

    def test_sampling_uses_weights_without_replacement(self):
        class Recorder:
            calls = []
            def choices(self, people, weights, k):
                self.calls.append((people[:], weights[:], k))
                return [people[-1]]
        rng = Recorder()
        players = ["You", "A", "B"]
        opinions = {"A": {"You": -5, "B": 2}, "B": {"You": 1, "A": -3}}
        before = deepcopy((players, opinions))
        self.assertEqual(action_order(opinions, players, rng=rng), ["B", "A", "You"])
        self.assertEqual(rng.calls[0], (players, [1, 2, 7], 1))
        self.assertEqual(rng.calls[1], (["You", "A"], [1, 2], 1))
        self.assertEqual((players, opinions), before)
        self.assertEqual(action_order(opinions, players, rng=random.Random(5)),
                         action_order(opinions, players, rng=random.Random(5)))

    def test_scheduler_samples_once_each_beat_and_keeps_roster_private(self):
        state = fixture()
        original = state["players"][:]
        first, second = list(reversed(original)), original[1:] + original[:1]
        with patch("island.action_order", side_effect=[first, second]) as sampler:
            for actor in first:
                self.assertEqual(island.next_request(state), {"kind": "action", "actor": actor})
                self.assertEqual(island.next_request(state)["actor"], actor)
                island.submit_action(state, actor, {"kind": "stay"}, {})
            self.assertEqual(sampler.call_count, 1)
            while island.next_request(state)["kind"] == "line":  # everyone at the Fire Pit talks first
                request = island.next_request(state)
                island.submit_line(state, request["actor"], island.PASS, {})
            self.assertEqual(island.next_request(state)["actor"], second[0])
            self.assertEqual(sampler.call_count, 2)
        self.assertEqual(state["players"], original)
        view = island.agent_view(state, original[0])
        self.assertNotIn("action_order", view)
        self.assertNotIn("popularity_policy", view)
        self.assertNotIn("popularity", view)

    def test_the_turn_order_is_followed_and_all_talk_waits_for_everyones_turn(self):
        # Nobody talks during the turns any more, so the human's place in the order is never
        # special: everyone keeps their sampled place, and the Fire Pit talks afterwards.
        state = fixture()
        players = state["players"][:]
        human_first = ["You"] + [p for p in players if p != "You"]
        with patch("island.action_order", return_value=human_first):
            order = []
            while len(order) < len(players):  # one hour: everyone acts once
                request = island.next_request(state)
                order.append(request["actor"])
                island.submit_action(state, request["actor"], {"kind": "stay"}, {})
        self.assertEqual(order, human_first)
        self.assertEqual(island.next_request(state)["kind"], "line")
        self.assertEqual(state["transcript"], [])  # not a word before the last turn was taken
