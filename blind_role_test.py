"""
blind_role_test.py - can a judge AI tell who's who from their lines alone?

The headline evaluation number. For each contestant, we collect a few lines they
say in four fixed situations, hide their name, and ask a separate judge call to
guess which personality wrote them. High accuracy = the personalities are distinct.

It runs a "ladder" of versions in one go, adding one piece at a time:
    original   = the original personalities
    +everyday  = + the everyday paragraphs (and Taylor's rewrite)
    +fields    = + the depth fields (past, drive, fear, hunch, line, contradiction)
    full       = + the shared depth guidelines (= what the game uses)
so we can see exactly which piece helps or hurts.

Cost with --trials 2: 7 contestants x 4 situations x 4 versions x 2 = 224 line calls
plus 56 judge calls (roughly 10 cents on Claude Haiku, about 10 minutes).

Run: python blind_role_test.py --trials 2                 (quick check while developing)
     python blind_role_test.py --trials 5                 (for the numbers you report)
     python blind_role_test.py --trials 2 --resume logs/<file>.json   (finish a stuck run)
     python blind_role_test.py --versions original,full  (just before vs. after)
Results print at the end and are saved in logs/blind_role_test_<time>.json.
"""
import argparse
import json
import os
import random
from datetime import datetime

import agents
from agents import SHOW_NAMES, agent_say, role_for_name
import llm
from llm import ask_ai_json


def use_time_limit(seconds=60):
    """Give each AI call a time limit, so one stalled request can't freeze the test
    for 10 minutes (the Claude library's default). Only affects this test."""
    if llm.AI_PROVIDER == "anthropic" and not llm.FAKE_AI:
        from anthropic import Anthropic
        llm._client = Anthropic(timeout=seconds, max_retries=2)

# What the judge reads about each personality: short, neutral, and NOT the
# prompts themselves (otherwise the judge could match exact wording).
# Note: the judge is the same AI model that writes the lines (through llm.py).
# It never sees the prompts, so it's blind, but it isn't an independent model.
ROLE_SUMMARIES = {
        "Charmer": "Warm and sociable; wants everyone to like them, keeps things friendly, avoids conflict and reassures people.",
    "Villain": "Polished and smug; sweet on the surface but condescending, with backhanded compliments and veiled threats; enjoys making others feel small.",
    "Loyalist": "Blunt, earnest and honest; talks about trust, keeping your word and having your partner's back; can't stand liars.",
    "Observer": "Very brief and calm; says little, notices details and contradictions, often answers with one precise question.",
    "Chaos Agent": "Teasing and playful; stirs drama, dangles rumors and secrets, pits people against each other for fun.",
    "Paranoid": "Nervous and suspicious; fires off rapid questions, assumes people are plotting against them, reads into everything.",
    "Strategist": "Prioritizes planning, competitive advantage, logical reasoning and anticipating outcomes; judges relationships and decisions by their effect on winning.",
}

# Four fixed situations. {a} and {b} are two OTHER contestants' show names.
SITUATIONS = [
    ("Fire Pit, open question", "Fire Pit",
     ["{a}: Okay, real talk. Who here already has a secret deal?",
      "{b}: Nobody, I hope. We literally just got here."]),
    ("Private 1-on-1, asked about the vote", "Beach",
     ["{a}: So... who are you actually planning to vote for tonight?"]),
    ("Fire Pit, accused", "Fire Pit",
     ["{a}: I saw you whispering by the Kitchen earlier. What are you hiding?",
      "{b}: Ooh. Yeah, what was that about?"]),
    ("Fire Pit, small talk", "Fire Pit",
     ["{a}: Okay, who's cooking tonight? I'm starving.",
      "{b}: Not me. I burn toast."]),
]


VERSIONS = {
    "original": dict(everyday=False, fields=False, guidelines=False),
    "+everyday": dict(everyday=True, fields=False, guidelines=False),
    "+fields": dict(everyday=True, fields=True, guidelines=False),
    "full": dict(everyday=True, fields=True, guidelines=True),
}


def collect_lines(role, cast):
    """The role's line in each situation, with its name hidden."""
    others = [r for r in cast if r != role]
    a, b = others[0], others[1]
    lines = []
    for _, room, script in SITUATIONS:
        convo_lines = [t.format(a=SHOW_NAMES[a], b=SHOW_NAMES[b]) for t in script]
        people = [role, a] if room != "Fire Pit" else [role, a, b]
        convo = {"room": room, "people": people, "lines": convo_lines}
        game = {"pairs": [], "opinions": {}, "notes": {}}
        lines.append(agent_say(role, convo, game))
    return lines


def judge(lines, cast, order_rng):
    # Shuffle the list of personalities each time, so the judge can't favor
    # whichever one happens to be listed first. (Seeded, so runs are repeatable.)
    judge_order = cast[:]
    order_rng.shuffle(judge_order)
    options = "\n".join(f"- {r}: {ROLE_SUMMARIES[r]}" for r in judge_order)
    question = (
        "Here are lines one contestant said on a reality show, in four different situations:\n"
        + "\n".join(f'{i + 1}. "{line}"' for i, line in enumerate(lines))
        + "\n\nWhich of these personalities said them?\n" + options
        + "\n\nIn tense moments, almost anyone gets defensive or makes a pointed remark, so don't decide by that. "
        "Decide by the overall VOICE across all the lines: tone, length, and what the speaker focuses on."
        + '\n\nReply as JSON: {"guess": "<one personality name from the list>", "why": "<one short sentence>"}'
    )
    for attempt in range(2):  # the judge sometimes sends back nothing usable; ask again once
        result = ask_ai_json("You are a careful judge of writing style and character.", question, max_tokens=800)
        if not isinstance(result, dict):
            continue
        typed = str(result.get("guess", ""))
        guess = role_for_name(typed, cast)
        if guess is None:  # answers like "The Villain" or "Chaos Agent personality"
            guess = next((r for r in cast if r.lower() in typed.lower()), None)
        if guess:
            return guess, str(result.get("why", "")), judge_order
    return None, "", judge_order


def save(rows, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2, ensure_ascii=False)


def run(version, cast, trials, rng, order_rng, done, path, all_rows):
    agents.set_depth(**VERSIONS[version])
    rows = []
    for t in range(trials):
        order = cast[:]
        rng.shuffle(order)  # so the "other contestants" in each scene vary
        for role in cast:
            if (version, t + 1, role) in done:  # already finished in an earlier, interrupted run
                order_rng.shuffle(cast[:])  # keep the judge's list order in step with a normal run
                continue
            scene_cast = [role] + [r for r in order if r != role]
            lines = collect_lines(role, scene_cast)
            guess, why, judge_order = judge(lines, cast, order_rng)
            rows.append({"version": version, "trial": t + 1, "role": role, "guess": guess,
                         "correct": guess == role, "lines": lines, "why": why,
                         "judge_order": judge_order})
            mark = "RIGHT" if guess == role else ("judge gave no answer" if guess is None else f"wrong (guessed {guess})")
            print(f"[{version}] {SHOW_NAMES[role]} ({role}): {mark}")
            all_rows.append(rows[-1])
            save(all_rows, path)  # saved after every contestant, so a stop never loses the run
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=1)
    parser.add_argument("--versions", default=",".join(VERSIONS),
                        help="comma-separated, from: " + ", ".join(VERSIONS))
    parser.add_argument("--quick-cast", action="store_true", help="only the 5 Quick contestants")
    parser.add_argument("--resume", help="a logs/blind_role_test_...json file from a run that got stuck")
    args = parser.parse_args()

    cast = [r for r in agents.BASE_PERSONALITIES if r in ROLE_SUMMARIES]
    if args.quick_cast:
        cast = ["Charmer", "Villain", "Loyalist", "Chaos Agent", "Paranoid"]
    versions = [v.strip() for v in args.versions.split(",") if v.strip()]
    unknown = [v for v in versions if v not in VERSIONS]
    if unknown:
        raise SystemExit(f"Unknown version(s): {unknown}. Choose from {list(VERSIONS)}.")
    use_time_limit()

    os.makedirs("logs", exist_ok=True)
    if args.resume:
        path = args.resume
        with open(path, encoding="utf-8") as f:
            rows = json.load(f)
        print(f"Picking up where {path} left off ({len(rows)} already done).")
    else:
        path = os.path.join("logs", f"blind_role_test_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.json")
        rows = []
    done = {(r["version"], r["trial"], r["role"]) for r in rows}
    print(f"Saving as it goes to {path}")
    for version in versions:
        # Same seed for every version, so each version gets the SAME scene partners
        # in each trial (only the personalities change between versions).
        rng = random.Random(7)
        order_rng = random.Random(11)  # the judge's list order, also the same for every version
        run(version, cast, args.trials, rng, order_rng, done, path, rows)
    agents.set_depth(agents.USE_DEPTH)  # put it back the way the game uses it

    print("\n===== BLIND ROLE TEST =====")
    print(f"{len(cast)} personalities, so a random guess is right {100 / len(cast):.0f}% of the time.")
    print("(When the judge gives no answer, that one is left out instead of counted as wrong.)")
    for version in versions:
        mine = [r for r in rows if r["version"] == version]
        judged = [r for r in mine if r["guess"] is not None]
        right = sum(r["correct"] for r in judged)
        skipped = len(mine) - len(judged)
        score = f"{right}/{len(judged)} correct = {100 * right / len(judged):.0f}%" if judged else "no answers"
        print(f"{version:>10}: {score}" + (f"  ({skipped} with no answer)" if skipped else ""))
        mixups = {}
        for r in judged:
            if not r["correct"]:
                key = f"{SHOW_NAMES[r['role']]} taken for {r['guess']}"
                mixups[key] = mixups.get(key, 0) + 1
        if mixups:
            print("            mixed up: " + ", ".join(f"{k} (x{n})" if n > 1 else k for k, n in mixups.items()))

    # Confusion table: rows = who really said it, columns = the judge's guess
    for version in versions:
        mine = [r for r in rows if r["version"] == version and r["guess"] is not None]
        if not mine:
            continue
        print(f"\nWho the judge thought was who ({version}):")
        short = {r: r[:5] for r in cast}
        print("            " + " ".join(f"{short[c]:>5}" for c in cast))
        for real in cast:
            counts = [sum(1 for r in mine if r["role"] == real and r["guess"] == g) for g in cast]
            total = sum(counts)
            accuracy = f"{100 * counts[cast.index(real)] / total:.0f}%" if total else "n/a"
            print(f"{SHOW_NAMES[real]:>11} " + " ".join(f"{n if n else '.':>5}" for n in counts)
                  + f"  | {accuracy} right")

    save(rows, path)
    print(f"\nAll lines and the judge's reasons are saved in {path}")

if __name__ == "__main__":
    main()