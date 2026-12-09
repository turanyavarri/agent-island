"""Pure Island Hour rules. No AI calls, terminal input, or automatic activation.

The final beat is reserved for finishing existing private conversations.
A private conversation plays out whole in the hour it starts: four alternating lines.
(Sunday playtest: splitting it over two hours read as being cut off mid-chat.)
Joining conversations, group conversations, and Long mode are out of scope.
The official launcher uses participants-only hearing and initiator-only quotas.
"""

import random
from copy import deepcopy

from popularity import action_order

LINES_PER_BEAT = 4  # was 2; a chat's four lines now all happen in one hour
_WORDS = {1: "one", 2: "two", 3: "three", 4: "four"}


ROOMS = ("Fire Pit", "Beach", "Kitchen", "Hammocks")
SETTINGS = {
    "quick": {"players": 6, "beats": 4, "max_moves": 1,
              "max_convos": 1, "group_lines": 4, "twists": False},
    "standard": {"players": 8, "beats": 6, "max_moves": 2,
                 "max_convos": 2, "group_lines": 6, "twists": True},
}
HUMAN = "You"


class MissingAgreement(ValueError):
    """A rule or interface needs team agreement before use."""


def prepare(state, mode, *, private_visibility=None, quota_policy=None):
    """Initialize one Island Hour without changing existing game phases.

    private_visibility: 'participants'; legacy 'room' is treated as participants-only.
    None blocks private output.
    quota_policy: 'both' or 'starter'; None blocks starting a conversation.
    The quota question is whether being invited consumes the invitee's quota.
    These are engine policy options, not agreed AI response formats.
    """
    if mode not in SETTINGS:
        raise ValueError("Only Quick and Standard are in the final-week scope.")
    if private_visibility not in (None, "participants", "room"):
        raise ValueError("Unknown private-room visibility policy.")
    if quota_policy not in (None, "both", "starter"):
        raise ValueError("Unknown conversation quota policy.")
    players = state["players"]
    if not players or len(players) != len(set(players)):
        raise ValueError("Island Hour needs a non-empty, unique active roster.")
    if state.get("convos"):
        raise ValueError("Finish existing conversations before starting a new Island Hour.")

    settings = deepcopy(SETTINGS[mode])
    settings["twists"] = settings["twists"] and state.get("round", 0) == 1
    state.update(
        settings=settings, clock=0,
        # Shuffled, because the roster starts with the human and room lists are read out in order
        rooms={room: random.sample(players, len(players)) if room == "Fire Pit" else [] for room in ROOMS},
        convos=[], moves_left=dict.fromkeys(players, settings["max_moves"]),
        convos_left=dict.fromkeys(players, settings["max_convos"]),
        cooldown=dict.fromkeys(players, 0),
    )
    state.setdefault("private_log", [])
    state.setdefault("opinions", {})
    state.setdefault("opinion_history", [])
    state.setdefault("tokens", {"total": 0, "by_type": {}})
    state.setdefault("notes", {})
    heard = state.setdefault("_heard", {})
    for name in players:
        heard.setdefault(name, state.get("transcript", [])[:])
        if name != HUMAN and name not in state["opinions"]:
            row = dict.fromkeys((other for other in state.get("cast", players) if other != name), 0)
            partner = next((other for pair in state["pairs"] if name in pair
                            for other in pair if other != name), None)
            if partner is not None:
                row[partner] = 2
            state["opinions"][name] = row
    if state.get("features", {}).get("starting_rooms"):
        from round_flow import starting_rooms
        state["rooms"] = starting_rooms(state)
    state["_island"] = {
        "actions": [], "met_pairs": [], "cooldown_set": {},
        "private_visibility": private_visibility, "quota_policy": quota_policy,
        "next_id": 1 + max((c["id"] for c in state["private_log"]), default=0),
        "reflection_done": [], "opinion_events": [],
        "stage": "actions", "action_index": 0,
        "action_order": None,
        "line_ids": [], "line_index": 0, "reflection_index": 0,
    }


def _actor(state, actor):
    if actor not in state["players"]:
        raise ValueError("Only active contestants can act during Island Hour.")


def room_of(state, actor):
    _actor(state, actor)
    matches = [room for room in ROOMS if actor in state["rooms"][room]]
    if len(matches) != 1:
        raise ValueError("Each contestant must be in exactly one room.")
    return matches[0]


def conversation_of(state, actor):
    return next((c for c in state["convos"] if actor in c["people"]), None)


def is_freeze_beat(state):
    """The last beat finishes dialogue but offers no contestant actions."""
    return state["clock"] == state["settings"]["beats"] - 1


def _action_allowed(state, actor):
    _actor(state, actor)
    if state["clock"] >= state["settings"]["beats"]:
        raise ValueError("Island Hour has ended.")
    if is_freeze_beat(state):
        raise ValueError("The final beat is a freeze beat; no actions are allowed.")
    if actor in state["_island"]["actions"]:
        raise ValueError("A contestant may take only one action per beat.")


def _claim(state, actor):
    state["_island"]["actions"].append(actor)


def _visible(state, convo, actor):
    if actor not in state["players"]:
        return False
    if convo["room"] == "Fire Pit":
        return room_of(state, actor) == "Fire Pit"
    policy = state["_island"]["private_visibility"]
    if policy is None:
        return False
    return actor in convo["people"]  # Private words never go to a third person, including legacy saves.


def stay(state, actor):
    _action_allowed(state, actor)
    _claim(state, actor)


def clock_text(state):
    """Island Time: 12 pm start, one hour per step (12 to 4 pm Quick, 12 to 6 pm Standard)."""
    from show_words import hour_text
    return hour_text(12 + min(state["clock"], state["settings"]["beats"]))


def nudge(state, observer, target, delta, reason):
    """Apply a code nudge only when its caller has established observation."""
    if observer == HUMAN or observer == target:
        return
    if observer not in state["opinions"] or target not in state["opinions"][observer]:
        raise ValueError("Unknown opinion owner or target.")
    if type(delta) is not int:
        raise ValueError("Opinion nudges must be integers.")
    old = state["opinions"][observer][target]
    new = max(-5, min(5, old + delta))
    state["opinions"][observer][target] = new
    state["_island"]["opinion_events"].append({
        "observer": observer, "target": target, "before": old, "after": new,
        "reason": reason, "clock": state["clock"], "round": state["round"],
    })


def _close(state, convo, reason="finished"):
    if reason != "left":
        _notice(state, reason, convo["people"], convo["room"])
    state["convos"].remove(convo)
    if convo["room"] != "Fire Pit":
        state["private_log"].append(conversation_view(convo))
    for person in convo["people"]:
        state["cooldown"][person] = 1
        state["_island"]["cooldown_set"][person] = state["clock"]


def _leave(state, actor):
    convo = conversation_of(state, actor)
    if convo is None:
        return
    for person in convo["people"]:
        if person != actor:
            nudge(state, person, actor, -1, "left_conversation")
    # The final-week version supports one-to-ones only.
    people = [actor] + [person for person in convo["people"] if person != actor]
    _notice(state, "leave", people, convo["room"])
    _close(state, convo, reason="left")


def move(state, actor, destination):
    _action_allowed(state, actor)
    origin = room_of(state, actor)
    if destination not in ROOMS or destination == origin:
        raise ValueError("Choose another valid room.")
    if state["moves_left"][actor] <= 0:
        raise ValueError("No moves remain this Island Hour.")
    _leave(state, actor)
    state["rooms"][origin].remove(actor)
    state["rooms"][destination].append(actor)
    state["moves_left"][actor] -= 1
    _notice(state, "move", [actor], destination, origin=origin)
    for convo in state["convos"]:
        convo["visible_to_player"] = _visible(state, convo, HUMAN)
    _claim(state, actor)


def leave(state, actor):
    _action_allowed(state, actor)
    if conversation_of(state, actor) is None:
        raise ValueError("The contestant is not in a conversation.")
    _leave(state, actor)
    _claim(state, actor)


def start(state, actor, target):
    _action_allowed(state, actor)
    _actor(state, target)
    if actor == target or room_of(state, actor) != room_of(state, target):
        raise ValueError("Choose another contestant in the same room.")
    if room_of(state, actor) == "Fire Pit":
        raise ValueError("One-to-one conversations can start only in private rooms.")
    if any(conversation_of(state, name) is not None or state["cooldown"][name] > 0
           for name in (actor, target)):
        raise ValueError("A participant is busy or on cooldown.")
    policy = state["_island"]["quota_policy"]
    if policy is None:
        raise MissingAgreement("Agree whether an invitation consumes the invitee's quota.")
    charged = (actor, target) if policy == "both" else (actor,)
    if any(state["convos_left"][name] <= 0 for name in charged):
        raise ValueError("A participant has no conversation quota left.")
    pair = sorted((actor, target))
    if pair in state["_island"]["met_pairs"]:
        raise ValueError("The same pair cannot start another one-to-one this Island Hour.")
    room = room_of(state, actor)
    convo = {
        "id": state["_island"]["next_id"], "round": state["round"],
        "room": room, "people": [actor, target], "lines": [],
        "last_speaker": None, "lines_left": 4,
        "visible_to_player": False,
        "_line_clock": -1, "_lines_this_beat": 0,
    }
    convo["visible_to_player"] = _visible(state, convo, HUMAN)
    state["_island"]["next_id"] += 1
    state["convos"].append(convo)
    state["_island"]["met_pairs"].append(pair)
    for name in charged:
        state["convos_left"][name] -= 1
    nudge(state, target, actor, 1, "started_conversation_with_me")
    _notice(state, "start", [actor, target], room)
    _claim(state, actor)
    return convo


def next_speaker(convo):
    if len(convo["people"]) != 2 or convo["lines_left"] <= 0:
        raise ValueError("Only active one-to-one conversations are supported.")
    if convo["last_speaker"] is None:
        return convo["people"][0]
    return next(person for person in convo["people"] if person != convo["last_speaker"])


def _text(text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("A spoken line must contain text.")
    return text.strip()


def _display(actor, names):
    if actor != HUMAN and actor not in names:
        raise ValueError("Missing show-name mapping.")
    return names.get(actor, actor)


def record_dialogue(state, speaker, text, scope, listeners, *, room=None, convo=None):
    """Record spoken lines and their actual audience for offline evaluation."""
    row = {"round": state.get("round", 0), "clock": state.get("clock"),
           "speaker": speaker, "text": text, "scope": scope,
           "listeners": list(listeners), "room": room}
    if convo is not None:
        row.update(convo_id=convo["id"], participants=convo["people"][:])
    state.setdefault("dialogue_log", []).append(row)


def _notice(state, kind, people, room, *, origin=None):
    """Record observable activity, never conversation content or feelings."""
    visible = set(people) | set(state["rooms"][room])
    if origin is not None:
        visible.update(state["rooms"][origin])
    state.setdefault("action_notices", []).append({
        "round": state["round"], "clock": state["clock"], "kind": kind,
        "people": list(people), "room": room, "origin": origin,
        "visible_to": [name for name in state["players"] if name in visible],
    })


def notice_text(notice, names):
    people = [_display(name, names) for name in notice["people"]]
    room = notice["room"]
    kind = notice["kind"]
    if kind == "move":
        return f"{people[0]} walks from the {notice['origin']} to the {room}."
    if kind == "start":
        return f"{people[0]} pulls {people[1]} aside at the {room}."
    if kind == "leave":
        return f"{people[0]} leaves the conversation with {people[1]} at the {room}."
    if kind == "finished":
        return f"{people[0]} and {people[1]} finish their conversation at the {room}."
    if kind == "time_up":
        return f"Island Time ends; {people[0]} and {people[1]}'s conversation at the {room} stops."
    raise ValueError("Unknown action notice.")


def room_line(state, actor, text, names):
    _action_allowed(state, actor)
    if room_of(state, actor) != "Fire Pit":
        raise ValueError("Room-wide speech is allowed only at the Fire Pit.")
    message = f"{_display(actor, names)}: {_text(text)}"
    state["transcript"].append(message)
    listeners = state["rooms"]["Fire Pit"][:]
    if HUMAN in state["cast"] and HUMAN not in state["players"]:
        listeners.append(HUMAN)
    for person in listeners:
        state["_heard"][person].append(message)
    record_dialogue(state, actor, _text(text), "room", listeners, room="Fire Pit")
    _claim(state, actor)
    return message


def conversation_line(state, convo, actor, text, names):
    if convo not in state["convos"] or state["clock"] >= state["settings"]["beats"]:
        raise ValueError("The conversation is not active.")
    if actor != next_speaker(convo):
        raise ValueError("A one-to-one must alternate speakers.")
    same_beat = convo["_line_clock"] == state["clock"]
    count = convo.get("_lines_this_beat", 0) if same_beat else 0
    if count >= LINES_PER_BEAT:
        raise ValueError(f"A conversation may deliver only {_WORDS.get(LINES_PER_BEAT, LINES_PER_BEAT)} lines per beat.")
    if convo["room"] == "Fire Pit":
        listeners = state["rooms"]["Fire Pit"]
    else:
        policy = state["_island"]["private_visibility"]
        if policy is None:
            raise MissingAgreement("Agree private-room visibility before recording private lines.")
        listeners = convo["people"][:]
    message = f"{_display(actor, names)}: {_text(text)}"
    convo["lines"].append(message)
    convo["last_speaker"] = actor
    convo["lines_left"] -= 1
    convo["_line_clock"] = state["clock"]
    convo["_lines_this_beat"] = count + 1
    if convo["room"] == "Fire Pit":
        state["transcript"].append(message)
    for person in listeners:
        state["_heard"][person].append(message)
    record_dialogue(state, actor, _text(text), "room" if convo["room"] == "Fire Pit" else "private",
                    listeners, room=convo["room"], convo=convo)
    if convo["lines_left"] == 0:
        _close(state, convo)
    return message


def advance_beat(state):
    if state["clock"] >= state["settings"]["beats"]:
        raise ValueError("Island Hour has already ended.")
    if not is_freeze_beat(state) and set(state["_island"]["actions"]) != set(state["players"]):
        raise ValueError("Each active contestant must act or explicitly stay before advancing.")
    for convo in state["convos"]:
        if convo["_line_clock"] != state["clock"] or convo.get("_lines_this_beat", 0) != LINES_PER_BEAT:
            raise ValueError(f"Each active conversation needs {_WORDS.get(LINES_PER_BEAT, LINES_PER_BEAT)} lines before advancing.")
    if is_freeze_beat(state) and state["convos"]:
        raise ValueError("Finish existing conversations before ending the freeze beat.")
    for person, remaining in state["cooldown"].items():
        if remaining and state["_island"]["cooldown_set"].get(person) != state["clock"]:
            state["cooldown"][person] -= 1
    # Where everyone was at the end of this hour, so a replay can draw the real map (replay.rooms_at)
    state.setdefault("room_snapshots", []).append(
        {"round": state.get("round"), "clock": state["clock"], "rooms": {room: list(people) for room, people in state["rooms"].items()}})
    state["clock"] += 1
    state["_island"]["actions"] = []


def apply_reflection(state, actor, result):
    """Validate the documented opinions/note payload atomically.

    This validates a supplied result; it does not make or retry an AI call.
    Bad results leave state unchanged. Each actor may reflect once per hour.
    Code nudges stay separate from the AI's capped reflection changes.
    """
    if state["clock"] != state["settings"]["beats"]:
        raise ValueError("Reflect only after Island Hour ends.")
    if actor not in state["opinions"] or actor in state["_island"]["reflection_done"]:
        raise ValueError("This actor cannot reflect now.")
    if not isinstance(result, dict) or set(result) != {"opinions", "note"}:
        raise ValueError("Reflection requires opinions and note fields.")
    changes = result["opinions"]
    if not isinstance(changes, dict) or any(
        target not in state["opinions"][actor] or type(change) is not int
        for target, change in changes.items()
    ):
        raise ValueError("Reflection changes need known targets and integer deltas.")
    note = _text(result["note"])
    for target, delta in changes.items():
        nudge(state, actor, target, max(-2, min(2, delta)), "reflection")
    state["notes"].setdefault(actor, []).append(note)
    state["_island"]["reflection_done"].append(actor)


def snapshot_opinions(state):
    if state["clock"] != state["settings"]["beats"]:
        raise ValueError("Snapshot opinions after Island Hour ends.")
    if any(row["round"] == state["round"] for row in state["opinion_history"]):
        raise ValueError("This round already has an opinion snapshot.")
    state["opinion_history"].append({
        "round": state["round"], "opinions": deepcopy(state["opinions"]),
        "changes": deepcopy(state["_island"]["opinion_events"]),
    })


def conversation_view(convo):
    """Exclude engine bookkeeping and any cached, unspoken dialogue."""
    return deepcopy({key: value for key, value in convo.items() if not key.startswith("_")})


def agent_view(state, actor):
    """Return only what this actor heard and its own private data."""
    _actor(state, actor)
    visible = [c for c in state["convos"] if _visible(state, c, actor)]
    return deepcopy({
        "round": state["round"], "clock": state["clock"],
        "settings": state["settings"], "players": sorted(state["players"], key=lambda p: str(state.get("public_order", {}).get(p, p))),
        "pairs": state["pairs"], "rooms": state["rooms"],
        "transcript": state["_heard"][actor],
        "convos": [conversation_view(convo) for convo in visible],
        "opinions": {actor: state["opinions"].get(actor, {})},
        "notes": {actor: state["notes"].get(actor, [])},
        "confessionals": {actor: "" if state.get("features", {}).get("detection") else state.get("confessionals", {}).get(actor, "")},
        "moves_left": {actor: state["moves_left"][actor]},
        "convos_left": {actor: state["convos_left"][actor]},
        "cooldown": {actor: state["cooldown"][actor]},
        "action_options": action_options(state, actor),
        "immune_pairs": state.get("immune_pairs", []),
    })


def action_options(state, actor):
    """Offer legal choices without disclosing other contestants' private budgets."""
    _actor(state, actor)
    active = (state["clock"] < state["settings"]["beats"] and not is_freeze_beat(state)
              and actor not in state["_island"]["actions"])
    room = room_of(state, actor)
    available = []
    policy = state["_island"]["quota_policy"]
    if (active and room != "Fire Pit" and policy is not None and state["convos_left"][actor] > 0
            and state["cooldown"][actor] == 0 and conversation_of(state, actor) is None):
        for target in state["rooms"][room]:
            if target == actor or conversation_of(state, target) is not None or state["cooldown"][target] > 0:
                continue
            if policy == "both" and state["convos_left"][target] <= 0:
                continue
            if sorted((actor, target)) not in state["_island"]["met_pairs"]:
                available.append(target)
    return {
        "stay": active,
        "move_to": [other for other in ROOMS if other != room] if active and state["moves_left"][actor] > 0 else [],
        "start_with": available,
        "leave": active and conversation_of(state, actor) is not None,
        "speak": active and room == "Fire Pit",
    }


def dialogue_view(state, actor, convo=None):
    """Keep line-call context short: current dialogue and the last two own notes."""
    if convo is not None and not _visible(state, convo, actor):
        raise ValueError("Only authorized listeners may read this conversation.")
    view = agent_view(state, actor)
    if convo is None:
        view["transcript"] = [line for line in view["transcript"]
                              if line in state["transcript"]][-4:]
        view["convos"] = []
    else:
        view["transcript"] = convo["lines"][-4:]
        view["convos"] = [conversation_view(convo)]
    view["notes"] = {actor: state["notes"].get(actor, [])[-2:]}
    # The contestant's own running notepad: everything they heard all game and every note they
    # wrote. Only their own experience, never anyone else's private history.
    view["memory"] = {"heard": list(state.get("_heard", {}).get(actor, [])),
                      "notes": list(state["notes"].get(actor, []))}
    return view


def next_request(state):
    """Pure scheduler: request an action, a line, a reflection, or completion.

    These are engine-owned requests. They do not prescribe the external AI's
    return format. A team-agreed adapter must translate AI output first.
    """
    control = state["_island"]
    while True:
        stage = control["stage"]
        if stage == "actions":
            if is_freeze_beat(state):
                if state.get("features", {}).get("starting_rooms") and not control.get("last_call_announced"):
                    control["last_call_announced"] = True
                    return {"kind": "last_call"}
                control.update(stage="lines", line_ids=[c["id"] for c in state["convos"]], line_index=0)
                continue
            if control.get("action_order") is None:
                policy = state.get("popularity_policy", {})
                order = action_order(state["opinions"], state["players"], **policy)
                # At the Fire Pit nobody can be pulled aside, so going early only means facing a
                # silent room. The human acts last there, after the contestants have had their say.
                if HUMAN in order and room_of(state, HUMAN) == "Fire Pit":
                    order = [name for name in order if name != HUMAN] + [HUMAN]
                control["action_order"] = order
            index = control["action_index"]
            if index < len(control["action_order"]):
                return {"kind": "action", "actor": control["action_order"][index]}
            control.update(stage="lines", line_ids=[c["id"] for c in state["convos"]], line_index=0)
        elif stage == "lines":
            while control["line_index"] < len(control["line_ids"]):
                number = control["line_ids"][control["line_index"]]
                convo = next((c for c in state["convos"] if c["id"] == number), None)
                if convo is not None and (convo["_line_clock"] != state["clock"] or convo.get("_lines_this_beat", 0) < LINES_PER_BEAT):
                    return {"kind": "line", "actor": next_speaker(convo), "convo_id": number}
                control["line_index"] += 1
            advance_beat(state)
            if state["clock"] == state["settings"]["beats"]:
                control.update(stage="reflections", reflection_index=0)
            else:
                control.update(stage="actions", action_index=0, action_order=None)
        elif stage == "reflections":
            actors = [name for name in state["players"] if name != HUMAN]
            index = control["reflection_index"]
            if index < len(actors):
                return {"kind": "reflection", "actor": actors[index]}
            snapshot_opinions(state)
            control["stage"] = "done"
        elif stage == "done":
            return {"kind": "done"}
        else:
            raise ValueError("Unknown Island Hour scheduler stage.")


def submit_action(state, actor, action, names):
    """Apply an engine-normalized action after external decoding.

    Internal schema: {'kind': 'stay'|'move'|'start'|'leave'|'speak', ...}.
    move adds room; start adds target; speak adds text. Joining is cut.
    This schema is a proposed adapter boundary, not an assumed teammate API.
    """
    if is_freeze_beat(state):
        _action_allowed(state, actor)
    request = next_request(state)
    if request != {"kind": "action", "actor": actor}:
        raise ValueError("The engine is not waiting for this actor's action.")
    if not isinstance(action, dict):
        raise ValueError("Decode the action into the engine schema first.")
    kind = action.get("kind")
    if kind == "stay":
        stay(state, actor)
    elif kind == "move":
        move(state, actor, action.get("room"))
    elif kind == "start":
        start(state, actor, action.get("target"))
    elif kind == "leave":
        leave(state, actor)
    elif kind == "speak":
        room_line(state, actor, action.get("text"), names)
    else:
        raise ValueError("Unsupported action. Joining existing conversations is cut.")
    state["_island"]["action_index"] += 1


def submit_line(state, actor, text, names):
    request = next_request(state)
    if request.get("kind") != "line" or request.get("actor") != actor:
        raise ValueError("The engine is not waiting for this actor's line.")
    convo = next(c for c in state["convos"] if c["id"] == request["convo_id"])
    return conversation_line(state, convo, actor, text, names)


def submit_reflection(state, actor, result):
    request = next_request(state)
    if request != {"kind": "reflection", "actor": actor}:
        raise ValueError("The engine is not waiting for this actor's reflection.")
    apply_reflection(state, actor, result)
    state["_island"]["reflection_index"] += 1


def skip_reflection(state, actor):
    """Use only after a future adapter's invalid-JSON retry has also failed."""
    if next_request(state) != {"kind": "reflection", "actor": actor}:
        raise ValueError("The engine is not waiting for this actor's reflection.")
    state["_island"]["reflection_done"].append(actor)
    state["_island"]["reflection_index"] += 1