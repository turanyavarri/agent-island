"""
compare_memory.py - does Caesar's memory (retrieval) make his callbacks better?

Plays Quick games twice over, with Caesar's retrieval ON and OFF, then compares his
public decision lines (the pairing, eliminations and tie-breaks) on:
  - callback rate: lines that reuse 4+ words in a row from something a contestant really said
  - right person: of those callbacks, how many name the person who actually said it
  - checked citations: lines where Caesar cited a note the code confirmed he retrieved (ON only)
  - judge, grounded vs invented: an AI judge reads what had happened so far and says whether
    the line refers to a real earlier moment, invents one, or makes no reference at all

The human is played automatically with plain stock answers, so every game is comparable.

Run:
    python compare_memory.py --games 2                   # plays 2 games ON and 2 OFF, then compares
    python compare_memory.py --on games/memory_on --off games/memory_off   # compare saved games only
    add --no-judge to skip the judge calls

Cost: each Quick game is a few cents, plus one judge call per Caesar decision line.
Real API calls: run it on your own machine with your .env, never in fake mode.
"""

import argparse
import builtins
import contextlib
import io
import itertools
import json
import re
import sys
from pathlib import Path

PUBLIC_MOMENTS = {"pairing", "elimination", "tie-break"}

STOCK_LINES = itertools.cycle([
    "Honestly, I'm just here to meet people and see who I can trust.",
    "I like to keep things friendly, but I notice more than I let on.",
    "What have you heard so far? I want the real version.",
    "I think we should stick together and keep our options open.",
    "Someone here is playing a bigger game than they're letting on.",
])


def autoplay_input():
    """Answers the terminal game's prompts like a plain, consistent human player."""
    tries = {}

    def answer(prompt=""):
        prompt = str(prompt)
        tries[prompt] = tries.get(prompt, 0) + 1
        if sum(tries.values()) > 3000:
            raise RuntimeError("Autoplay got stuck on: " + prompt)
        n = tries[prompt]
        if "name on the show" in prompt:
            return "Bella" if n == 1 else f"Bella{chr(96 + n)}"[:15]
        if "e.g." in prompt:  # ranked ballot: use the example order, then rotate it
            example = [x.strip() for x in prompt.split("e.g.", 1)[1].rstrip(": ").split(",") if x.strip()]
            return ", ".join(example[n - 1:] + example[:n - 1])
        if "Pick a partner (" in prompt:
            names = [x.strip() for x in prompt.split("(", 1)[1].split(")")[0].split(",")]
            return names[(n - 1) % len(names)]
        if re.search(r"\[1-\d+\]|Vote for a pair|\d", prompt):  # menus and votes: try 1, then 2, ...
            return str((n - 1) % 4 + 1)
        return next(STOCK_LINES)

    return answer


def play_games(count, memory_on, folder, allow_fake=False):
    """Play `count` real Quick games with retrieval on or off; save them under `folder`."""
    import caesar_memory
    import game
    import llm
    if getattr(llm, "FAKE_AI", False) and not allow_fake:
        raise SystemExit("compare_memory.py needs real AI calls: unset FAKE_AI first.")
    caesar_memory.RETRIEVAL_ON = memory_on
    services = game.load_services()
    saver = services["save_game"]
    # The game saves each game in its own folder under games/; keep that, but under `folder`
    services["save_game"] = lambda state, folder=None, _root=Path(folder): saver(
        state, str(_root / Path(folder or "game").name))
    original_input = builtins.input
    try:
        for number in range(1, count + 1):
            builtins.input = autoplay_input()
            print(f"Playing game {number} of {count} with memory {'ON' if memory_on else 'OFF'}...")
            with contextlib.redirect_stdout(io.StringIO()):
                state = game.run_game(services, **game.startup_config("quick"))
            print(f"  finished: {state.get('phase')}")
    finally:
        builtins.input = original_input
        caesar_memory.RETRIEVAL_ON = True


def _words(text):
    return re.findall(r"[a-z0-9']+", str(text).lower())


def callback_source(line, earlier, length=4):
    """The earlier contestant line Caesar reused 4+ words in a row from, or None."""
    said = _words(line)
    runs = {tuple(said[i:i + length]) for i in range(len(said) - length + 1)}
    for row in reversed(earlier):
        words = _words(row["text"])
        if any(tuple(words[i:i + length]) in runs for i in range(len(words) - length + 1)):
            return row
    return None


def decision_lines(record):
    """Caesar's public decision lines, with where they sit in the dialogue log."""
    rows = record.get("dialogue_log") or []
    out = []
    for trace in record.get("caesar_trace") or []:
        if trace.get("moment") not in PUBLIC_MOMENTS or not trace.get("line"):
            continue
        index = next((i for i, r in enumerate(rows)
                      if r.get("speaker") == "Caesar" and trace["line"].strip() in r.get("text", "")), None)
        out.append({"trace": trace, "line": trace["line"], "index": index})
    return out


def judge_grounding(record, item):
    """Judge: does this Caesar line refer to a real earlier moment, invent one, or make no reference?"""
    from llm import ask_ai_json
    rows = (record.get("dialogue_log") or [])[: item["index"] if item["index"] is not None else None]
    public = [f"{r['speaker']}: {r['text']}" for r in rows
              if r.get("scope") == "public" and r.get("speaker") not in ("Caesar", "Game")][-60:]
    question = (
        "WHAT THE CONTESTANTS SAID IN PUBLIC SO FAR:\n" + ("\n".join(public) or "(nothing)")
        + f"\n\nTHE HOST'S LINE:\nCaesar: {item['line']}\n\n"
        "Does the host's line refer back to something a contestant said or did earlier? Answer one of: "
        "\"grounded\" (it refers to something that really appears above), \"invented\" (it refers to "
        "something that doesn't appear above, or gets who said it wrong), or \"none\" (no reference "
        "to anything specific). Reply as JSON: {\"verdict\": \"grounded\", \"why\": \"one short sentence\"}"
    )
    result = ask_ai_json("You are a careful, fair judge of a reality-show transcript.", question, max_tokens=200)
    verdict = result.get("verdict") if isinstance(result, dict) else None
    return verdict if verdict in ("grounded", "invented", "none") else None


def measure(records, use_judge=True):
    lines = callbacks = right_person = cited = 0
    verdicts = {"grounded": 0, "invented": 0, "none": 0, "unusable": 0}
    for record in records:
        rows = record.get("dialogue_log") or []
        for item in decision_lines(record):
            lines += 1
            earlier = [r for r in rows[: item["index"] or 0] if r.get("speaker") not in ("Caesar", "Game")]
            source = callback_source(item["line"], earlier)
            if source:
                callbacks += 1
                right_person += source["speaker"].lower() in item["line"].lower()
            cited += bool(item["trace"].get("cited")) and not item["trace"].get("fallback")
            if use_judge:
                verdicts[judge_grounding(record, item) or "unusable"] += 1
    share = lambda part, whole: round(part / whole, 3) if whole else None
    judged = sum(v for k, v in verdicts.items() if k != "unusable")
    return {"games": len(records), "decision_lines": lines,
            "callback_rate": share(callbacks, lines),
            "callbacks_naming_the_right_person": share(right_person, callbacks),
            "checked_citation_rate": share(cited, lines),
            "judge": ({"grounded": share(verdicts["grounded"], judged), "invented": share(verdicts["invented"], judged),
                       "no_reference": share(verdicts["none"], judged), "unusable_replies": verdicts["unusable"]}
                      if use_judge else None)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--games", type=int, default=0, help="Play this many Quick games with memory ON and OFF first.")
    parser.add_argument("--on", default="games/memory_on", help="Folder of games played with memory ON.")
    parser.add_argument("--off", default="games/memory_off", help="Folder of games played with memory OFF.")
    parser.add_argument("--no-judge", action="store_true", help="Skip the AI judge (code checks only).")
    parser.add_argument("--output", help="Also write the comparison to this JSON file.")
    args = parser.parse_args(argv)

    from judge_check import load_records
    if args.games:
        play_games(args.games, True, Path(args.on))
        play_games(args.games, False, Path(args.off))
    report = {}
    for label, folder in (("memory_on", args.on), ("memory_off", args.off)):
        records = [r for r in load_records([folder]) if r.get("ai_mode") != "fake"] if Path(folder).exists() else []
        report[label] = measure(records, use_judge=not args.no_judge)
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("\n                                  memory ON     memory OFF")
    for key, label in (("games", "games"), ("decision_lines", "Caesar decision lines"),
                       ("callback_rate", "callback rate"), ("callbacks_naming_the_right_person", "  ...naming the right person"),
                       ("checked_citation_rate", "checked citations")):
        print(f"{label:34}{str(report['memory_on'][key]):14}{report['memory_off'][key]}")
    if not args.no_judge:
        for key in ("grounded", "invented", "no_reference", "unusable_replies"):
            on, off = (report[m]["judge"][key] for m in ("memory_on", "memory_off"))
            print(f"{'judge: ' + key:34}{str(on):14}{off}")
    return 0


if __name__ == "__main__":
    sys.exit(main())