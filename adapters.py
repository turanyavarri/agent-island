"""
adapters.py - Julia's translators between the AI functions (agents.py, host.py)
and Bella's engine slots (game.py, island_engine.py).

Bella's engine asks for things in its own format. Our AI functions answer in theirs.
Every slot gets two pieces:
    the ADAPTER calls our AI function with what the engine handed over,
    the DECODER turns the answer into the exact shape the engine checks for.

Hook it up (one line, wherever the game starts):
    from adapters import island_hooks
    services = load_services(hooks=island_hooks())

Policies we suggest for new_game(...):
    private_visibility="participants"   (only the two people in a 1-on-1 hear it)
    quota_policy="starter"              (only the person who starts a 1-on-1 uses up a convo)
"""
from agents import (
    SHOW_NAMES, PUBLIC_ROOM,
    agent_say, agent_offscreen_convo, agent_reflect, choose_action,
    agent_vote, agent_pair_pitch, agent_jury_vote,
)
from host import host_break_tie, host_choose_twist, host_predict
from human import human_island_action

SUGGESTED_POLICIES = {"private_visibility": "participants", "quota_policy": "starter"}

# How many heard lines an agent reflects on / votes from (keeps prompts small)
HEARD_LIMIT = 40


# ---------- small helpers ----------

def own(view, key, actor, default):
    """The engine's views store private stuff as {actor: value}. Grab this actor's."""
    return view.get(key, {}).get(actor, default)


def pairs_key(pairs):
    return tuple(tuple(pair) for pair in pairs)


def role_from_label(label, people):
    """'Selena' -> 'Villain' (only among these people)."""
    for person in people:
        if SHOW_NAMES.get(person, person).lower() == label.strip().lower():
            return person
    return None


def other_person(convo, speaker):
    return next(p for p in convo["people"] if p != speaker)


# ---------- Island Hour: choosing an action ----------

# Engine hands over: the agent's own view (with "action_options" = its legal choices).
# choose_action picks only from those legal choices (no AI call, it's free).
def island_action(actor, view):
    return choose_action(actor, view)


# Our format -> engine format
ACTION_KINDS = {"listen": "stay", "say": "speak", "start": "start", "leave": "leave", "move": "move"}


def decode_island_action(raw):
    if not isinstance(raw, dict):
        return {"kind": "stay"}
    kind = ACTION_KINDS.get(raw.get("action"), "stay")  # "join" was cut, so it becomes stay
    if kind == "move":
        return {"kind": "move", "room": raw.get("to")}
    if kind == "start":
        return {"kind": "start", "target": raw.get("with")}
    return {"kind": kind}


# ---------- Island Hour: one spoken line ----------

# Engine hands over: the conversation (or None = talking out loud at the Fire Pit),
# plus a short view (last 4 lines heard, last 2 notes). Returns just the words.
def island_line(actor, convo, view):
    if convo is None:
        convo = {
            "room": PUBLIC_ROOM,
            "people": view.get("rooms", {}).get(PUBLIC_ROOM, [actor]),
            "lines": view.get("transcript", []),
        }
    return agent_say(actor, convo, view)


# ---------- Island Hour: a hidden 1-on-1, written in one AI call ----------

# The engine needs EXACTLY convo["lines_left"] lines, strictly taking turns,
# starting with whoever's turn it is. agent_offscreen_convo usually gets that right
# in one call; if the AI comes up short, agent_say fills in the missing lines.
def island_offscreen(convo, view):
    people = convo["people"]
    needed = convo["lines_left"]
    if convo.get("last_speaker") is None:
        expected = people[0]
    else:
        expected = other_person(convo, convo["last_speaker"])

    lines = []
    for text in agent_offscreen_convo(convo, view):
        label, _, words = text.partition(":")
        speaker = role_from_label(label, people)
        if speaker != expected or not words.strip():
            break  # keep only the part that alternates correctly
        lines.append({"speaker": speaker, "text": words.strip()})
        expected = other_person(convo, speaker)
        if len(lines) == needed:
            break

    # Fill any missing lines one at a time
    so_far = dict(convo, lines=list(convo.get("lines", [])))
    so_far["lines"] += [f"{SHOW_NAMES.get(l['speaker'], l['speaker'])}: {l['text']}" for l in lines]
    while len(lines) < needed:
        words = agent_say(expected, so_far, view)
        lines.append({"speaker": expected, "text": words})
        so_far["lines"].append(f"{SHOW_NAMES.get(expected, expected)}: {words}")
        expected = other_person(convo, expected)
    return lines


def decode_island_offscreen(raw):
    if not isinstance(raw, list):
        raise ValueError("Off-screen lines should be a list.")
    return [{"speaker": line["speaker"], "text": line["text"]} for line in raw]


# ---------- Island Hour: end-of-hour reflection ----------

def island_reflect(actor, view):
    heard = view.get("transcript", [])[-HEARD_LIMIT:]
    my_opinions = own(view, "opinions", actor, {})
    return agent_reflect(
        actor, heard, list(my_opinions),
        own(view, "notes", actor, []), my_opinions,
    )


def decode_island_reflection(raw):
    if not isinstance(raw, dict):
        raise ValueError("Reflection should be a dict.")
    opinions = {}
    for target, change in (raw.get("opinions") or {}).items():
        try:
            opinions[target] = max(-2, min(2, int(change)))
        except (TypeError, ValueError):
            continue  # skip one bad number instead of throwing the whole reflection away
    note = raw.get("note")
    if not isinstance(note, str) or not note.strip():
        note = "Nothing new worth remembering this round."
    return {"opinions": opinions, "note": note.strip()}


# ---------- voting (Island Hour games) ----------

def island_vote(name, view):
    return agent_vote(
        name,
        view.get("transcript", [])[-HEARD_LIMIT:],
        view["pairs"],
        own(view, "confessionals", name, ""),
        my_notes=own(view, "notes", name, []),
        my_opinions=own(view, "opinions", name, {}),
        immune_pairs=view.get("immune_pairs", []),
    )


def decode_island_vote(raw):
    if type(raw) is int:
        return raw
    if isinstance(raw, list) and all(type(n) is int for n in raw):
        return raw
    raise ValueError("A vote should be a pair number or a ranked list of pair numbers.")


# ---------- Caesar: twist + secret prediction ----------

# host_choose_twist decides the twist AND a prediction in one AI call.
# The engine asks for them separately, so we remember the prediction here
# and hand it over when the engine asks next (saves an AI call).
_round_memory = {}  # pairs -> {"immune": pair number or None, "prediction": pair number}


def round_twist(transcript, pairs):
    players = [person for pair in pairs for person in pair]
    # No confessionals here, so Caesar can only pick immunity or none (the demo's twists)
    game = {"players": players, "pairs": pairs, "transcript": transcript, "confessionals": {}}
    result = host_choose_twist(game)
    immune = None
    if result["twist"] == "immunity":
        immune = next((i for i, pair in enumerate(pairs) if result["target"] in pair), None)
    _round_memory[pairs_key(pairs)] = {"immune": immune, "prediction": result["prediction"]}
    return {"immune": immune, "announcement": result["announcement"]}


def decode_round_twist(raw):
    if isinstance(raw, dict) and type(raw.get("immune")) is int:
        return {"kind": "immunity", "pair_number": raw["immune"]}
    return {"kind": "none"}


def host_prediction(transcript, pairs):
    memory = _round_memory.pop(pairs_key(pairs), None)
    if memory and memory["prediction"] is not None and memory["prediction"] != memory["immune"]:
        return memory["prediction"]
    immune = [memory["immune"]] if memory and memory["immune"] is not None else []
    return host_predict(transcript, pairs, immune)


def decode_host_prediction(raw):
    if type(raw) is not int:
        raise ValueError("The prediction should be a pair number.")
    return raw


# ---------- everything Bella's load_services(hooks=...) needs ----------

def island_hooks():
    return {
        # the final + tie-breaks (our functions already match these slots)
        "pair_pitch": agent_pair_pitch,
        "jury_vote": agent_jury_vote,
        "break_tie": host_break_tie,
        # Island Hour
        "island_action": island_action,
        "decode_island_action": decode_island_action,
        "island_line": island_line,
        "island_offscreen": island_offscreen,
        "decode_island_offscreen": decode_island_offscreen,
        "island_reflect": island_reflect,
        "decode_island_reflection": decode_island_reflection,
        "island_vote": island_vote,
        "decode_island_vote": decode_island_vote,
        "human_island_action": human_island_action,
        # Caesar
        "round_twist": round_twist,
        "decode_round_twist": decode_round_twist,
        "host_prediction": host_prediction,
        "decode_host_prediction": decode_host_prediction,
    }
