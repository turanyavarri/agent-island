"""Post-game reveal calculations for the UI; no AI calls or early disclosure."""
from copy import deepcopy
from popularity import popularity_scores


def prediction_results(predictions, rounds):
    """Compare pair snapshots, not indices that may change after elimination."""
    result = {"correct": 0, "assessed": 0, "entries": []}
    counts = {}
    for row in predictions:
        counts[row["round"]] = counts.get(row["round"], 0) + 1
    for row in predictions:
        outcome = "unavailable"
        history = [item for item in rounds if item["round"] == row["round"]]
        number, pairs = row.get("pair_number"), row.get("pairs", [])
        if counts[row["round"]] > 1:
            outcome = "duplicate"
        elif number is None:
            outcome = "skipped"
        elif not history:
            outcome = "pending"
        elif (len(history) == 1 and type(number) is int and 0 <= number < len(pairs)
              and len(pairs[number]) == 2 and len(set(pairs[number])) == 2
              and history[0].get("eliminated") and
              sorted(map(sorted, pairs)) == sorted(map(sorted, history[0]["pairs"]))):
            correct = set(pairs[number]) == set(history[0]["eliminated"])
            outcome = "correct" if correct else "incorrect"
            result["assessed"] += 1
            result["correct"] += int(correct)
        result["entries"].append({"round": row["round"], "outcome": outcome})
    return result


def build_reveal(state):
    """Only finished games. Ties use competition ranks: 1, 1, 3.

    Trust 1..5 and AI feelings -5..5 keep their original scales. Missing legacy
    data is unavailable, never fabricated as a neutral score.
    """
    if state.get("phase") != "finished":
        raise ValueError("Reveal data is available only after the game finishes.")
    rounds = state.get("round_history", [])
    notebooks = state.get("player_notebook", [])
    popularity, reads = [], []
    for history in rounds:
        number = history["round"]
        snapshots = [row for row in state.get("opinion_history", []) if row["round"] == number]
        roster = [person for pair in history["pairs"] for person in pair]
        opinions = snapshots[0].get("opinions", {}) if len(snapshots) == 1 else {}
        try:
            scores = popularity_scores(opinions, roster)
        except ValueError:
            scores = None
        popularity.append({"round": number, "available": scores is not None,
                           "ranking": [] if scores is None else [
                               {"player": person, "score": scores[person],
                                "rank": 1 + sum(score > scores[person] for score in scores.values())}
                               for person in sorted(roster, key=lambda person: -scores[person])]})
        for entry in (row for row in notebooks if row["round"] == number):
            answers, comparisons = entry["answers"], []
            for field, target in (("partner_trust", entry.get("partner")),
                                  ("trust_most", answers.get("trust_most")),
                                  ("trust_least", answers.get("trust_least")),
                                  ("meet_next", answers.get("meet_next"))):
                value = opinions.get(target, {}).get("You") if target in roster else None
                comparisons.append({"field": field, "answer": answers.get(field), "target": target,
                                    "feeling_toward_player": value if type(value) is int and -5 <= value <= 5 else None})
            reads.append({"round": number, "skipped": entry.get("skipped", False), "comparisons": comparisons})
    player_predictions = [{"round": row["round"], "pairs": row["pairs"],
                           "pair_number": row["answers"].get("prediction")} for row in notebooks]
    return deepcopy({"detection": {"named": state.get("human_named"), "secret_win": state.get("secret_win", False),
                                    "guesses": state.get("human_guesses", [])},
                     "popularity": popularity, "reads_vs_reality": reads,
                     "partner_wishes": state.get("partner_wishes", []),
                     "predictions": {"player": prediction_results(player_predictions, rounds),
                                     "caesar": prediction_results(state.get("_host_predictions", []), rounds)}})


def final_outcome(state, human="You"):
    """The human's two results, from the saved records only:
    {"key": "both" | "jury" | "secret" | "none", "jury_won", "secret_won", "detection",
     "jury_pair" (the pair the jury picked), "out_round" (or None), "named_by" (how many contestants ever named the human)}.
    The jury's pick is jury_winner. "winner" is the overall result: round_flow replaces it with the human
    alone after a secret win, so it can't say who won the jury vote. Older records without jury_winner
    fall back to "winner" when that is still a pair."""
    winner = tuple(state.get("winner") or ())
    jury_pair = tuple(state.get("jury_winner") or (winner if len(winner) == 2 else ()))
    detection = bool((state.get("features") or {}).get("detection"))
    jury_won = human in jury_pair
    secret_won = detection and state.get("human_named") is False  # True = named, None = undecided
    out_round = next((row.get("round") for row in state.get("round_history") or []
                      if human in (row.get("eliminated") or [])), None)
    named_by = len({g.get("guesser") for g in state.get("human_guesses") or [] if g.get("guess") == human})
    key = "both" if jury_won and secret_won else "jury" if jury_won else "secret" if secret_won else "none"
    return {"key": key, "jury_won": jury_won, "secret_won": secret_won, "detection": detection,
            "jury_pair": jury_pair, "out_round": out_round, "named_by": named_by}
