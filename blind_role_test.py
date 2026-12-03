"""
blind_role_test.py - can a judge AI tell who's who from their lines alone?

The headline evaluation number. For each contestant, we collect a few lines they
say in four fixed situations, hide their name, and ask a separate judge call to
guess which personality wrote them. High accuracy = the personalities are distinct.

It runs twice in one go:
    OLD = the original personalities (character depth OFF)
    NEW = with the deeper characters (depth ON)
so we get "role-guess accuracy went from X% to Y%".

Cost: about 7 contestants x 4 situations x 2 versions = 56 line calls,
plus 14 judge calls (a few cents on Claude Haiku).

Run: python blind_role_test.py            (all 7 contestants, 1 trial)
     python blind_role_test.py --trials 2 (more reliable, double the cost)
     python blind_role_test.py --only old (just the "before" number)
Results print at the end and are saved in logs/blind_role_test_<time>.json.
"""
import argparse
import json
import os
import random
from datetime import datetime

import agents
from agents import SHOW_NAMES, agent_say, role_for_name
from llm import ask_ai_json

# What the judge reads about each personality: short, neutral, and NOT the
# prompts themselves (otherwise the judge could match exact wording).
ROLE_SUMMARIES = {
    "Charmer": "Warm and flattering; uses people's names and compliments, reassures everyone, avoids conflict, wants to be liked.",
    "Villain": "Polished and smug; sweet on the surface but condescending, with backhanded compliments and veiled threats; enjoys making others feel small.",
    "Loyalist": "Blunt, earnest and honest; talks about trust, keeping your word and having your partner's back; can't stand liars.",
    "Observer": "Very brief and calm; says little, notices details and contradictions, often answers with one precise question.",
    "Chaos Agent": "Teasing and playful; stirs drama, dangles rumors and secrets, pits people against each other for fun.",
    "Paranoid": "Nervous and suspicious; fires off rapid questions, assumes people are plotting against them, reads into everything.",
    "Strategist": "Cool and analytical; talks about threats, alliances, numbers and the vote like a game plan; keeps their cards close.",
}

# Three fixed situations. {a} and {b} are two OTHER contestants' show names.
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


def judge(lines, cast):
    options = "\n".join(f"- {r}: {ROLE_SUMMARIES[r]}" for r in cast)
    question = (
        "Here are lines one contestant said on a reality show, in four different situations:\n"
        + "\n".join(f'{i + 1}. "{line}"' for i, line in enumerate(lines))
        + "\n\nWhich of these personalities said them?\n" + options
        + "\n\nIn tense moments, almost anyone gets defensive or makes a pointed remark, so don't decide by that. "
        "Decide by the overall VOICE across all the lines: tone, length, and what the speaker focuses on."
        + '\n\nReply as JSON: {"guess": "<one personality name from the list>", "why": "<one short sentence>"}'
    )
    result = ask_ai_json("You are a careful judge of writing style and character.", question, max_tokens=400)
    if not isinstance(result, dict):
        return None, ""
    typed = str(result.get("guess", ""))
    guess = role_for_name(typed, cast)
    if guess is None:  # answers like "The Villain" or "Chaos Agent personality"
        guess = next((r for r in cast if r.lower() in typed.lower()), None)
    return guess, str(result.get("why", ""))


def run(version, cast, trials, rng):
    agents.set_depth(version == "new")
    rows = []
    for t in range(trials):
        order = cast[:]
        rng.shuffle(order)  # so the "other contestants" in each scene vary
        for role in cast:
            scene_cast = [role] + [r for r in order if r != role]
            lines = collect_lines(role, scene_cast)
            guess, why = judge(lines, cast)
            rows.append({"version": version, "trial": t + 1, "role": role, "guess": guess,
                         "correct": guess == role, "lines": lines, "why": why})
            mark = "RIGHT" if guess == role else f"wrong (guessed {guess})"
            print(f"[{version}] {SHOW_NAMES[role]} ({role}): {mark}")
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=1)
    parser.add_argument("--only", choices=["old", "new"])
    parser.add_argument("--quick-cast", action="store_true", help="only the 5 Quick contestants")
    args = parser.parse_args()

    cast = [r for r in agents.PERSONALITIES if r in ROLE_SUMMARIES]
    if args.quick_cast:
        cast = ["Charmer", "Villain", "Loyalist", "Chaos Agent", "Paranoid"]
    rng = random.Random(7)

    versions = [args.only] if args.only else ["old", "new"]
    rows = []
    for version in versions:
        rows += run(version, cast, args.trials, rng)
    agents.set_depth(agents.USE_DEPTH)  # put it back the way the game uses it

    print("\n===== BLIND ROLE TEST =====")
    print(f"{len(cast)} personalities, so a random guess is right {100 / len(cast):.0f}% of the time.")
    for version in versions:
        mine = [r for r in rows if r["version"] == version]
        right = sum(r["correct"] for r in mine)
        print(f"{version.upper()}: {right}/{len(mine)} correct = {100 * right / len(mine):.0f}%")
        missed = [f"{SHOW_NAMES[r['role']]} -> {r['guess']}" for r in mine if not r["correct"]]
        if missed:
            print("   mixed up: " + ", ".join(missed))

    os.makedirs("logs", exist_ok=True)
    path = os.path.join("logs", f"blind_role_test_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2, ensure_ascii=False)
    print(f"\nAll lines and the judge's reasons are saved in {path}")


if __name__ == "__main__":
    main()