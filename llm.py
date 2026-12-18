"""llm.py - the one helper everyone uses to talk to the AI.

Usage:
    from llm import ask_ai, ask_ai_json, parse_vote

    reply = ask_ai("You are Charmer on a reality show...", "Introduce yourself.")

FAKE_AI mode: canned replies, no AI calls, no tokens spent.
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

Provider switch: Claude (Haiku 5.5) by default, which needs ANTHROPIC_API_KEY
    in .env. To use something else, add to your .env:
    ANTHROPIC_MODEL=claude-sonnet-5-5           try a different Claude model
    AI_PROVIDER=groq + GROQ_API_KEY=...         use Groq instead
    AI_PROVIDER=mistral + MISTRAL_API_KEY=...   use Mistral instead
    GROQ_MODEL=openai/gpt-oss-120b              try a different Groq model
    MISTRAL_MODEL=mistral-small-latest          try a different Mistral model
    Nobody else's code changes: everything goes through ask_ai.

Rate limits: when the provider says "slow down", ask_ai waits as long as it
    asks (up to a minute) instead of giving up, so the game slows down rather
    than characters saying "...".
"""

import csv
import json
import os
import sys
import random
import re
import time

from dotenv import load_dotenv

load_dotenv()  # reads the API keys, AI_PROVIDER, FAKE_AI, FAKE_SEED from .env

AI_PROVIDER = os.getenv("AI_PROVIDER", "anthropic").strip().lower()  # the team uses Claude
if AI_PROVIDER not in ("groq", "mistral", "anthropic"):
    raise ValueError(f"AI_PROVIDER must be 'groq', 'mistral' or 'anthropic', not {AI_PROVIDER!r}")

# Model lists: https://console.groq.com/docs/models and https://docs.mistral.ai/getting-started/models/
DEFAULT_MODELS = {
    "groq": "openai/gpt-oss-20b",
    "mistral": "mistral-small-latest",
    "anthropic": "claude-haiku-5-5",  # cheapest Claude; try claude-sonnet-5-5 for the final recordings
}
MODEL = os.getenv(f"{AI_PROVIDER.upper()}_MODEL") or DEFAULT_MODELS[AI_PROVIDER]

FAKE_AI = os.getenv("FAKE_AI", "").strip().lower() in ("1", "true", "yes", "on") \
    or os.getenv("AGENT_ISLAND_PREVIEW") == "1"  # the public preview never makes paid calls
_fake_rng = random.Random(os.getenv("FAKE_SEED") or None)

_client = None  # made on first real call, so FAKE_AI works without an API key


class SetupError(RuntimeError):
    """A problem on this computer (missing package, missing or wrong key) that
    retrying can't fix, so ask_ai stops the game with a clear message instead."""


PACKAGES = {"anthropic": "anthropic", "groq": "groq", "mistral": "mistralai"}
KEY_NAMES = {"anthropic": "ANTHROPIC_API_KEY", "groq": "GROQ_API_KEY", "mistral": "MISTRAL_API_KEY"}


def has_key():
    """True when the chosen provider's API key is set (the public preview has none)."""
    return bool(os.getenv(KEY_NAMES[AI_PROVIDER], "").strip())


def _setup_hint():
    if AI_PROVIDER == "anthropic":
        return ""
    return (f" (AI_PROVIDER is set to '{AI_PROVIDER}' in your .env or terminal. "
            "Remove that line to use the team's default, Claude.)")


def get_client():
    """The provider's client, made once."""
    global _client
    if _client is None:
        if not os.getenv(KEY_NAMES[AI_PROVIDER]):
            raise SetupError(f"Add {KEY_NAMES[AI_PROVIDER]}=... to your .env file.{_setup_hint()}")
        try:
            _client = _make_client()
        except ImportError:
            raise SetupError(f"The '{PACKAGES[AI_PROVIDER]}' package isn't installed. "
                             f"Run: pip install -r requirements.txt{_setup_hint()}") from None
    return _client


def _make_client():
    if AI_PROVIDER == "anthropic":
        from anthropic import Anthropic
        return Anthropic(timeout=CALL_TIMEOUT, max_retries=0)  # reads ANTHROPIC_API_KEY
    if AI_PROVIDER == "mistral":
        try:
            from mistralai.client import Mistral  # mistralai 2.x and 3.x
        except ImportError:
            from mistralai import Mistral  # mistralai 1.x
        return Mistral(api_key=os.getenv("MISTRAL_API_KEY"), timeout_ms=CALL_TIMEOUT * 1000)
    from groq import Groq
    return Groq(timeout=CALL_TIMEOUT, max_retries=0)  # reads GROQ_API_KEY


def _call(instructions, question, max_tokens):
    """One request to the provider.
    Returns (reply, prompt_tokens, completion_tokens, hit_cap). hit_cap is True when the
    provider stopped because the reply reached max_tokens, i.e. it may end mid-word."""
    messages = [
        {"role": "system", "content": instructions},
        {"role": "user", "content": question},
    ]
    if AI_PROVIDER == "anthropic":
        response = get_client().messages.create(
            model=MODEL, max_tokens=max_tokens, system=instructions,
            messages=[{"role": "user", "content": question}],
        )
        reply = "".join(getattr(block, "text", "") or "" for block in response.content)
        usage = response.usage
        hit_cap = getattr(response, "stop_reason", None) == "max_tokens"
        return reply.strip(), usage.input_tokens or 0, usage.output_tokens or 0, hit_cap
    if AI_PROVIDER == "mistral":
        response = get_client().chat.complete(
            model=MODEL, messages=messages, max_tokens=max_tokens,
        )
    else:
        response = get_client().chat.completions.create(
            model=MODEL,
            messages=messages,
            max_completion_tokens=max_tokens,  # includes gpt-oss's thinking, so keep it roomy
            reasoning_effort="low",            # faster replies; plenty for game dialogue
        )
    reply = (response.choices[0].message.content or "")
    if not isinstance(reply, str):  # Mistral can return a list of content chunks
        reply = "".join(getattr(chunk, "text", "") or "" for chunk in reply)
    usage = getattr(response, "usage", None)
    finish = str(getattr(response.choices[0], "finish_reason", "") or "").lower()
    return (reply.strip(),
            getattr(usage, "prompt_tokens", 0) or 0,
            getattr(usage, "completion_tokens", 0) or 0,
            "length" in finish)  # Groq "length", Mistral "length" / FinishReason.LENGTH


def _rate_limit_wait(error):
    """Seconds to wait if this error means 'too many requests', else None."""
    status = getattr(error, "status_code", None)
    if status is None:
        status = getattr(getattr(error, "response", None), "status_code", None)
    if status != 429:
        return None
    headers = getattr(error, "headers", None) or getattr(getattr(error, "response", None), "headers", None) or {}
    try:
        return float(headers.get("retry-after"))
    except (TypeError, ValueError):
        return 0.0  # rate limited, but no hint: use our own wait


# A stuck AI call gives up after CALL_TIMEOUT seconds and ask_ai tries again.
# The SDKs' own retries are off (max_retries=0) because ask_ai already retries
# MAX_TRIES times; with both on, one stuck call could freeze the game ~12 minutes.
CALL_TIMEOUT = 60

MAX_TRIES = 4
EMPTY_REPLY_MAX = 3200            # an empty reply retries with double the cap, up to this
WAIT_SECONDS = [2, 5, 10]         # how long to wait before try 2, 3 and 4
RATE_LIMIT_WAITS = [10, 20, 40]   # waits after a rate limit when the provider gives no hint
MAX_WAIT = 60                     # never wait longer than this at once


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


# Replies that must stay whole: cutting them back to a sentence would lose the answer.
STRUCTURED_TAGS = ("VOTE:", "RANKING:", "HUMAN:")


def last_full_sentence(text):
    """Everything up to the last complete sentence, or "" if there isn't one.
    Used when a reply hit the token cap and stopped mid-word ("...and I can fe")."""
    ends = list(re.finditer(r"[.!?][\"'”’)\]]*(?=\s|$)", text))
    if not ends or ends[-1].end() < 12:
        return ""
    return text[:ends[-1].end()].strip()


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
    label = " (estimated, FAKE_AI)" if FAKE_AI else f" ({AI_PROVIDER}: {MODEL})"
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


# THE ISLAND'S READ in fake mode: a contestant's take on the player right after a chat.
FAKE_READS = [
    "Talks a big game. Let's see if any of it holds.",
    "Sweet, sure, but that was a lot of promises for one chat.",
    "Honestly? Kind of refreshing. Didn't dodge a single question.",
    "Came in hot. I like it, but I'm keeping an eye out.",
    "Smooth. Maybe a little too smooth.",
]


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

        if '"read"' in q and '"change"' in q:  # agent_read_on_player
            return json.dumps({"read": rng.choice(FAKE_READS), "change": rng.choice([-1, 0, 0, 1])})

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

def ask_ai(instructions, question, max_tokens=1000, kind=None, _json=False):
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

    if FAKE_AI or os.getenv("AGENT_ISLAND_PREVIEW") == "1":  # checked at every call: a preview never pays
        reply = _fake_reply(instructions, question)
        log_tokens(kind, estimate_tokens(instructions + question), estimate_tokens(reply),
                   0, "ok", fake=True)
        return trim_reply(reply) if kind in TRIM_KINDS else reply

    for attempt in range(MAX_TRIES):
        started = time.time()
        wait = WAIT_SECONDS[min(attempt, len(WAIT_SECONDS) - 1)]
        try:
            reply, prompt_tokens, completion_tokens, hit_cap = _call(instructions, question, max_tokens)
            log_tokens(kind, prompt_tokens, completion_tokens, time.time() - started,
                       "cut" if (reply and hit_cap) else ("ok" if reply else "empty"))
            if reply and hit_cap:
                # The reply ran into the token cap, so it may end mid-word.
                structured = _json or any(tag in question for tag in STRUCTURED_TAGS)
                whole = "" if structured else last_full_sentence(reply)
                last_try = attempt == MAX_TRIES - 1 or max_tokens >= EMPTY_REPLY_MAX
                if whole and (attempt >= 1 or last_try):  # first cut: retry with more room; second: keep what's whole
                    print(f"[ask_ai] reply hit the cap ({kind}, cap {max_tokens}): kept it up to the last full sentence")
                    return trim_reply(whole) if kind in TRIM_KINDS else whole
                if not last_try:
                    bigger = min(max_tokens * 2, EMPTY_REPLY_MAX)
                    print(f"[ask_ai] try {attempt + 1}: reply hit the cap ({kind}, cap {max_tokens}), retrying with {bigger}")
                    max_tokens, wait = bigger, 0
                    continue
                if not structured:  # nothing whole to keep: end at the last full word
                    reply = reply.rsplit(" ", 1)[0].rstrip(",;:-") + "..."
            if reply:
                return trim_reply(reply) if kind in TRIM_KINDS else reply
            # Empty usually means a thinking model (gpt-oss) used the whole cap on
            # thinking. Retrying with the same cap fails again, so give it more room.
            bigger = min(max_tokens * 2, EMPTY_REPLY_MAX)
            print(f"[ask_ai] try {attempt + 1}: empty reply ({kind}, cap {max_tokens}), retrying with {bigger}")
            max_tokens, wait = bigger, 0
        except SetupError:
            raise  # missing package or key: retrying won't help, so stop with the message
        except Exception as error:
            status = getattr(error, "status_code", None) or getattr(getattr(error, "response", None), "status_code", None)
            if status in (401, 403):
                raise SetupError(f"Your {KEY_NAMES[AI_PROVIDER]} was rejected. Check it in your .env file "
                                 f"(no quotes or spaces).{_setup_hint()}") from None
            asked = _rate_limit_wait(error)
            if asked is not None:
                fallback = RATE_LIMIT_WAITS[min(attempt, len(RATE_LIMIT_WAITS) - 1)]
                wait = min((asked + 1) if asked > 0 else fallback, MAX_WAIT)
                log_tokens(kind, 0, 0, time.time() - started, "rate_limited")
                print(f"[ask_ai] try {attempt + 1}: rate limited, waiting {wait:.0f}s")
            else:
                log_tokens(kind, 0, 0, time.time() - started, "error")
                print(f"[ask_ai] try {attempt + 1} failed: {error}")

        if attempt < MAX_TRIES - 1:
            time.sleep(wait)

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
        result = parse_json(ask_ai(instructions, question, max_tokens, kind=kind, _json=True))
        if result is not None:
            return result
    return None


if __name__ == "__main__":
    # Quick test: python llm.py
    # REMEMBER: We want to give host a personality similar to Caeser Flickerman
    print(ask_ai("You are a dramatic reality TV host.", "Welcome the contestants in one sentence."))
    print_token_summary()