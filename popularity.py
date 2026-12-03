"""Private popularity totals and adjustable weighted action ordering.

Score(target) = sum(opinions[observer][target]) over other active AI observers.
Weight(target) = minimum_weight + popularity_scale * (score - lowest_score).
Sampling is without replacement; every active contestant acts exactly once.
Scores are recomputed at the beginning of each beat, never shown to contestants.
"""

import math
import random


def popularity_scores(opinions, players):
    """Exclude eliminated observers, human-authored opinions, and self-opinions."""
    players = list(players)
    if not players or len(players) != len(set(players)):
        raise ValueError("Popularity needs a non-empty, unique active roster.")
    totals = dict.fromkeys(players, 0)
    for observer in players:
        if observer == "You":
            continue
        row = opinions.get(observer)
        if not isinstance(row, dict):
            raise ValueError("Missing active AI opinion row.")
        for target in players:
            if target == observer:
                continue
            value = row.get(target)
            if type(value) is not int or not -5 <= value <= 5:
                raise ValueError("Every active AI opinion must be an integer from -5 to 5.")
            totals[target] += value
    return totals


def popularity_weights(scores, *, minimum_weight=1.0, popularity_scale=1.0):
    """Translate negative totals to positive weights without changing their order.

    Increase minimum_weight to make ordering more uniform. Increase
    popularity_scale to favor popular contestants. Scale zero is uniform.
    """
    for value in (minimum_weight, popularity_scale):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError("Weight settings must be finite numbers.")
    if minimum_weight <= 0 or popularity_scale < 0:
        raise ValueError("Minimum weight must be positive and scale nonnegative.")
    if not scores:
        raise ValueError("Popularity scores cannot be empty.")
    if any(type(value) is not int for value in scores.values()):
        raise ValueError("Popularity totals must be integers.")
    lowest = min(scores.values())
    weights = {name: minimum_weight + popularity_scale * (score - lowest)
               for name, score in scores.items()}
    if not all(math.isfinite(value) and value > 0 for value in weights.values()):
        raise ValueError("Weight settings produced invalid weights.")
    return weights


def action_order(opinions, players, *, minimum_weight=1.0, popularity_scale=1.0, rng=None):
    """Return a weighted permutation without mutating the roster or opinions."""
    weights = popularity_weights(popularity_scores(opinions, players),
                                 minimum_weight=minimum_weight,
                                 popularity_scale=popularity_scale)
    remaining = list(players)
    result = []
    rng = random if rng is None else rng
    while remaining:
        chosen = rng.choices(remaining, weights=[weights[name] for name in remaining], k=1)[0]
        result.append(chosen)
        remaining.remove(chosen)
    return result
