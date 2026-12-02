"""llm.py - the one helper everyone uses to talk to the AI.

Usage:
    from llm import ask_ai, ask_ai_json, parse_vote

    reply = ask_ai("You are Charmer on a reality show...", "Introduce yourself.")

FAKE_AI mode: canned replies, no Groq calls, no tokens spent.
    Turn it on with FAKE_AI=1 in .env (or the shell), or llm.FAKE_AI = True in code.
    FAKE_SEED=7 makes fake games repeat exactly (handy when chasing a bug).
    Fake replies follow the format each prompt asks for (VOTE:, RANKING:, JSON
    keys, number of lines), so the whole game runs to a winner without the AI.

Token log: every call (real or fake, retries included) is added to
    logs/token_log.csv, labelled with the function that asked (agent_say,
    host_break_tie, ...). Fake calls are estimated (~4 characters per token).
    In code: llm.print_token_summary() or llm.token_totals().
    TOKEN_LOG=path changes the file; TOKEN_BUDGET=115000 prints a warning once
    the game passes that many tokens.

Reply caps: REPLY_CAPS sets the most output tokens each kind of call may use,
    and dialogue replies are trimmed to whole sentences under REPLY_CHAR_CAP so
    long speeches don't bloat every later prompt. Callers don't need to change.
"""

import csv
import json
import os
import sys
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


# ---------- reply caps ----------

# Most output tokens per kind of call, keyed by the function that called ask_ai.
# gpt-oss counts its hidden thinking in this number too, so a cap that's too low
# gives empty replies (ask_ai retries those, which costs MORE). If the token log
# shows lots of empty-reply retries for a kind, raise its cap.
REPLY_CAPS = {
    # one spoken line
    "agent_say": 400,
    "agent_pair_pitch": 400,
    "host_say": 500,
    "host_react": 500,
    # longer free text
    "agent_intro": 600,
    "agent_speak": 600,
    "agent_confess": 700,
    "agent_write_notes": 500,
    # votes: one sentence of reasoning + VOTE:/RANKING:
    "agent_vote": 600,
    "agent_jury_vote": 600,
    # JSON
    "agent_offscreen_convo": 1200,
    "agent_reflect": 600,
    "host_break_tie": 700,
    "host_choose_twist": 800,
}
DEFAULT_CAP = 1000  # anything not listed

# Plain dialogue gets trimmed to whole sentences under this many characters.
# Votes and JSON are never trimmed (that would cut off VOTE: or break the JSON).
REPLY_CHAR_CAP = 450
TRIM_KINDS = {"agent_say", "agent_speak", "agent_intro", "agent_pair_pitch",
              "host_say", "host_react"}


def cap_for(kind, max_tokens):
    """The caller's max_tokens, but never above the cap for this kind of call."""
    return min(max_tokens, REPLY_CAPS.get(kind, DEFAULT_CAP))


def trim_reply(text, limit=REPLY_CHAR_CAP):
    """Cut a long reply back to the last full sentence under the limit."""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    if end > limit // 3:
        return cut[:end + 1]
    return cut.rsplit(" ", 1)[0] + "..."


def _caller_kind():
    """Name of the first function outside llm.py in the call stack, e.g. 'agent_say'."""
    frame = sys._getframe(1)
    while frame and frame.f_code.co_filename == __file__:
        frame = frame.f_back
    return frame.f_code.co_name if frame else "unknown"


# ---------- token log ----------

TOKEN_LOG = os.getenv("TOKEN_LOG", os.path.join("logs", "token_log.csv"))
TOKEN_BUDGET = int(os.getenv("TOKEN_BUDGET") or 0)  # 0 = no warning
LOG_COLUMNS = ["time", "kind", "prompt_tokens", "completion_tokens", "total_tokens",
               "seconds", "result", "fake"]

_totals = {}            # kind -> {"calls": n, "prompt": n, "completion": n, "total": n}
_budget_warned = False


def log_tokens(kind, prompt_tokens, completion_tokens, seconds, result, fake=False):
    """Record one call in memory and in the CSV. Never crashes the game."""
    global _budget_warned
    total = prompt_tokens + completion_tokens
    row = _totals.setdefault(kind, {"calls": 0, "prompt": 0, "completion": 0, "total": 0})
    row["calls"] += 1
    row["prompt"] += prompt_tokens
    row["completion"] += completion_tokens
    row["total"] += total

    try:
        folder = os.path.dirname(TOKEN_LOG)
        if folder:
            os.makedirs(folder, exist_ok=True)
        new_file = not os.path.exists(TOKEN_LOG)
        with open(TOKEN_LOG, "a", newline="") as f:
            writer = csv.writer(f)
            if new_file:
                writer.writerow(LOG_COLUMNS)
            writer.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), kind, prompt_tokens,
                             completion_tokens, total, round(seconds, 2), result, int(fake)])
    except OSError as error:
        print(f"[llm] couldn't write token log: {error}")

    if TOKEN_BUDGET and not _budget_warned and grand_total() > TOKEN_BUDGET:
        _budget_warned = True
        print(f"[llm] WARNING: {grand_total():,} tokens used, over TOKEN_BUDGET={TOKEN_BUDGET:,}")


def grand_total():
    return sum(row["total"] for row in _totals.values())


def token_totals():
    """Tokens used since the program started, per kind of call plus a 'TOTAL' row."""
    result = {kind: dict(row) for kind, row in _totals.items()}
    result["TOTAL"] = {key: sum(row[key] for row in _totals.values())
                       for key in ("calls", "prompt", "completion", "total")}
    return result


def print_token_summary():
    """Print a small table of token use, biggest spender first."""
    totals = token_totals()
    overall = totals.pop("TOTAL")
    label = " (estimated, FAKE_AI)" if FAKE_AI else ""
    print(f"\nTokens this session{label}:")
    print(f"  {'kind':<24}{'calls':>6}{'prompt':>10}{'reply':>9}{'total':>10}")
    for kind, row in sorted(totals.items(), key=lambda item: -item[1]["total"]):
        print(f"  {kind:<24}{row['calls']:>6}{row['prompt']:>10,}{row['completion']:>9,}{row['total']:>10,}")
    print(f"  {'TOTAL':<24}{overall['calls']:>6}{overall['prompt']:>10,}"
          f"{overall['completion']:>9,}{overall['total']:>10,}")


def estimate_tokens(text):
    return max(1, len(text) // 4)  # rough rule of thumb for English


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

def ask_ai(instructions, question, max_tokens=1000, kind=None):
    """Send one prompt to the AI and return its text reply.

    Tries up to 4 times, waiting longer each time (2s, 5s, 10s). This covers
    Groq's free-tier rate limits, network hiccups, and empty replies (when the
    model spends all its tokens thinking). If every try fails, returns "..."
    so the game keeps going instead of crashing.

    kind labels the call in the token log and picks its reply cap. Leave it out
    and it's the name of the function that called ask_ai.
    """
    kind = kind or _caller_kind()
    max_tokens = cap_for(kind, max_tokens)

    if FAKE_AI:
        reply = _fake_reply(instructions, question)
        log_tokens(kind, estimate_tokens(instructions + question), estimate_tokens(reply),
                   0, "ok", fake=True)
        return trim_reply(reply) if kind in TRIM_KINDS else reply

    for attempt in range(MAX_TRIES):
        started = time.time()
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
            usage = getattr(response, "usage", None)
            log_tokens(kind,
                       getattr(usage, "prompt_tokens", 0) or 0,
                       getattr(usage, "completion_tokens", 0) or 0,
                       time.time() - started,
                       "ok" if reply else "empty")
            if reply:
                return trim_reply(reply) if kind in TRIM_KINDS else reply
            print(f"[ask_ai] try {attempt + 1}: empty reply ({kind}, cap {max_tokens})")
        except RateLimitError:
            log_tokens(kind, 0, 0, time.time() - started, "rate_limited")
            print(f"[ask_ai] try {attempt + 1}: rate limited")
        except Exception as error:
            log_tokens(kind, 0, 0, time.time() - started, "error")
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


def ask_ai_json(instructions, question, max_tokens=1000, kind=None):
    """Ask for a JSON answer. Retries once if the reply isn't valid JSON.

    Returns a dict, or None if both tries fail (caller decides the fallback).
    """
    kind = kind or _caller_kind()
    instructions += "\nRespond with only a single JSON object, no other text."
    for _ in range(2):
        result = parse_json(ask_ai(instructions, question, max_tokens, kind=kind))
        if result is not None:
            return result
    return None


if __name__ == "__main__":
    # Quick test: python llm.py
    # REMEMBER: We want to give host a personality similar to Caeser Flickerman
    print(ask_ai("You are a dramatic reality TV host.", "Welcome the contestants in one sentence."))
    print_token_summary()