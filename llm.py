"""llm.py - the one helper everyone uses to talk to the AI.

Usage:
    from llm import ask_ai, ask_ai_json, parse_vote

    reply = ask_ai("You are Charmer on a reality show...", "Introduce yourself.")

FAKE_AI mode: canned replies, no Groq calls, no tokens spent.
    Turn it on with FAKE_AI=1 in .env (or the shell), or llm.FAKE_AI = True in code.
    FAKE_SEED=7 makes fake games repeat exactly (handy when chasing a bug).
    Fake replies follow the format each prompt asks for (VOTE:, RANKING:, JSON
    keys, number of lines), so the whole game runs to a winner without the AI.
"""

import json
import os
import random
import re
import time

from groq import Groq, RateLimitError
from dotenv import load_dotenv

load_dotenv()  # reads GROQ_API_KEY (and FAKE_AI, FAKE_SEED) from the .env file

# Check https://console.groq.com/docs/models if this ever stops working
MODEL = "openai/gpt-oss-20b"

FAKE_AI = os.getenv("FAKE_AI", "").strip().lower() in ("1", "true", "yes", "on")
_fake_rng = random.Random(os.getenv("FAKE_SEED") or None)

_client = None  # made on first real call, so FAKE_AI works without an API key


def get_client():
    global _client
    if _client is None:
        _client = Groq()
    return _client


MAX_TRIES = 4
WAIT_SECONDS = [2, 5, 10]  # how long to wait before try 2, 3 and 4


# ---------- FAKE_AI: canned replies ----------

FAKE_LINES = [
    "I'm just here to play an honest game. Mostly honest.",
    "Somebody in this house is lying, and I think we all know who.",
    "My partner and I are solid. Nothing's breaking us up.",
    "I'd watch your back tonight if I were you.",
    "Can we talk later? Just us. I've heard some things.",
    "Honestly? I trust maybe two people here.",
    "That's a bold move. Let's see if it pays off.",
    "I'm not worried. Are you worried? You look worried.",
]


FAKE_HOST_LINES = [
    "Welcome back to Agent Island, darlings! Tonight, nobody is safe.",
    "Oh, the tension! You could cut it with a coconut.",
    "And with that, a pair says goodbye to paradise. Don't cry, the cameras are rolling!",
    "What a twist! I simply could not have scripted it better myself.",
]


def _fake_names_from_pairs(question):
    """Contestant names from lines like 'Pair 0: Charmer & Villain'."""
    names = []
    for a, b in re.findall(r"Pair \d+: (.+?) & (.+)", question):
        names += [a.strip(), b.strip()]
    return names


def _fake_reply(instructions, question):
    """Build a reply in whatever format the prompt asks for."""
    rng = _fake_rng
    q = question

    # --- JSON answers (ask_ai_json adds this line to the instructions) ---
    if "single JSON object" in instructions:
        if '"lines"' in q:  # agent_offscreen_convo
            match = re.search(r"next (\d+) lines", q)
            count = int(match.group(1)) if match else 4
            return json.dumps({"lines": rng.sample(FAKE_LINES, min(count, len(FAKE_LINES)))})

        if '"opinions"' in q:  # agent_reflect
            names = re.findall(r"^- (.+?): [+-]\d+$", q, re.MULTILINE)
            changes = {n: rng.choice([-2, -1, 0, 0, 1, 2]) for n in names}
            return json.dumps({"opinions": changes, "note": "Keep an eye on who's whispering."})

        if '"pair_number"' in q:  # host_break_tie
            tied = [int(n) for n in re.findall(r"^Pair (\d+):", q, re.MULTILINE)]
            pick = rng.choice(tied) if tied else 0
            return json.dumps({"pair_number": pick,
                               "reason": f"Darlings, it has to be Pair {pick}. The drama demands it!"})

        if '"twist"' in q:  # host_choose_twist
            names = _fake_names_from_pairs(q)
            pair_count = len(names) // 2
            twist = rng.choice(["immunity", "none"]) if names else "none"
            return json.dumps({
                "twist": twist,
                "target": rng.choice(names) if twist != "none" else None,
                "prediction": rng.randrange(pair_count) if pair_count else 0,
                "announcement": "Tonight, one lucky contestant is untouchable!",
            })

        return "{}"  # unknown JSON prompt: callers already handle bad JSON

    # --- votes ---
    if "VOTE: <0 or 1>" in q:  # agent_jury_vote
        return f"They earned it. VOTE: {rng.choice([0, 1])}"

    options_match = re.search(r"these pairs: \[([\d,\s]+)\]", q)
    options = [int(n) for n in options_match.group(1).split(",")] if options_match else [0]
    if "RANKING:" in q:
        ranking = rng.sample(options, len(options))
        return "Strategy, plain and simple. RANKING: " + ", ".join(map(str, ranking))
    if "VOTE:" in q:
        return f"Nothing personal. VOTE: {rng.choice(options)}"

    # --- everything else: plain dialogue ---
    if "You are Caesar" in instructions:
        return rng.choice(FAKE_HOST_LINES)
    return rng.choice(FAKE_LINES)


# ---------- the real call ----------

def ask_ai(instructions, question, max_tokens=1000):
    """Send one prompt to the AI and return its text reply.

    Tries up to 4 times, waiting longer each time (2s, 5s, 10s). This covers
    Groq's free-tier rate limits, network hiccups, and empty replies (when the
    model spends all its tokens thinking). If every try fails, returns "..."
    so the game keeps going instead of crashing.
    """
    if FAKE_AI:
        return _fake_reply(instructions, question)

    for attempt in range(MAX_TRIES):
        try:
            response = get_client().chat.completions.create(
                model=MODEL,
                max_completion_tokens=max_tokens,  # includes the model's thinking, so keep it roomy
                reasoning_effort="low",            # faster replies; plenty for game dialogue
                messages=[
                    {"role": "system", "content": instructions},
                    {"role": "user", "content": question},
                ],
            )
            reply = (response.choices[0].message.content or "").strip()
            if reply:
                return reply
            print(f"[ask_ai] try {attempt + 1}: empty reply")
        except RateLimitError:
            print(f"[ask_ai] try {attempt + 1}: rate limited")
        except Exception as error:
            print(f"[ask_ai] try {attempt + 1} failed: {error}")

        if attempt < MAX_TRIES - 1:
            time.sleep(WAIT_SECONDS[attempt])

    print("[ask_ai] gave up after all tries, returning '...'")
    return "..."


def parse_vote(text, valid_options):
    """Find 'VOTE: 2' in an AI reply. Returns the number, or None if missing/invalid."""
    match = re.search(r"VOTE:\s*(\d+)", text, re.IGNORECASE)
    if match and int(match.group(1)) in valid_options:
        return int(match.group(1))
    return None


def parse_json(text):
    """Pull the first {...} block out of an AI reply. Returns a dict, or None."""
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return None
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return None


def ask_ai_json(instructions, question, max_tokens=1000):
    """Ask for a JSON answer. Retries once if the reply isn't valid JSON.

    Returns a dict, or None if both tries fail (caller decides the fallback).
    """
    instructions += "\nRespond with only a single JSON object, no other text."
    for _ in range(2):
        result = parse_json(ask_ai(instructions, question, max_tokens))
        if result is not None:
            return result
    return None


if __name__ == "__main__":
    # Quick test: python llm.py
    # REMEMBER: We want to give host a personality similar to Caeser Flickerman
    print(ask_ai("You are a dramatic reality TV host.", "Welcome the contestants in one sentence."))