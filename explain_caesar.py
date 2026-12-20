"""Add CAESAR'S REASONS to a game recorded before they existed (Julia's two replays), so its
reveal can show why he made each call. Needs live AI (your API key, FAKE_AI off).

    python explain_caesar.py games/<id>/<file>.json          writes the reasons into that file
    python explain_caesar.py <file>.json --out <new>.json    leaves the original alone

Then install it as a replay as usual: python make_replay.py <file>.json
Caesar sees only what he knew when he made each call, and the reveal says the reasons were
written after the show. A game that already has reasons is left as it is (--redo to write them again).
"""
import argparse
import json
import sys
from pathlib import Path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("game", help="a saved game file (JSON)")
    parser.add_argument("--out", help="write here instead of changing the game file")
    parser.add_argument("--redo", action="store_true", help="write the reasons again even if it has them")
    args = parser.parse_args(argv)

    import llm
    if getattr(llm, "FAKE_AI", False):
        print("FAKE_AI is on: Caesar's reasons need live AI. Unset FAKE_AI and set your API key.")
        return 1
    path = Path(args.game)
    state = json.loads(path.read_text(encoding="utf-8"))
    if state.get("caesar_reasons") and not args.redo:
        print(f"{path} already has Caesar's reasons ({len(state['caesar_reasons'])}). Use --redo to write them again.")
        return 0
    import agents
    agents.SHOW_NAMES.update(state.get("show_names") or {})  # this game's names, for his prompts
    import caesar_reasons
    rows = caesar_reasons.explain(state)
    problems = {row["decision"]: row.pop("_problems") for row in rows if "_problems" in row}
    state["caesar_reasons"] = rows
    kept = sum(1 for row in state["caesar_reasons"] if row["reason"] != caesar_reasons.NO_REASON)
    out = Path(args.out) if args.out else path
    out.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    for row in state["caesar_reasons"]:
        print(f"- {row['decision']}\n  Caesar: {row['reason']}")
        if row["decision"] in problems:
            print(f"  (rejected: {'; '.join(problems[row['decision']])})")
        print()
    print(f"Wrote {kept} of {len(state['caesar_reasons'])} reasons to {out}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
