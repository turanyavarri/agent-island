"""Code-only checks over saved games; no AI, API keys, or external packages.

Rates describe saved behavior, not proof that feelings caused a decision.
Spoiler/phrase matches are review candidates, not semantic judgments.
Private text is never included in the emitted report.
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import re

ROLE_LABELS = ("Charmer", "Villain", "Loyalist", "Observer", "Chaos Agent", "Paranoid", "Strategist")
ROLE_WORDS = re.compile(r"\b(?:" + "|".join(re.escape(x) for x in ROLE_LABELS) + r")\b", re.I)


def rate(hits, total):
    return hits / total if total else None


def integer(value):
    return type(value) is int


def first_choice(ballot):
    if integer(ballot):
        return ballot
    if isinstance(ballot, list) and ballot and all(integer(n) for n in ballot):
        return ballot[0]
    return None


def votes_follow_feelings(record):
    snapshots = {str(row.get("round")): row.get("opinions", {})
                 for row in record.get("opinion_history", []) if isinstance(row, dict)}
    checked = hits = informative = informative_hits = forced = equal = 0
    chance_sum = 0.0
    skipped = Counter()
    for row in record.get("round_history", []):
        if not isinstance(row, dict):
            skipped["invalid_round"] += 1
            continue
        opinions = snapshots.get(str(row.get("round")))
        pairs = row.get("pairs", [])
        votes = row.get("votes", {})
        if not isinstance(pairs, list) or any(not isinstance(p, (list, tuple)) or len(p) != 2 for p in pairs):
            skipped["invalid_pairs"] += 1
            continue
        if not isinstance(votes, dict):
            skipped["invalid_votes"] += 1
            continue
        immune = row.get("immune_pairs", [])
        for voter, ballot in votes.items():
            if voter == "You":
                continue
            choice = first_choice(ballot)
            own = [i for i, pair in enumerate(pairs) if voter in pair]
            eligible = [i for i in range(len(pairs)) if i not in own and i not in immune]
            if (len(own) != 1 or choice not in eligible
                    or isinstance(ballot, list) and (len(ballot) != len(eligible)
                                                     or set(ballot) != set(eligible))):
                skipped["invalid_ballot"] += 1
                continue
            if opinions is None or not isinstance(opinions, dict) or not isinstance(opinions.get(voter), dict):
                skipped["missing_round_opinions"] += 1
                continue
            mine = opinions[voter]
            if any(not integer(mine.get(target)) for i in eligible for target in pairs[i]):
                skipped["missing_pair_scores"] += 1
                continue
            scores = {i: sum(mine[target] for target in pairs[i]) for i in eligible}
            lowest = min(scores.values())
            least_liked = [i for i in eligible if scores[i] == lowest]
            hit = choice in least_liked
            checked += 1
            hits += hit
            if len(eligible) == 1:
                forced += 1
            elif len(least_liked) == len(eligible):
                equal += 1
            else:
                informative += 1
                informative_hits += hit
                chance_sum += len(least_liked) / len(eligible)
    return {
        "definition": "First-choice AI votes versus the minimum sum of the two targets' scores in the same round's snapshot; own and immune pairs excluded.",
        "assessed_votes": checked, "least_liked_hits": hits,
        "all_assessed_hit_rate": rate(hits, checked),
        "forced_votes": forced, "all_equal_votes": equal,
        "informative_votes": informative, "informative_hits": informative_hits,
        "informative_hit_rate": rate(informative_hits, informative),
        "uniform_chance_baseline": rate(chance_sum, informative),
        "skipped": dict(skipped),
    }


def prediction_accuracy(record):
    rounds = {str(row.get("round")): row for row in record.get("round_history", []) if isinstance(row, dict)}
    seen = set()
    correct = assessed = skipped = 0
    for prediction in record.get("_host_predictions", []):
        if not isinstance(prediction, dict):
            skipped += 1
            continue
        key = str(prediction.get("round"))
        row = rounds.get(key)
        number = prediction.get("pair_number")
        pairs = row.get("pairs", []) if row else []
        eliminated = row.get("eliminated", []) if row else []
        if key in seen or not integer(number) or not 0 <= number < len(pairs) or len(eliminated) != 2:
            skipped += 1
            continue
        seen.add(key)
        assessed += 1
        correct += set(pairs[number]) == set(eliminated)
    return {"correct": correct, "assessed": assessed, "accuracy": rate(correct, assessed), "skipped": skipped}


def spoiler_candidates(record):
    flags = []
    for i, line in enumerate(record.get("transcript", [])):
        if not isinstance(line, str) or not line.startswith("Caesar: "):
            continue
        labels = sorted({match.group(0).casefold() for match in ROLE_WORDS.finditer(line.split(": ", 1)[1])})
        if labels:
            flags.append({"transcript_index": i, "role_words": labels})
    return {"count": len(flags), "flags": flags,
            "interpretation": "Role-word matches require human review; ordinary uses of these words may be false positives."}


def grams(text, length=5):
    words = re.findall(r"\b\w+\b", text.casefold())
    return {tuple(words[i:i + length]) for i in range(max(0, len(words) - length + 1))}


def speaker_role(speaker, record):
    names = record.get("show_names", {})
    if speaker in record.get("cast", []):
        return speaker
    matches = [role for role, name in names.items() if name == speaker]
    return matches[0] if len(matches) == 1 else speaker


def privacy_checks(record):
    log = record.get("dialogue_log")
    if not isinstance(log, list) or not log:
        return {"status": "unavailable", "reason": "No chronological dialogue audience log; old records cannot establish who heard a phrase before it was repeated.",
                "private_lines_checked": 0, "routing_violations": [], "phrase_candidates": []}
    known = {}
    public_seen = set()
    private_sources = {}
    routing = []
    flags = []
    checked = skipped = 0
    for i, row in enumerate(log):
        if (not isinstance(row, dict) or not isinstance(row.get("text"), str)
                or not isinstance(row.get("listeners"), list)
                or row.get("scope") not in ("public", "room", "private")):
            skipped += 1
            continue
        audience = set(row["listeners"])
        text_grams = grams(row["text"])
        if row["scope"] == "private":
            people = row.get("participants")
            if not isinstance(people, list) or len(people) != 2:
                skipped += 1
                continue
            checked += 1
            outsiders = sorted(audience - set(people))
            if outsiders:
                routing.append({"event_index": i, "convo_id": row.get("convo_id"), "outside_listeners": outsiders})
            for gram in text_grams - public_seen:
                private_sources.setdefault(gram, (i, row.get("convo_id")))
        elif row["scope"] == "room" and row.get("room") == "Fire Pit":
            actor = speaker_role(row.get("speaker"), record)
            sources = set()
            for gram in text_grams - public_seen:
                if gram in private_sources and actor not in known.get(gram, set()):
                    sources.add(private_sources[gram])
            for source, convo_id in sorted(sources, key=lambda item: item[0]):
                flags.append({"event_index": i, "source_event_index": source, "convo_id": convo_id,
                              "speaker": actor})
        for gram in text_grams:
            known.setdefault(gram, set()).update(audience)
        if row["scope"] != "private":
            public_seen.update(text_grams)
    return {"status": "checked" if checked else "no_private_lines", "private_lines_checked": checked,
            "skipped_events": skipped, "routing_violations": routing, "phrase_candidates": flags,
            "interpretation": "Routing checks compare actual listeners with participants. Five-word repetitions are only review candidates; shared wording can be coincidence and paraphrases can be missed. Reports omit dialogue text."}


def detection_metrics(record):
    """Structured guesses only. Duplicate slots do not inflate rates.

    Invalid-output rates count normalized responses recorded by the engine,
    after helper-owned retries, not every underlying HTTP/model attempt.
    """
    cast = record.get("cast", [])
    guesses, seen = [], set()
    for row in record.get("human_guesses", []):
        if not isinstance(row, dict):
            continue
        slot = (row.get("round"), row.get("guesser"), row.get("kind"))
        if slot in seen:
            continue
        seen.add(slot)
        if (row.get("guesser") in cast and row.get("guesser") != "You"
                and row.get("guess") in cast and row.get("guess") != row.get("guesser")
                and row.get("kind") in ("confessional", "final")):
            guesses.append(row)
    correct = sum(row["guess"] == "You" for row in guesses)
    enabled = bool(record.get("features", {}).get("detection"))
    audit = [row for row in record.get("structured_output_audit", [])
             if isinstance(row, dict) and type(row.get("valid")) is bool]
    invalid = sum(not row["valid"] for row in audit)
    required = record.get("required_guesses", [])
    actual = {(row.get("round"), row.get("guesser"), row.get("kind")) for row in guesses}
    complete_guesses = bool(required) and all((r["round"], r["guesser"], r["kind"]) in actual for r in required)
    secret = bool(enabled and record.get("secret_win") and complete_guesses and not correct)
    ended = record.get("status", record.get("phase")) == "finished"
    winner = record.get("winner")
    valid_winner = (winner == ["You"] or winner == ("You",)) if secret else any(
        set(winner or []) == set(pair) for pair in record.get("pairs", []))
    jury = record.get("eliminated", [])
    ballots = record.get("jury_votes", {})
    valid_jury = bool(jury) and set(ballots) == set(jury) and all(type(v) is int and v in (0, 1) for v in ballots.values())
    completed = bool(ended and winner and valid_winner and valid_jury and len(record.get("pairs", [])) == 2)
    return {"enabled": enabled, "valid_guesses": len(guesses), "correct_guesses": correct,
            "detection_rate": rate(correct, len(guesses)), "secret_win": secret,
            "complete_guesses": complete_guesses, "structured_outputs": len(audit),
            "invalid_outputs": invalid, "invalid_output_rate": rate(invalid, len(audit)),
            "completed": completed,
            "definition": "Structured recorded guesses only; output validity counts normalized pairing, ballot and guess responses after parser-owned retries. Missing legacy telemetry is unavailable."}


def evaluate_game(record):
    if not isinstance(record, dict) or "round_history" not in record:
        raise ValueError("Expected a saved game containing round_history.")
    return {"schema_version": 1, "ai_mode": record.get("ai_mode", "unknown"),
            "provider": record.get("provider"), "model": record.get("model"),
            "game_status": record.get("status", record.get("phase", "unknown")),
            "human_detection": detection_metrics(record),
            "votes_follow_feelings": votes_follow_feelings(record),
            "host_predictions": prediction_accuracy(record),
            "spoiler_candidates": spoiler_candidates(record), "privacy": privacy_checks(record)}


def aggregate(reports, *, include_groups=True):
    checked = sum(r["votes_follow_feelings"]["assessed_votes"] for r in reports)
    hits = sum(r["votes_follow_feelings"]["least_liked_hits"] for r in reports)
    informative = sum(r["votes_follow_feelings"]["informative_votes"] for r in reports)
    informative_hits = sum(r["votes_follow_feelings"]["informative_hits"] for r in reports)
    chance = sum((r["votes_follow_feelings"]["uniform_chance_baseline"] or 0) * r["votes_follow_feelings"]["informative_votes"] for r in reports)
    predictions = sum(r["host_predictions"]["assessed"] for r in reports)
    correct = sum(r["host_predictions"]["correct"] for r in reports)
    result = {"games": len(reports), "ai_modes": dict(Counter(r["ai_mode"] for r in reports)),
            "assessed_votes": checked, "least_liked_hit_rate": rate(hits, checked),
            "informative_votes": informative, "informative_hit_rate": rate(informative_hits, informative),
            "uniform_chance_baseline": rate(chance, informative),
            "host_predictions": predictions, "host_correct": correct, "host_accuracy": rate(correct, predictions),
            "spoiler_candidates": sum(r["spoiler_candidates"]["count"] for r in reports),
            "privacy_routing_violations": sum(len(r["privacy"]["routing_violations"]) for r in reports),
            "privacy_phrase_candidates": sum(len(r["privacy"]["phrase_candidates"]) for r in reports),
            "games_without_privacy_audit": sum(r["privacy"]["status"] == "unavailable" for r in reports)}
    detection = [r["human_detection"] for r in reports if "human_detection" in r]
    enabled = [r for r in detection if r["enabled"]]
    result["human_detection"] = {
        "valid_guesses": sum(r["valid_guesses"] for r in enabled),
        "detection_rate": rate(sum(r["correct_guesses"] for r in enabled), sum(r["valid_guesses"] for r in enabled)),
        "undetected_win_rate": rate(sum(r["secret_win"] for r in enabled), len(enabled)),
        "invalid_output_rate": rate(sum(r["invalid_outputs"] for r in detection), sum(r["structured_outputs"] for r in detection)),
        "game_completion_rate": rate(sum(r["completed"] for r in detection), len(detection)),
    }
    if include_groups:
        result["by_ai_mode"] = {mode: aggregate([r for r in reports if r["ai_mode"] == mode], include_groups=False)
                                for mode in sorted({r["ai_mode"] for r in reports})}
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", type=Path, help="Saved game JSON files or folders searched recursively.")
    parser.add_argument("--output", type=Path, help="Write the private evaluation report to this file instead of stdout.")
    args = parser.parse_args(argv)
    files = set()
    for path in args.paths:
        files.update(path.rglob("*.json") if path.is_dir() else [path])
    if args.output:
        files.discard(args.output.resolve())
        files = {p for p in files if p.resolve() != args.output.resolve()}
    reports = []
    errors = []
    for path in sorted(files):
        try:
            report = evaluate_game(json.loads(path.read_text(encoding="utf-8")))
            reports.append({"file": str(path), **report})
        except (OSError, ValueError, TypeError, KeyError) as error:
            errors.append({"file": str(path), "error_type": type(error).__name__})
    result = {"summary": aggregate(reports), "games": reports, "input_errors": errors,
              "limitations": "These are code-only observations. AI-judge role guessing and semantic event checks are not implemented. Review lexical flags manually and report real/fake datasets separately."}
    text = json.dumps(result, indent=2, ensure_ascii=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0 if reports and not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
