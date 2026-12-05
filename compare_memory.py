"""
compare_memory.py - does Caesar's memory (retrieval) make his callbacks better?

Two experiments, both measuring Caesar's public decision lines on:
  - callback rate: lines that reuse 4+ words in a row from something a contestant SAID IN PUBLIC
  - speaker-name attribution PROXY: of those callbacks, how many also mention the name of the
    person who said it (a cheap signal, not verified attribution: naming them isn't proof he
    credited the words to them correctly)
  - checked citations: lines where Caesar cited a note the code confirmed he retrieved (ON only)
  - judge, grounded vs invented: an AI judge reads everything said in public before the line
    (interviews included) and says whether it refers to a real earlier moment, invents one,
    or makes no reference at all. The judge never knows which condition a line came from.

1. MATCHED (the controlled one; use this for the headline result):
       python compare_memory.py --matched games/memory_on --repeats 2
   Takes saved real games and, for every elimination, asks Caesar for the announcement twice
   on IDENTICAL input (same transcript up to that moment, same notebook, same eliminated pair):
   once with retrieval ON and once OFF. Only retrieval changes. Results are paired per scenario.

2. FULL GAMES (exploratory): plays separate Quick games with retrieval ON and OFF.
       python compare_memory.py --games 2
       python compare_memory.py --on games/memory_on --off games/memory_off   # saved games only
   Each game goes its own way (different dialogue, pairs and votes), so this compares whole
   games, not a controlled ablation. Pairing is reported SEPARATELY from eliminations and
   tie-breaks, because the pairing always gets Caesar's notebook directly, with or without
   retrieval, which would blur the difference.

Add --no-judge to skip the judge calls. Decision lines that can't be found in the transcript
are counted as "unmatched" and left out of every measure (never judged against the whole game).
Matched runs alternate which condition goes first, and --output also saves every scenario:
both announcements, the judge's verdicts, the evidence ids retrieved and cited, and fallbacks.

Known limits:
  - The judge's evidence is capped: if more than 220 public lines came before, it sees the first
    80 (the interviews) and the latest 140, so a callback to the middle of a long game can be
    judged without its source. Quick games usually fit whole; the report says how often it was cut.
  - Full-game matching finds Caesar's line by text, so two near-identical announcements could be
    placed at the wrong moment. The matched experiment doesn't depend on that.
  - The matched experiment measures the announcement only: the eliminated pair is already fixed,
    so it says nothing about whether retrieval changes who goes home.

Cost: matched is one Caesar call per elimination per condition per repeat, plus one judge call
each; a Quick game is a few cents. Real API calls: run it on your own machine with your .env.
Limits worth saying out loud: small samples, and the judge is a language model, not a person.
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

STOCK_LINES = [
    "Honestly, I'm just here to meet people and see who I can trust.",
    "I like to keep things friendly, but I notice more than I let on.",
    "What have you heard so far? I want the real version.",
    "I think we should stick together and keep our options open.",
    "Someone here is playing a bigger game than they're letting on.",
]
DECISIONS = {"elimination", "tie-break"}  # the retrieval comparison; pairing is reported apart


def autoplay_input():
    """Answers the terminal game's prompts like a plain, consistent human player.
    Each call starts the stock answers from the top, so every game gets the same human."""
    tries = {}
    stock = itertools.cycle(STOCK_LINES)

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
        return next(stock)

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


def public_contestant_rows(rows):
    """The evidence boundary: what contestants said IN PUBLIC (what Caesar can know)."""
    return [r for r in rows if r.get("scope") == "public" and r.get("speaker") not in ("Caesar", "Game")]


EVIDENCE_LIMIT = 220


def evidence_window(lines, limit=EVIDENCE_LIMIT, keep_start=80):
    """All of it if it fits; otherwise the start (the interviews, the most-recalled moments)
    and the most recent lines. Limitation: in a long game the middle is left out, so a callback
    to a mid-game moment can be judged without its source (reported as evidence_cut)."""
    if len(lines) <= limit:
        return lines
    return lines[:keep_start] + ["(...)"] + lines[-(limit - keep_start):]


def judge_grounding(record, item):
    """Judge: does this Caesar line refer to a real earlier moment, invent one, or make no reference?
    Only ever judged against what came BEFORE the line; unmatched lines are never judged."""
    if item.get("index") is None:
        raise ValueError("unmatched decision line: it can't be placed in time, so it isn't judged")
    rows = (record.get("dialogue_log") or [])[: item["index"]]
    return judge_against(item["line"], [f"{r['speaker']}: {r['text']}" for r in public_contestant_rows(rows)])


def judge_against(line, public):
    from llm import ask_ai_json
    public = evidence_window(public)
    item = {"line": line}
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


def score_line(line, earlier_public, cited, use_judge, public_text=None):
    """One decision line's measures. earlier_public: rows ({"speaker", "text"}) said in public before it."""
    source = callback_source(line, earlier_public)
    verdict = None
    if use_judge:
        verdict = judge_against(line, public_text if public_text is not None
                                else [f"{r['speaker']}: {r['text']}" for r in earlier_public]) or "unusable"
    return {"callback": bool(source),
            "right_person": bool(source) and source["speaker"].lower() in line.lower(),
            "cited": bool(cited), "verdict": verdict,
            "evidence_cut": len(public_text if public_text is not None else earlier_public) > EVIDENCE_LIMIT}


def summarize(scores, games, unmatched=0, use_judge=True):
    share = lambda part, whole: round(part / whole, 3) if whole else None
    lines, callbacks = len(scores), sum(s["callback"] for s in scores)
    verdicts = {k: sum(s["verdict"] == k for s in scores) for k in ("grounded", "invented", "none", "unusable")}
    judged = lines - verdicts["unusable"]
    return {"games": games, "decision_lines": lines, "unmatched_lines": unmatched,
            "callback_rate": share(callbacks, lines),
            "speaker_name_attribution_proxy": share(sum(s["right_person"] for s in scores), callbacks),
            "judge_evidence_cut": sum(s.get("evidence_cut", False) for s in scores),
            "checked_citation_rate": share(sum(s["cited"] for s in scores), lines),
            "judge": ({"grounded": share(verdicts["grounded"], judged), "invented": share(verdicts["invented"], judged),
                       "no_reference": share(verdicts["none"], judged), "unusable_replies": verdicts["unusable"]}
                      if use_judge else None)}


def measure(records, use_judge=True, moments=DECISIONS):
    """Full-game measures for the decision lines of these moments (eliminations and tie-breaks
    by default; pass {"pairing"} for the pairing, which is reported on its own)."""
    scores, unmatched = [], 0
    for record in records:
        rows = record.get("dialogue_log") or []
        for item in decision_lines(record):
            if item["trace"].get("moment") not in moments:
                continue
            if item["index"] is None:
                unmatched += 1  # can't be placed in time: never judged against the whole game
                continue
            cited = item["trace"].get("cited") and not item["trace"].get("fallback")
            scores.append(score_line(item["line"], public_contestant_rows(rows[: item["index"]]), cited, use_judge))
    return summarize(scores, len(records), unmatched, use_judge)


# ---------- the matched experiment: same moment, retrieval ON vs OFF ----------

def elimination_scenarios(record):
    """Every elimination in a saved game as a replayable scenario: the pair, the public transcript
    Caesar had at that moment (everything before his announcement), and his notebook."""
    transcript = record.get("transcript") or []
    names = record.get("show_names") or {}
    out = []
    for past in record.get("round_history") or []:
        pair = past.get("eliminated") or []
        if len(pair) != 2:
            continue
        official = f"Game: ELIMINATED: {names.get(pair[0], pair[0])} & {names.get(pair[1], pair[1])}"
        if official not in transcript:
            continue
        at = transcript.index(official)
        if at == 0 or not transcript[at - 1].startswith("Caesar: "):
            continue  # can't tell where his announcement was: skip rather than guess
        out.append({"pair": tuple(pair), "transcript": transcript[: at - 1],
                    "notebook": record.get("caesar_notebook") or {}, "round": past.get("round")})
    return out


def _rows_from_transcript(lines):
    rows = []
    for line in lines:
        speaker, sep, text = str(line).partition(": ")
        if sep and speaker not in ("Caesar", "Game"):
            rows.append({"speaker": speaker, "text": text})
    return rows


def run_matched(records, repeats=1, use_judge=True, announce=None):
    """For each scenario, Caesar announces it with retrieval ON and OFF on identical input.
    announce(pair, transcript, memory) defaults to the real host function."""
    import caesar_memory
    import host
    announce = announce or host.host_announce_elimination
    scores = {"memory_on": [], "memory_off": []}
    pairs = []  # (on verdict, off verdict) per scenario and repeat, for the paired comparison
    details = []  # every generated announcement, for reading examples afterwards
    scenarios = 0
    turn = 0
    saved_names = dict(host.SHOW_NAMES)
    try:
        for record in records:
            host.SHOW_NAMES.update(record.get("show_names") or {})
            for scenario in elimination_scenarios(record):
                scenarios += 1
                earlier = _rows_from_transcript(scenario["transcript"])
                for repeat in range(repeats):
                    result, detail = {}, {"game": record.get("game_id") or record.get("_file"),
                                          "round": scenario["round"], "pair": list(scenario["pair"]),
                                          "repeat": repeat + 1}
                    order = (("memory_on", True), ("memory_off", False))
                    turn += 1
                    if turn % 2 == 0:
                        order = order[::-1]  # alternate which condition goes first
                    detail["first"] = order[0][0]
                    for label, on in order:
                        caesar_memory.RETRIEVAL_ON = on
                        caesar_memory.reset_traces()
                        line = announce(scenario["pair"], scenario["transcript"][:], memory=scenario["notebook"])
                        traces = caesar_memory.drain_traces()
                        cited = any(t.get("cited") and not t.get("fallback") for t in traces)
                        result[label] = score_line(line, earlier, cited, use_judge)
                        scores[label].append(result[label])
                        detail[label] = {"announcement": line, **result[label],
                                         "retrieved": [i for t in traces for i in t.get("retrieved") or []],
                                         "cited_ids": [i for t in traces for i in t.get("cited") or []],
                                         "fallback": any(t.get("fallback") for t in traces)}
                    details.append(detail)
                    pairs.append((result["memory_on"]["verdict"], result["memory_off"]["verdict"]))
            host.SHOW_NAMES.clear()
            host.SHOW_NAMES.update(saved_names)
    finally:
        caesar_memory.RETRIEVAL_ON = True
        host.SHOW_NAMES.clear()
        host.SHOW_NAMES.update(saved_names)
    report = {label: summarize(rows, len(records), 0, use_judge) for label, rows in scores.items()}
    report["scenarios"] = scenarios
    report["repeats"] = repeats
    if use_judge:
        report["paired"] = paired_counts(pairs)
    report["scenario_details"] = details
    return report


USABLE = ("grounded", "invented", "none")


def paired_counts(pairs):
    """ON vs OFF on the same scenario. A pair where EITHER judge reply was unusable is left out:
    an unusable reply is not evidence that the line was ungrounded."""
    valid = [(on, off) for on, off in pairs if on in USABLE and off in USABLE]
    return {"valid_pairs": len(valid), "excluded_pairs": len(pairs) - len(valid),
            "on_grounded_off_not": sum(on == "grounded" and off != "grounded" for on, off in valid),
            "off_grounded_on_not": sum(off == "grounded" and on != "grounded" for on, off in valid),
            "both_grounded": sum(on == off == "grounded" for on, off in valid),
            "on_invented_off_not": sum(on == "invented" and off != "invented" for on, off in valid),
            "off_invented_on_not": sum(off == "invented" and on != "invented" for on, off in valid)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--games", type=int, default=0, help="Play this many Quick games with memory ON and OFF first.")
    parser.add_argument("--on", default="games/memory_on", help="Folder of games played with memory ON.")
    parser.add_argument("--off", default="games/memory_off", help="Folder of games played with memory OFF.")
    parser.add_argument("--no-judge", action="store_true", help="Skip the AI judge (code checks only).")
    parser.add_argument("--matched", help="Saved real games to replay: each elimination ON and OFF on identical input.")
    parser.add_argument("--repeats", type=int, default=1, help="Matched only: announcements per scenario per condition.")
    parser.add_argument("--output", help="Also write the comparison to this JSON file.")
    args = parser.parse_args(argv)

    from judge_check import load_records
    if args.matched:
        import llm
        if getattr(llm, "FAKE_AI", False):
            raise SystemExit("compare_memory.py needs real AI calls: unset FAKE_AI first.")
        records = [r for r in load_records([args.matched]) if r.get("ai_mode") != "fake"]
        report = run_matched(records, args.repeats, use_judge=not args.no_judge)
        if args.output:
            Path(args.output).parent.mkdir(parents=True, exist_ok=True)
            Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"\nMATCHED: {report['scenarios']} elimination scenarios x {report['repeats']} repeat(s), "
              "identical input, only retrieval changes")
        print_table(report, ("memory_on", "memory_off"), not args.no_judge)
        if report.get("paired"):
            print("Paired (pairs with an unusable judge reply left out):",
                  ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in report["paired"].items()))
        if args.output:
            print(f"Every announcement and verdict is in {args.output} under scenario_details.")
        return 0
    if args.games:
        play_games(args.games, True, Path(args.on))
        play_games(args.games, False, Path(args.off))
    report = {}
    for label, folder in (("memory_on", args.on), ("memory_off", args.off)):
        records = [r for r in load_records([folder]) if r.get("ai_mode") != "fake"] if Path(folder).exists() else []
        report[label] = measure(records, use_judge=not args.no_judge)
        report[label + "_pairing"] = measure(records, use_judge=not args.no_judge, moments={"pairing"})
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("\nFULL GAMES (exploratory: separate games, so not a controlled comparison)")
    print("Eliminations and tie-breaks:")
    print_table(report, ("memory_on", "memory_off"), not args.no_judge)
    print("Pairing (gets the notebook either way, so reported apart):")
    print_table(report, ("memory_on_pairing", "memory_off_pairing"), not args.no_judge)
    return 0


def print_table(report, labels, judged):
    on_label, off_label = labels
    print("                                  memory ON     memory OFF")
    for key, label in (("games", "games"), ("decision_lines", "Caesar decision lines"),
                       ("unmatched_lines", "unmatched (left out)"),
                       ("callback_rate", "callback rate"),
                       ("speaker_name_attribution_proxy", "  ...also naming the speaker (proxy)"),
                       ("checked_citation_rate", "checked citations"),
                       ("judge_evidence_cut", "judge evidence cut (long game)")):
        print(f"{label:34}{str(report[on_label][key]):14}{report[off_label][key]}")
    if judged:
        for key in ("grounded", "invented", "no_reference", "unusable_replies"):
            on, off = (report[m]["judge"][key] for m in labels)
            print(f"{'judge: ' + key:34}{str(on):14}{off}")


if __name__ == "__main__":
    sys.exit(main())