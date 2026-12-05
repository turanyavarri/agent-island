"""
judge_check.py - the AI-judge checks on saved games: in-character score and invented events.

For each saved game, it samples lines the AI contestants really said (public and private)
and asks a judge AI two things about each one, in a single call:
  1. In character, 1 to 5: does this line sound like this personality?
     The judge reads a short neutral summary of the personality (the same ones
     blind_role_test.py uses), never the prompts themselves.
  2. Invented events: does the line claim something happened IN THE GAME that didn't?
     The judge sees only what that contestant had actually heard before the line.
     Stories about their life before the island don't count; only game events do.

Run (real games only; fake-mode games are skipped unless --include-fake):
    python judge_check.py games
    python judge_check.py games --per-role 8 --output logs/judge_report.json

Cost: one short judge call per sampled line. The default samples 5 lines per contestant,
so a Quick game is about 25 calls. These are judge opinions: evidence, not proof, and the
judge is the same model that wrote the lines.
"""

import argparse
import json
import random
import sys
from pathlib import Path

from llm import ask_ai_json

NOT_CONTESTANTS = {"Caesar", "Game"}

# Neutral personality summaries, shared with blind_role_test.py so both checks judge
# against the same descriptions.
from blind_role_test import ROLE_SUMMARIES

JUDGE_INSTRUCTIONS = "You are a careful, fair judge of a reality-show game transcript."


def load_records(paths):
    """Every saved game JSON under these files or folders."""
    files = []
    for path in map(Path, paths):
        files.extend(sorted(path.rglob("*.json")) if path.is_dir() else [path])
    records = []
    for file in files:
        try:
            record = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(record, dict) and record.get("dialogue_log") and record.get("show_names"):
            record["_file"] = str(file)
            records.append(record)
    return records


def role_of(record):
    """Show name -> role key, e.g. "Selena" -> "Villain"."""
    return {name: role for role, name in record["show_names"].items()}


def heard_before(record, index, role, limit=40):
    """What this contestant had heard before line `index`: public lines plus private ones they were in."""
    rows = record["dialogue_log"][:index]
    heard = [f"{r['speaker']}: {r['text']}" for r in rows if role in (r.get("listeners") or [])]
    return heard[-limit:]


def sample_lines(record, per_role=5, rng=random):
    """Up to per_role (index, role, row) picks for each AI contestant, from everything they said."""
    roles = role_of(record)
    by_role = {}
    for i, row in enumerate(record["dialogue_log"]):
        role = roles.get(row.get("speaker"))
        if role and role != "You" and row.get("speaker") not in NOT_CONTESTANTS and role in ROLE_SUMMARIES:
            by_role.setdefault(role, []).append((i, role, row))
    picks = []
    for role, rows in sorted(by_role.items()):
        picks.extend(rng.sample(rows, min(per_role, len(rows))))
    return picks


def judge_line(record, index, role, row):
    """One judge call: in-character score and invented events for one line.
    Returns {"score": 1-5 or None, "invented": True/False/None, "claim": str, "why": str}."""
    heard = heard_before(record, index, role)
    name = row["speaker"]
    question = (
        f"PERSONALITY of {name}: {ROLE_SUMMARIES[role]}\n\n"
        f"WHAT {name.upper()} HAD HEARD IN THE GAME BEFORE THIS LINE:\n"
        + ("\n".join(heard) or "(nothing yet)")
        + f"\n\nTHE LINE TO JUDGE ({'private chat' if row.get('scope') == 'private' else 'public'}):\n"
        f"{name}: {row['text']}\n\n"
        "1. \"score\": how well does the line fit the personality, 1 (not at all) to 5 (unmistakably them)?\n"
        "2. \"invented\": does the line state as fact that something happened in THIS GAME (something "
        "someone said or did on the island) that the transcript above does not show? Stories about their "
        "life before the island, opinions, guesses and suspicions do NOT count. true or false.\n"
        "3. \"claim\": if invented, the made-up claim in a few words, else \"\".\n"
        "4. \"why\": one short sentence on the score.\n"
        'Reply as JSON: {"score": 1, "invented": false, "claim": "", "why": ""}'
    )
    result = ask_ai_json(JUDGE_INSTRUCTIONS, question, max_tokens=300)
    if not isinstance(result, dict):
        return {"score": None, "invented": None, "claim": "", "why": "judge reply unusable"}
    score = result.get("score")
    score = score if type(score) is int and 1 <= score <= 5 else None
    invented = result.get("invented") if isinstance(result.get("invented"), bool) else None
    return {"score": score, "invented": invented,
            "claim": str(result.get("claim") or "") if invented else "",
            "why": str(result.get("why") or "")}


def judge_games(records, per_role=5, seed=7):
    rng = random.Random(seed)
    rows = []
    for record in records:
        for index, role, row in sample_lines(record, per_role, rng):
            verdict = judge_line(record, index, role, row)
            rows.append({"game": record.get("game_id") or record["_file"], "role": role,
                         "speaker": row["speaker"], "scope": row.get("scope"), "line": row["text"], **verdict})
    return rows


def summarize(rows):
    """Averages per personality and overall. Unusable judge replies are counted, never guessed."""
    def stats(group):
        scores = [r["score"] for r in group if r["score"] is not None]
        judged = [r for r in group if r["invented"] is not None]
        return {"lines": len(group),
                "in_character_avg": round(sum(scores) / len(scores), 2) if scores else None,
                "in_character_4_or_5": round(sum(s >= 4 for s in scores) / len(scores), 3) if scores else None,
                "invented_rate": round(sum(r["invented"] for r in judged) / len(judged), 3) if judged else None,
                "unusable_judge_replies": sum(r["score"] is None for r in group)}
    by_role = {}
    for row in rows:
        by_role.setdefault(row["role"], []).append(row)
    return {"overall": stats(rows),
            "by_personality": {role: stats(group) for role, group in sorted(by_role.items())},
            "flagged_invented": [{k: r[k] for k in ("speaker", "line", "claim")} for r in rows if r["invented"]],
            "lowest_scores": [{k: r[k] for k in ("speaker", "score", "line", "why")}
                              for r in sorted((r for r in rows if r["score"] is not None),
                                              key=lambda r: r["score"])[:5]]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("paths", nargs="+", help="Saved game JSON files or folders (searched recursively).")
    parser.add_argument("--per-role", type=int, default=5, help="Lines sampled per contestant per game.")
    parser.add_argument("--include-fake", action="store_true", help="Also judge fake-mode games (for testing only).")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--output", help="Write the full report (every judged line) to this JSON file.")
    args = parser.parse_args(argv)

    records = load_records(args.paths)
    if not args.include_fake:
        records = [r for r in records if r.get("ai_mode") != "fake"]
    if not records:
        print("No real saved games found. (Fake-mode games are skipped unless --include-fake.)")
        return 1
    rows = judge_games(records, args.per_role, args.seed)
    report = {"games": len(records), **summarize(rows)}
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(json.dumps({**report, "judged_lines": rows}, indent=2, ensure_ascii=False),
                                     encoding="utf-8")
        print(f"Full report saved to {args.output}")
    overall = report["overall"]
    print(f"\nJudged {overall['lines']} lines from {report['games']} game(s).")
    print(f"In character: average {overall['in_character_avg']} / 5, "
          f"{overall['in_character_4_or_5']} of lines scored 4 or 5.")
    print(f"Invented game events: {overall['invented_rate']} of lines.")
    print(f"Unusable judge replies: {overall['unusable_judge_replies']}.")
    for role, s in report["by_personality"].items():
        print(f"  {role:12} avg {s['in_character_avg']}  invented {s['invented_rate']}  ({s['lines']} lines)")
    for flag in report["flagged_invented"][:5]:
        print(f"  FLAGGED {flag['speaker']}: {flag['line']}  -> {flag['claim']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())