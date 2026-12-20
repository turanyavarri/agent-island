"""One shared adapter layer for Julia's functions and Bella's engine.

Both terminal and Streamlit use game.load_services(), which loads island_hooks()
once. Only the engine stores round decisions; no module-level prediction cache
is shared between games. The confirmed rules come from game.startup_config().
"""

from copy import deepcopy

import agents
import caesar_reasons
import host
import human

HEARD_LIMIT = None  # how much of what they heard a reflection or vote sees: all of it (their own memory only)
# The AI's words for the three turns. "leave" is Leave & stay: turning down an invitation and staying put.
ACTION_KINDS = {"listen": "stay", "stay": "stay", "start": "start", "leave": "stay", "move": "move"}


def own(view, key, actor, default):
    """Copy only this actor's private information."""
    return deepcopy(view.get(key, {}).get(actor, default))


def role_from_label(label, people):
    matches = [person for person in people
               if agents.SHOW_NAMES.get(person, person).lower() == label.strip().lower()]
    return matches[0] if len(matches) == 1 else None


def other_person(convo, speaker):
    return next(p for p in convo["people"] if p != speaker)


def decode_island_action(raw):
    if not isinstance(raw, dict) or raw.get("action") not in ACTION_KINDS:
        raise ValueError("Unsupported action: a turn is stay, move or start a private chat.")
    kind = ACTION_KINDS[raw["action"]]
    if kind == "move":
        return {"kind": "move", "room": raw.get("to")}
    if kind == "start":
        return {"kind": "start", "target": raw.get("with")}
    return {"kind": "stay", "leave": True} if raw["action"] == "leave" else {"kind": "stay"}


def island_action(actor, view):
    raw = agents.choose_action(actor, deepcopy(view))
    action = decode_island_action(raw)
    options = view["action_options"]
    kind = action["kind"]
    if kind == "move":
        allowed = action["room"] in options.get("move_to", [])
    elif kind == "start":
        allowed = action["target"] in options.get("start_with", [])
    elif action.get("leave"):
        allowed = options.get("leave", False)
    else:
        allowed = options.get("stay", False)
    if not allowed:
        raise ValueError("The proposed action is not in the engine's legal menu.")
    return raw


def island_line(actor, convo, view):
    """One speaking opportunity: words, or "PASS" to stay quiet, or "END" to walk out of a private chat."""
    return agents.agent_say(actor, deepcopy(convo), deepcopy(view), may_pass=True)


def island_answer(actor, convo, view):
    """Someone invited this contestant after their turn: yes or no, in character."""
    return agents.agent_answer_invite(actor, deepcopy(convo), deepcopy(view))


def island_offscreen(convo, view):
    """A conversation the player can't hear, written in one AI call: one entry per remaining speaking
    opportunity, in order. Each entry's text is the words, None (they passed) or "END" (walked out).
    A batch that comes back short or unusable is filled one opportunity at a time."""
    people = convo["people"]
    if "slots" in convo:
        order = convo["slots"][convo.get("slot_index", 0):]
    else:  # an older caller without the engine's speaking order: strict back and forth
        needed = convo.get("lines_left")
        if type(needed) is not int or not 1 <= needed <= 4 or len(people) != 2:
            raise ValueError("A hidden one-to-one needs between one and four remaining lines.")
        first = people[0] if convo.get("last_speaker") is None else other_person(convo, convo["last_speaker"])
        order = [first if i % 2 == 0 else other_person(convo, first) for i in range(needed)]
    if len(people) < 2 or "You" in people or any(p not in agents.PERSONALITIES for p in people):
        raise ValueError("Hidden dialogue requires enabled AI participants only.")
    if not order:
        raise ValueError("A hidden conversation needs at least one speaking opportunity left.")
    raw = agents.agent_offscreen_convo(deepcopy(convo), deepcopy(view), order=order)
    lines = []
    for entry in raw if isinstance(raw, list) else []:
        if len(lines) == len(order):
            break
        expected = order[len(lines)]
        if entry is None:
            lines.append({"speaker": expected, "text": None})
            continue
        if not isinstance(entry, str):
            break
        if entry.strip().upper() == "END":
            if convo.get("kind") == "private":
                lines.append({"speaker": expected, "text": "END"})
                lines += [{"speaker": who, "text": None} for who in order[len(lines):]]  # nothing after a walk-out
            break
        label, _, words = entry.partition(":")
        if role_from_label(label, people) != expected or not words.strip():
            break
        lines.append({"speaker": expected, "text": words.strip()})
    so_far = deepcopy(convo)
    so_far["lines"] += [f"{agents.SHOW_NAMES[row['speaker']]}: {row['text']}" for row in lines if row["text"] not in (None, "END")]
    while len(lines) < len(order):
        expected = order[len(lines)]
        words = agents.agent_say(expected, deepcopy(so_far), deepcopy(view))
        if not isinstance(words, str) or not words.strip():
            raise ValueError("An off-screen fallback line must contain text.")
        words = words.strip()
        lines.append({"speaker": expected, "text": words})
        so_far["lines"].append(f"{agents.SHOW_NAMES[expected]}: {words}")
    return lines


def decode_island_offscreen(raw):
    if not isinstance(raw, list):
        raise ValueError("Off-screen lines should be a list.")
    result = []
    for line in raw:
        text = line.get("text") if isinstance(line, dict) else ""
        if (not isinstance(line, dict) or line.get("speaker") not in agents.PERSONALITIES
                or not (text is None or (isinstance(text, str) and text.strip()))):
            raise ValueError("Each hidden entry needs a known AI speaker and words, a pass (None) or END.")
        result.append({"speaker": line["speaker"], "text": None if text is None else text.strip()})
    return result


def heard(view):
    """Everything this contestant heard (their own memory: island.agent_view only holds what they
    were there for), or its latest HEARD_LIMIT lines if a limit is ever set again."""
    lines = list(view.get("transcript", []))
    return lines[-HEARD_LIMIT:] if HEARD_LIMIT else lines


def island_reflect(actor, view):
    my_opinions = own(view, "opinions", actor, {})
    return agents.agent_reflect(actor, heard(view),
                                list(my_opinions), own(view, "notes", actor, []), my_opinions)


def island_read(actor, view, chat_lines):
    """THE ISLAND'S READ on the player after a chat: from this contestant's own memory only."""
    return agents.agent_read_on_player(actor, heard(view), chat_lines, own(view, "opinions", actor, {}))


def decode_island_reflection(raw):
    if not isinstance(raw, dict) or not isinstance(raw.get("opinions"), dict):
        raise ValueError("Reflection requires an opinion-change dictionary.")
    changes = {}
    for target, change in raw["opinions"].items():
        if type(change) is not int:
            raise ValueError("Opinion changes must be integers.")
        changes[target] = max(-2, min(2, change))
    note = raw.get("note")
    if not isinstance(note, str) or not note.strip():
        note = "Nothing new worth remembering this round."
    return {"opinions": changes, "note": note.strip()}


def island_vote(actor, view):
    from game import validate_ballot
    pairs = view["pairs"]
    eligible = [i for i, pair in enumerate(pairs)
                if actor not in pair and i not in view.get("immune_pairs", [])]
    ranked = agents.ranked_votes_on()
    for _ in range(2):
        raw = agents.agent_vote(
            actor, heard(view), deepcopy(pairs),
            own(view, "confessionals", actor, ""),
            my_notes=own(view, "notes", actor, []),
            my_opinions=own(view, "opinions", actor, {}),
            immune_pairs=view.get("immune_pairs", [])[:],
        )
        try:
            ballot = validate_ballot(raw, eligible)
            if isinstance(ballot, list) != ranked:
                raise ValueError("Team ballot does not match the shared ranked-vote switch.")
            return ballot
        except ValueError:
            continue
    raise ValueError("Team vote remains invalid after one adapter retry.")


def decode_island_vote(raw):
    if type(raw) is int or isinstance(raw, list) and all(type(n) is int for n in raw):
        return deepcopy(raw)
    raise ValueError("A vote must be a pair number or a complete ranked list.")


def round_decision(view):
    """Return one decision; the engine validates and stores it in its own state."""
    public = {key: deepcopy(view[key]) for key in ("players", "pairs", "transcript", "settings")}
    public["round"] = view.get("round", 1)  # Caesar gives immunity in round 1 only
    public["caesar_notebook"] = view.get("caesar_notebook") or {}  # his public interview notes
    if not public["settings"]["twists"]:
        return {"kind": "none", "prediction": host.host_predict(public["transcript"], public["pairs"],
                                                                memory=public.get("caesar_notebook"))}
    raw = host.host_choose_twist(public)
    if not isinstance(raw, dict) or raw.get("twist") not in ("none", "immunity"):
        raise ValueError("Only no twist or immunity is enabled for the demo.")
    result = {"kind": raw["twist"], "prediction": raw.get("prediction"),
              "announcement": raw.get("announcement", ""), "ranking": raw.get("ranking", [])}
    if result["kind"] == "immunity":
        target = raw.get("target")
        result["pair_number"] = next((i for i, pair in enumerate(public["pairs"]) if target in pair), None)
    return result


def choose_pairs(view):
    """Use the published host picker with public interviews and casting picks."""
    return host.host_pick_pairs(view["players"][:], view["transcript"][:],
                                player_picks=view.get("player_picks", [])[:],
                                notebook=view.get("notebook") or {},
                                wishes=view.get("wishes") or [],
                                bios=view.get("bios") or {})


def island_hooks():
    """One stateless callback set, shared by terminal and web entry points."""
    return {
        "guess_human": agents.agent_guess_human,
        "human_ever_named": agents.human_ever_named,
        "partner_line": agents.agent_partner_line,
        "explain_calls": caesar_reasons.explain,
        "deliberation_line": agents.agent_deliberation_line,
        "pick_spokesperson": host.host_pick_spokesperson,
        "choose_pairs": choose_pairs,
        "pair_pitch": agents.agent_pair_pitch,
        "pitch_idea": agents.agent_pitch_idea,
        "jury_vote": agents.agent_jury_vote,
        "break_tie": host.host_break_tie,
        "island_action": island_action,
        "decode_island_action": decode_island_action,
        "island_line": island_line,
        "island_answer": island_answer,
        # Hidden conversations are written one line at a time, each speaker with only their own
        # memory (Julia's call: every contestant remembers everything they were part of, like the
        # human). island_offscreen still exists for anyone who wants one-call batches back.
        "island_offscreen": None,
        "decode_island_offscreen": None,
        "island_read": island_read,
        "island_reflect": island_reflect,
        "decode_island_reflection": decode_island_reflection,
        "island_vote": island_vote,
        "decode_island_vote": decode_island_vote,
        "human_island_action": human.human_island_action,
        "round_decision": round_decision,
    }