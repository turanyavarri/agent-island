"""CAESAR'S REASONS (Julia's call): after the show, Caesar explains each call he made, for the
reveal's "Caesar's reasons" page.

His calls: the pairs (and whose partner wishes he granted), immunity, his secret predictions of
who would go home, which juror spoke for each jury pair, and tie-breaks. For each one he gets ONLY
what he knew when he made it (the interviews and wishes for the pairs, the public conversation up
to that moment for immunity and predictions, a jury pair's own chat for its spokesperson), so his
explanation can't lean on hindsight. A tie-break reason he already said on air is used as is.

Live games: written when the game ends (round_flow.finish, through the "explain_calls" service).
Games recorded before this existed: run explain_caesar.py on the saved file, with live AI.
Every row says it was written after the show; the reveal page says so too.
"""
import re

HUMAN = "You"
NO_REASON = "Caesar is keeping this one to himself."
# Never: secret roles, personality types, or the human question.
BANNED = re.compile(r"\b(human|robot|bot|ai|archetype|personality type|secret role)\b", re.I)


def _names(state):
    try:
        import agents
        base = dict(agents.SHOW_NAMES)
    except Exception:
        base = {}
    base.update(state.get("show_names") or {})
    return base


def _pair_text(pair, names):
    return " & ".join(names.get(p, p) for p in pair)


def _upto(transcript, line):
    """The public conversation before `line` (a Caesar line, matched by its words)."""
    for i, said in enumerate(transcript):
        if line and said.endswith(line):
            return transcript[:i]
    return None


def _round_start(state, transcript, round_number):
    """The public conversation before round `round_number`'s Island Time began."""
    if round_number <= 1:  # through Caesar's pairing announcement
        said = state.get("pairing_announcement") or ""
        at = next((i for i, line in enumerate(transcript) if said and line.endswith(said)), None)
        return transcript[:at + 1] if at is not None else transcript[:]
    gone = [i for i, line in enumerate(transcript) if line.startswith("Game: ELIMINATED")]
    end = gone[round_number - 2] + 1 if len(gone) >= round_number - 1 else len(transcript)
    return transcript[:end]


def calls(state):
    """Every call Caesar made in this game, each with what he knew when he made it."""
    names = _names(state)
    transcript = state.get("transcript") or []
    history = state.get("round_history") or []
    found = []

    first_pairs = (history[0].get("pairs") if history else None) or state.get("pairs") or []
    if first_pairs:
        wishes = [w for w in state.get("partner_wishes") or [] if w.get("wish")]
        granted = [f"{names.get(w['wisher'], w['wisher'])} wanted {names.get(w['wish'], w['wish'])}"
                   + (" (granted)" if w.get("granted") else " (not granted)") for w in wishes]
        known = [line for lines in (state.get("interview_log") or {}).values() for line in lines]
        known += ["PRIVATE PARTNER WISHES (only you saw these): " + "; ".join(granted)] if granted else []
        decision = "The pairs: " + "; ".join(_pair_text(p, names) for p in first_pairs) + "."
        if wishes:  # every wish is on the Partner wishes page; he sees them all in `known`
            decision += f" He granted {sum(1 for w in wishes if w.get('granted'))} of {len(wishes)} partner wishes."
        found.append({"moment": "pairing", "round": 1, "decision": decision, "known": known,
                      "why": "You chose these pairs yourself. Why did you put each of them together"
                             + (", and grant the wishes you did?" if wishes else "?")})

    rankings = state.get("caesar_rankings") or {}
    trace_lines = {t.get("moment"): t.get("line") for t in state.get("caesar_trace") or [] if t.get("moment") == "immunity"}
    for row in state.get("_host_predictions") or []:
        number, pairs = row.get("round"), row.get("pairs") or []
        if not pairs or row.get("pair_number") is None or row["pair_number"] >= len(pairs):
            continue
        bet = _pair_text(pairs[row["pair_number"]], names)
        ranked = rankings.get(str(number))
        past = next((h for h in history if h.get("round") == number), {})
        immune = [pairs[i] for i in past.get("immune_pairs") or [] if isinstance(i, int) and i < len(pairs)]
        if ranked and immune:
            order = [_pair_text(pairs[i], names) for i in ranked.get("ranking", []) if i < len(pairs)]
            decision = (f"Immunity to {_pair_text(immune[0], names)}, a secret bet that {bet} would go home"
                        + (f", and the pairs ranked most at risk first: {', '.join(order)}." if order else "."))
            known = _upto(transcript, trace_lines.get("immunity")) or _round_start(state, transcript, number)
            found.append({"moment": "immunity", "round": number, "decision": decision, "known": known,
                          "why": f"Why did you give {_pair_text(immune[0], names)} immunity, and why did you secretly "
                                 f"bet on {bet} going home? The bet was private: you never said it on air."})
        else:
            found.append({"moment": "prediction", "round": number,
                          "decision": f"A secret bet that {bet} would go home in round {number}.",
                          "known": _round_start(state, transcript, number),
                          "why": f"Before round {number}'s Island Time you privately bet that {bet} would go home. "
                                 "You never said it on air: it's in your secret notes, so nothing above mentions it. "
                                 "From what you had seen of them, why did you expect them to go?"})

    for row in state.get("jury_spokespeople") or []:
        pair = row.get("pair") or []
        chat = next((c for c in state.get("pair_chats") or [] if c.get("kind") == "jury_pair"
                     and set(c.get("people") or []) == set(pair)), {})
        chosen = names.get(row["person"], row["person"])
        other = next((names.get(p, p) for p in pair if p != row["person"]), "their partner")
        found.append({"moment": "spokesperson", "round": state.get("round"),
                      "decision": f"{chosen} spoke for {_pair_text(pair, names)} on the jury.",
                      "known": list(chat.get("lines") or []),
                      "why": f"After hearing this jury pair's private chat, you picked {chosen}, not {other}, to speak "
                             f"for their pair in the jury debate. Why {chosen}? Explain your pick, not how they voted."})

    for t in state.get("caesar_trace") or []:
        if t.get("moment") != "tie-break" or not t.get("line") or t.get("fallback"):
            continue
        at = next((i for i, said in enumerate(transcript) if said.endswith(t["line"])), None)
        after = next((said for said in transcript[at + 1:] if said.startswith("Game:")), "") if at is not None else ""
        kind = "who went home" if "ELIMINATED" in after else "the jury's winner"
        found.append({"moment": "tie-break", "round": None, "decision": f"A tie on {kind}, broken by Caesar.",
                      "reason": t["line"], "on_air": True})
    return found


def _ask_reason(call, ask):
    question = (
        "THE SHOW IS OVER. Looking back, explain one call you made, using ONLY what you knew at the time, "
        "below. No hindsight: nothing that happened after this call.\n\nWHAT YOU KNEW THEN:\n"
        + ("\n".join(call["known"]) or "(nothing yet)")
        + f"\n\nYOUR CALL: {call['decision']}\n" + call.get("why", "Why did you make it?") + "\n\n"
        "This call really happened: you made it. Never say it didn't, and never refuse to explain it. "
        "In 2-3 sentences (under 80 words), in your own voice, tell the audience why. Be specific: point to what people "
        "actually said above, and never describe a moment that isn't there. Never mention personality "
        "types, secret roles, or whether anyone is human or an AI. "
        'Reply as JSON: {"reason": "<what you say>"}'
    )
    result = ask(question)
    reason = result.get("reason") if isinstance(result, dict) else None
    if not isinstance(reason, str) or not reason.strip():
        return None, "no usable reply"
    reason = " ".join(reason.split()).strip().strip('"')
    if len(reason.split()) > 130:
        return None, f"too long ({len(reason.split())} words)"
    if BANNED.search(reason):
        return None, f"mentioned \"{BANNED.search(reason).group(0)}\""
    return reason, None


def explain(state, ask=None):
    """Caesar's reason for each of his calls: [{moment, round, decision, reason, on_air?}].
    ask(question) -> parsed JSON; by default Caesar himself (live AI, or canned in fake mode)."""
    if ask is None:
        import llm
        import host
        if getattr(llm, "FAKE_AI", False):
            ask = lambda question: {"reason": "I went with what I'd seen and heard so far, and I'd make the same call again."}
        else:
            ask = lambda question: llm.ask_ai_json(host.HOST_PERSONALITY, question, max_tokens=1200)
    rows = []
    for call in calls(state):
        reason, problems = (call["reason"], []) if call.get("on_air") else (None, [])
        for _ in range(0 if call.get("on_air") else 2):  # a rejected reply gets one more try
            try:
                reason, problem = _ask_reason(call, ask)
            except Exception as error:
                reason, problem = None, f"error: {error}"
            if reason:
                break
            problems.append(problem)
        row = {"moment": call["moment"], "round": call["round"], "decision": call["decision"],
               "reason": reason or NO_REASON, "on_air": bool(call.get("on_air"))}
        if problems and not reason:
            row["_problems"] = problems  # for explain_caesar.py's printout; never saved or shown
        rows.append(row)
    return rows
