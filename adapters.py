"""One shared adapter layer for Julia's functions and Bella's engine.

Both terminal and Streamlit use game.load_services(), which loads island_hooks()
once. Only the engine stores round decisions; no module-level prediction cache
is shared between games. The confirmed rules come from game.startup_config().
"""

from copy import deepcopy

import agents
import host
import human

HEARD_LIMIT = 40
ACTION_KINDS = {"listen": "stay", "say": "speak", "start": "start", "leave": "leave", "move": "move"}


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
        raise ValueError("Unsupported action; joining existing conversations is cut.")
    kind = ACTION_KINDS[raw["action"]]
    if kind == "move":
        return {"kind": "move", "room": raw.get("to")}
    if kind == "start":
        return {"kind": "start", "target": raw.get("with")}
    return {"kind": kind}


def island_action(actor, view):
    raw = agents.choose_action(actor, deepcopy(view))
    action = decode_island_action(raw)
    options = view["action_options"]
    kind = action["kind"]
    if kind == "move":
        allowed = action["room"] in options.get("move_to", [])
    elif kind == "start":
        allowed = action["target"] in options.get("start_with", [])
    else:
        allowed = options.get(kind, False)
    if not allowed:
        raise ValueError("The proposed action is not in the engine's legal menu.")
    return raw


def island_line(actor, convo, view):
    if convo is None:
        convo = {"room": agents.PUBLIC_ROOM,
                 "people": view["rooms"].get(agents.PUBLIC_ROOM, [actor]),
                 "lines": view.get("transcript", [])[-4:]}
    return agents.agent_say(actor, deepcopy(convo), deepcopy(view))


def island_offscreen(convo, view):
    """Keep the valid batch prefix; fill missing lines without exposing them."""
    people = convo["people"]
    needed = convo["lines_left"]
    if len(people) != 2 or "You" in people or any(p not in agents.PERSONALITIES for p in people):
        raise ValueError("Hidden dialogue requires two enabled AI participants.")
    if type(needed) is not int or not 1 <= needed <= 4:
        raise ValueError("A hidden one-to-one needs between one and four remaining lines.")
    expected = people[0] if convo.get("last_speaker") is None else other_person(convo, convo["last_speaker"])
    raw = agents.agent_offscreen_convo(deepcopy(convo), deepcopy(view))
    lines = []
    for text in raw if isinstance(raw, list) else []:
        if not isinstance(text, str):
            break
        label, _, words = text.partition(":")
        speaker = role_from_label(label, people)
        if speaker != expected or not words.strip():
            break
        lines.append({"speaker": speaker, "text": words.strip()})
        expected = other_person(convo, speaker)
        if len(lines) == needed:
            break
    so_far = deepcopy(convo)
    so_far["lines"] += [f"{agents.SHOW_NAMES[row['speaker']]}: {row['text']}" for row in lines]
    while len(lines) < needed:
        words = agents.agent_say(expected, deepcopy(so_far), deepcopy(view))
        if not isinstance(words, str) or not words.strip():
            raise ValueError("An off-screen fallback line must contain text.")
        words = words.strip()
        lines.append({"speaker": expected, "text": words})
        so_far["lines"].append(f"{agents.SHOW_NAMES[expected]}: {words}")
        expected = other_person(convo, expected)
    return lines


def decode_island_offscreen(raw):
    if not isinstance(raw, list):
        raise ValueError("Off-screen lines should be a list.")
    result = []
    for line in raw:
        if (not isinstance(line, dict) or line.get("speaker") not in agents.PERSONALITIES
                or not isinstance(line.get("text"), str) or not line["text"].strip()):
            raise ValueError("Each hidden line requires a known AI speaker and spoken text.")
        result.append({"speaker": line["speaker"], "text": line["text"].strip()})
    return result


def island_reflect(actor, view):
    my_opinions = own(view, "opinions", actor, {})
    return agents.agent_reflect(actor, view.get("transcript", [])[-HEARD_LIMIT:],
                                list(my_opinions), own(view, "notes", actor, []), my_opinions)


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
            actor, view.get("transcript", [])[-HEARD_LIMIT:], deepcopy(pairs),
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
        "island_offscreen": island_offscreen,
        "decode_island_offscreen": decode_island_offscreen,
        "island_reflect": island_reflect,
        "decode_island_reflection": decode_island_reflection,
        "island_vote": island_vote,
        "decode_island_vote": decode_island_vote,
        "human_island_action": human.human_island_action,
        "round_decision": round_decision,
    }