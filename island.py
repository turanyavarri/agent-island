"""Pure Island Time rules. No AI calls, terminal input, or automatic activation.

Every hour has the same two stages (no special final hour):
  1. Take your turn: each contestant, in turn order, does ONE thing: stay, move (uses a move) or
     start a private chat (uses an invitation). Nobody talks yet; invitations are only pending.
  2. Socialize: once everyone has acted, invitations are answered, then the conversations happen:
     the Fire Pit's public conversation for everyone sitting there, and each private chat.
     Everyone may send up to MESSAGES (2) messages this hour, or pass, or end a private chat early.
Moves and invitations last the whole Island Time; messages reset every hour.
The Fire Pit seats only so many people (3 in Quick, 4 in Standard): first come, first served.
The official launcher uses participants-only hearing and initiator-only invitations.
"""

import random
from copy import deepcopy

from popularity import action_order


ROOMS = ("Fire Pit", "Beach", "Hot Tub", "Hammocks")
# Games recorded before December 2026 had a Kitchen where the Hot Tub is now. New games never use
# it; replays of those recordings keep it, so recorded words and moves stay exactly as they were.
LEGACY_ROOMS = ("Fire Pit", "Beach", "Kitchen", "Hammocks")
ALL_ROOM_NAMES = ROOMS + ("Kitchen",)
PUBLIC_ROOM = "Fire Pit"
PASS, END = "PASS", "END"  # what an AI (or the app) sends instead of a message: say nothing / walk away


def rooms_for(names):
    """The room set a game used, from any room names it mentions (an old recording: the Kitchen)."""
    return LEGACY_ROOMS if "Kitchen" in set(names or ()) else ROOMS


SETTINGS = {
    "quick": {"players": 6, "beats": 4, "max_moves": 1, "max_convos": 1,
              "fire_pit_seats": 3, "messages": 2, "twists": False},
    "standard": {"players": 8, "beats": 6, "max_moves": 2, "max_convos": 2,
                 "fire_pit_seats": 4, "messages": 2, "twists": True},
}
HUMAN = "You"


class MissingAgreement(ValueError):
    """A rule or interface needs team agreement before use."""


def prepare(state, mode, *, private_visibility=None, quota_policy=None):
    """Initialize one Island Time without changing existing game phases.

    private_visibility: 'participants'; legacy 'room' is treated as participants-only.
    None blocks private output.
    quota_policy: 'starter' (only the person who invites uses an invitation) or legacy 'both';
    None blocks starting a conversation.
    """
    if mode not in SETTINGS:
        raise ValueError("Only Quick and Standard are in the final-week scope.")
    if private_visibility not in (None, "participants", "room"):
        raise ValueError("Unknown private-room visibility policy.")
    if quota_policy not in (None, "both", "starter"):
        raise ValueError("Unknown conversation quota policy.")
    players = state["players"]
    if not players or len(players) != len(set(players)):
        raise ValueError("Island Time needs a non-empty, unique active roster.")
    if state.get("convos"):
        raise ValueError("Finish existing conversations before starting a new Island Time.")

    settings = deepcopy(SETTINGS[mode])
    settings["twists"] = settings["twists"] and state.get("round", 0) == 1
    state.update(
        settings=settings, clock=0,
        # Shuffled, because the roster starts with the human and room lists are read out in order
        rooms={room: random.sample(players, len(players)) if room == PUBLIC_ROOM else [] for room in ROOMS},
        convos=[], moves_left=dict.fromkeys(players, settings["max_moves"]),
        convos_left=dict.fromkeys(players, settings["max_convos"]),
    )
    state.pop("cooldown", None)  # retired: a chat lasts exactly one hour, so there is nothing to cool down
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
        "actions": [], "met_pairs": [],
        "private_visibility": private_visibility, "quota_policy": quota_policy,
        "next_id": 1 + max((c["id"] for c in state["private_log"]), default=0),
        "reflection_done": [], "opinion_events": [],
        "stage": "actions", "action_index": 0,
        "action_order": None,
        "reflection_index": 0,
    }


def _actor(state, actor):
    if actor not in state["players"]:
        raise ValueError("Only active contestants can act during Island Time.")


def room_of(state, actor):
    _actor(state, actor)
    matches = [room for room in ROOMS if actor in state["rooms"][room]]
    if len(matches) != 1:
        raise ValueError("Each contestant must be in exactly one room.")
    return matches[0]


def conversation_of(state, actor):
    """The conversation (pending or under way) this contestant belongs to this hour, if any."""
    return next((c for c in state["convos"] if actor in c["people"]), None)


def private_of(state, actor):
    """This contestant's private chat this hour (pending or under way), if any."""
    return next((c for c in state["convos"] if c["kind"] == "private" and actor in c["people"]), None)


def pending_invite(state, actor):
    """The not-yet-answered invitation this contestant RECEIVED, if any."""
    convo = private_of(state, actor)
    if convo and convo["status"] == "pending" and actor not in convo["accepted"]:
        return convo
    return None


def speaking_order(convo):
    """For the screen: who speaks in this conversation, which pass it is, and whose turn to speak.
    {"order": [...], "pass": 1 or 2, "passes": 2, "current": name or None}"""
    people = convo["people"]
    slots = convo.get("slots") or []
    index = convo.get("slot_index", 0)
    per_pass = len(people) if convo.get("kind") == "group" else 2
    passes = max(1, len(slots) // per_pass) if slots else 1
    return {"order": slots[:per_pass] if slots else list(people), "pass": min(passes, index // per_pass + 1),
            "passes": passes, "current": slots[index] if index < len(slots) else None}


def messages_left(state, actor):
    """How many more messages this contestant may send this hour (2 per hour, all conversations).
    Counted for the whole hour, so it stays right after a conversation closes."""
    sent = state.get("_island", {}).get("sent_this_hour", {}).get(actor, 0)
    return max(0, state["settings"].get("messages", 2) - sent)


def seats_left(state):
    return max(0, state["settings"].get("fire_pit_seats", len(state["players"])) - len(state["rooms"][PUBLIC_ROOM]))


def _action_allowed(state, actor):
    _actor(state, actor)
    if state["clock"] >= state["settings"]["beats"]:
        raise ValueError("Island Time has ended.")
    if state["_island"]["stage"] != "actions":
        raise ValueError("Turns are over for this hour: it's time to socialize.")
    if actor in state["_island"]["actions"]:
        raise ValueError("A contestant may take only one turn per hour.")


def _claim(state, actor):
    state["_island"]["actions"].append(actor)


def _visible(state, convo, actor):
    if actor not in state["players"]:
        return False
    if convo["kind"] == "group":
        return actor in convo["people"]
    policy = state["_island"]["private_visibility"]
    if policy is None:
        return False
    return actor in convo["people"]  # Private words never go to a third person, including legacy saves.


def clock_text(state):
    """Island Time: 12 pm start, one hour per step (12 to 4 pm Quick, 12 to 6 pm Standard)."""
    from show_words import hour_text
    return hour_text(12 + min(state["clock"], state["settings"]["beats"]))


def is_last_hour(state):
    return state["clock"] == state["settings"]["beats"] - 1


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


# ---------- invitations: pending until the Socialize stage ----------

def _decline(state, convo, decliner):
    """An invitation that never became a conversation: the inviter gets the invitation back
    (not the turn), nobody's words are recorded, and the two may still meet later this Island Time."""
    state["convos"].remove(convo)
    inviter = convo["people"][0]
    for name in convo["charged"]:
        state["convos_left"][name] += 1
    pair = sorted(convo["people"])
    if pair in state["_island"]["met_pairs"]:
        state["_island"]["met_pairs"].remove(pair)
    if decliner != inviter:
        nudge(state, inviter, decliner, -1, "declined_my_invitation")
    _notice(state, "decline", [decliner] + [p for p in convo["people"] if p != decliner], convo["room"])


def _leave_invite(state, actor):
    """Leave & ...: turning down the invitation you received, as part of your own turn."""
    convo = pending_invite(state, actor)
    if convo is not None:
        _decline(state, convo, actor)


def stay(state, actor, leave=False):
    """Stay where you are. Invited? Staying keeps the chat on, unless you choose Leave & stay."""
    _action_allowed(state, actor)
    convo = pending_invite(state, actor)
    if convo is not None:
        if leave:
            _decline(state, convo, actor)
        else:
            convo["accepted"].append(actor)
    elif leave:
        raise ValueError("There is no invitation to leave.")
    _claim(state, actor)


def move(state, actor, destination):
    _action_allowed(state, actor)
    origin = room_of(state, actor)
    if destination not in ROOMS or destination == origin:
        raise ValueError("Choose another valid room.")
    if state["moves_left"][actor] <= 0:
        raise ValueError("No moves remain this Island Time.")
    if destination == PUBLIC_ROOM and seats_left(state) <= 0:
        raise ValueError("The Fire Pit is full.")
    _leave_invite(state, actor)
    state["rooms"][origin].remove(actor)
    state["rooms"][destination].append(actor)
    state["moves_left"][actor] -= 1
    _notice(state, "move", [actor], destination, origin=origin)
    _claim(state, actor)


def can_invite(state, actor, target, *, leaving=False):
    """The one eligibility rule for the human's buttons and the AI's menu alike."""
    if target == actor or target not in state["players"]:
        return False
    room = room_of(state, actor)
    if room == PUBLIC_ROOM or room_of(state, target) != room:
        return False
    if state["convos_left"][actor] <= 0:
        return False
    mine = private_of(state, actor)
    if mine is not None and not (leaving and mine is pending_invite(state, actor)):
        return False
    if mine is not None and target in mine["people"]:
        return False  # leaving one invitation to invite the same person makes no sense
    if private_of(state, target) is not None:
        return False  # already reserved for another chat
    if state["_island"]["quota_policy"] == "both" and state["convos_left"][target] <= 0:
        return False
    return sorted((actor, target)) not in state["_island"]["met_pairs"]


def start(state, actor, target):
    """Invite someone in your room to a private chat. Uses your turn now; your invitation is
    reserved now and spent when the chat begins (returned if it's turned down)."""
    _action_allowed(state, actor)
    _actor(state, target)
    if state["_island"]["quota_policy"] is None:
        raise MissingAgreement("Agree whether an invitation consumes the invitee's quota.")
    if room_of(state, actor) == PUBLIC_ROOM:
        raise ValueError("One-to-one conversations can start only in private rooms.")
    if not can_invite(state, actor, target, leaving=True):
        raise ValueError("Choose an available contestant in your room (once per pair each Island Time).")
    _leave_invite(state, actor)
    charged = (actor, target) if state["_island"]["quota_policy"] == "both" else (actor,)
    room = room_of(state, actor)
    convo = {
        "id": state["_island"]["next_id"], "round": state["round"], "clock": state["clock"],
        "kind": "private", "status": "pending", "room": room, "people": [actor, target],
        "accepted": [actor], "charged": list(charged),
        "lines": [], "last_speaker": None, "slots": [], "slot_index": 0, "sent": {},
        "lines_left": 0, "visible_to_player": False,
    }
    convo["visible_to_player"] = _visible(state, convo, HUMAN)
    state["_island"]["next_id"] += 1
    state["convos"].append(convo)
    state["_island"]["met_pairs"].append(sorted((actor, target)))
    for name in charged:
        state["convos_left"][name] -= 1
    _notice(state, "invite", [actor, target], room)
    _claim(state, actor)
    return convo


def answer_invite(state, actor, accept):
    """An invitation that arrived after your turn: say yes or no as the hour's talking begins.
    Answering never gives you another turn, and never uses your own invitation."""
    if state["_island"]["stage"] != "answers":
        raise ValueError("Invitations are answered when the talking begins.")
    convo = pending_invite(state, actor)
    if convo is None:
        raise ValueError("There is no invitation to answer.")
    if accept:
        convo["accepted"].append(actor)
    else:
        _decline(state, convo, actor)


# ---------- the Socialize stage ----------

def _begin(state, convo, slots):
    convo.update(status="active", slots=slots, slot_index=0, lines_left=len(slots),
                 sent=dict.fromkeys(convo["people"], 0))


def _begin_socializing(state):
    """Everyone has acted and every invitation is answered: the chats and the Fire Pit begin."""
    messages = state["settings"].get("messages", 2)
    for convo in [c for c in state["convos"] if c["kind"] == "private"]:
        a, b = convo["people"]
        _begin(state, convo, [a, b] * messages)  # the inviter opens; then back and forth
        nudge(state, b, a, 1, "started_conversation_with_me")  # only a chat that really happens counts
        _notice(state, "start", [a, b], convo["room"])
    seated = state["rooms"][PUBLIC_ROOM]
    if len(seated) >= 2:  # nobody talks to an empty fire
        order = [p for p in (state["_island"]["action_order"] or []) if p in seated]
        order += [p for p in seated if p not in order]
        convo = {
            "id": state["_island"]["next_id"], "round": state["round"], "clock": state["clock"],
            "kind": "group", "status": "pending", "room": PUBLIC_ROOM, "people": order[:],
            "accepted": order[:], "charged": [], "lines": [], "last_speaker": None,
            "visible_to_player": HUMAN in order,
        }
        state["_island"]["next_id"] += 1
        _begin(state, convo, order * messages)  # two passes round the fire, so people answer each other
        state["convos"].append(convo)


def _close(state, convo, reason="finished"):
    if convo["kind"] == "private":
        if reason != "left":
            _notice(state, reason, convo["people"], convo["room"])
        state["private_log"].append(conversation_view(convo))
    state["convos"].remove(convo)
    _queue_reads(state, convo)


def _queue_reads(state, convo):
    """A chat you were in just ended (anything was said): each other person in it gives THE ISLAND'S
    READ on you, one short line, and their feeling for you moves by -1, 0 or +1 (Julia's call).
    Done next, before anything else, by next_request's "read" step."""
    if HUMAN not in convo["people"] or not convo.get("lines") or not state["_island"].get("reads_on"):
        return  # reads_on: the engine has a reader to ask (island_engine sets it)
    due = state["_island"].setdefault("reads_due", [])
    for person in convo["people"]:
        if person != HUMAN and person in state["players"]:
            due.append({"actor": person, "convo_id": convo["id"], "kind": convo["kind"],
                        "room": convo["room"], "lines": convo["lines"][:]})


def submit_read(state, actor, result):
    """result: {"change": -1|0|1, "read": "<one short line>"}. Saved in state["island_reads"]."""
    due = state["_island"].get("reads_due") or []
    if not due or due[0]["actor"] != actor:
        raise ValueError("The engine is not waiting for this contestant's read.")
    change, text = result.get("change"), result.get("read")
    if type(change) is not int or change not in (-1, 0, 1) or not isinstance(text, str) or not text.strip():
        raise ValueError("A read needs a change of -1, 0 or 1 and one line.")
    task = due.pop(0)
    nudge(state, actor, HUMAN, change, "chat_read")
    state.setdefault("island_reads", []).append({
        "round": state["round"], "clock": state["clock"], "observer": actor, "convo_id": task["convo_id"],
        "room": task["room"], "change": change, "text": text.strip()})


def skip_read(state, actor):
    due = state["_island"].get("reads_due") or []
    if due and due[0]["actor"] == actor:
        due.pop(0)


def next_speaker(convo):
    """Whose speaking opportunity it is now (set by code; the AI only writes the words)."""
    if convo.get("status") != "active" or convo["slot_index"] >= len(convo["slots"]):
        raise ValueError("This conversation has no speaking opportunity left.")
    return convo["slots"][convo["slot_index"]]


def _text(text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("A spoken line must contain text.")
    return text.strip()


def _display(actor, names):
    if actor != HUMAN and actor not in names:
        raise ValueError("Missing show-name mapping.")
    return names.get(actor, actor)


def tag_event(state, kind, *, room=None, **meta):
    """Describe the event just added to state["events"] (what the player is shown): a unique id, when
    (round, hour), where (room) and what kind it is. The app files it beside the feed line, so Room
    history, "This hour here" and the Feed can sort by the event itself instead of by its words.
    kind: line (spoken), notice (who moved / invited), clock (a new hour), announce (Caesar and the
    game, for everyone). scope (for lines): public, private, watched (a juror's hidden camera),
    partner, vote_huddle or jury."""
    if not state.get("events"):
        return None
    state["_event_seq"] = state.get("_event_seq", 0) + 1
    row = {"at": len(state["events"]) - 1, "id": state["_event_seq"], "kind": kind,
           "round": state.get("round", 0), "clock": state.get("clock"), "room": room}
    row.update(meta)
    state.setdefault("event_meta", []).append(row)
    return row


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
    if kind == "invite":
        return f"{people[0]} invites {people[1]} to a private chat at the {room}."
    if kind == "decline":
        return f"{people[0]} turns down the private chat with {people[1]} at the {room}."
    if kind == "start":
        return f"{people[0]} pulls {people[1]} aside at the {room}."
    if kind == "leave":
        return f"{people[0]} leaves the conversation with {people[1]} at the {room}."
    if kind == "finished":
        return f"{people[0]} and {people[1]} finish their conversation at the {room}."
    if kind == "time_up":  # older recordings
        return f"Island Time ends; {people[0]} and {people[1]}'s conversation at the {room} stops."
    raise ValueError("Unknown action notice.")


def conversation_line(state, convo, actor, text, names):
    """One speaking opportunity: a message, or PASS (say nothing), or END (walk out of a private chat).
    Each message counts against the speaker's 2 for this hour; passing and ending cost nothing."""
    if convo not in state["convos"] or convo.get("status") != "active" or state["clock"] >= state["settings"]["beats"]:
        raise ValueError("The conversation is not active.")
    if actor != next_speaker(convo):
        raise ValueError("It isn't this contestant's turn to speak.")
    choice = text.strip() if isinstance(text, str) else None  # exact PASS / END only: a typed "pass" is words
    if choice == END:
        if convo["kind"] != "private":
            raise ValueError("Only a private chat can be ended early.")
        for person in convo["people"]:
            if person != actor:
                nudge(state, person, actor, -1, "left_conversation")
        _notice(state, "leave", [actor] + [p for p in convo["people"] if p != actor], convo["room"])
        _close(state, convo, reason="left")
        return None
    if choice == PASS or text is None:
        convo["slot_index"] += 1
        convo["lines_left"] = len(convo["slots"]) - convo["slot_index"]
        if convo["slot_index"] >= len(convo["slots"]):
            _close(state, convo)
        return None
    if convo["sent"].get(actor, 0) >= state["settings"].get("messages", 2) or not messages_left(state, actor):
        raise ValueError("No messages left this hour.")
    if convo["kind"] == "private" and state["_island"]["private_visibility"] is None:
        raise MissingAgreement("Agree private-room visibility before recording private lines.")
    listeners = convo["people"][:]  # the Fire Pit: everyone seated there; a private chat: the two of them
    message = f"{_display(actor, names)}: {_text(text)}"
    convo["lines"].append(message)
    convo["last_speaker"] = actor
    convo["sent"][actor] = convo["sent"].get(actor, 0) + 1
    hour = state["_island"].setdefault("sent_this_hour", {})
    hour[actor] = hour.get(actor, 0) + 1
    convo["slot_index"] += 1
    convo["lines_left"] = len(convo["slots"]) - convo["slot_index"]
    if convo["kind"] == "group":
        state["transcript"].append(message)
    for person in listeners:
        state["_heard"][person].append(message)
    record_dialogue(state, actor, _text(text), "room" if convo["kind"] == "group" else "private",
                    listeners, room=convo["room"], convo=convo)
    if convo["slot_index"] >= len(convo["slots"]):
        _close(state, convo)
    return message


def advance_beat(state):
    if state["clock"] >= state["settings"]["beats"]:
        raise ValueError("Island Time has already ended.")
    if set(state["_island"]["actions"]) != set(state["players"]):
        raise ValueError("Each active contestant must take their turn before the hour ends.")
    if state["convos"]:
        raise ValueError("Finish this hour's invitations and conversations before advancing.")
    # Where everyone was at the end of this hour, so a replay can draw the real map (replay.rooms_at)
    state.setdefault("room_snapshots", []).append(
        {"round": state.get("round"), "clock": state["clock"], "rooms": {room: list(people) for room, people in state["rooms"].items()}})
    state["clock"] += 1
    state["_island"]["actions"] = []
    state["_island"]["sent_this_hour"] = {}  # messages come back each hour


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
        "immune_pairs": list(state.get("immune_pairs") or []),  # public: who can't be voted out this round
        "transcript": state["_heard"][actor],
        "convos": [conversation_view(convo) for convo in visible],
        "opinions": {actor: state["opinions"].get(actor, {})},
        "notes": {actor: state["notes"].get(actor, [])},
        "confessionals": {actor: "" if state.get("features", {}).get("detection") else state.get("confessionals", {}).get(actor, "")},
        "moves_left": {actor: state["moves_left"][actor]},
        "convos_left": {actor: state["convos_left"][actor]},
        "messages_left": {actor: messages_left(state, actor)},
        "action_options": action_options(state, actor),
        "immune_pairs": state.get("immune_pairs", []),
    })


def action_options(state, actor):
    """The legal turn for this contestant right now, from the same rules the engine enforces.
    invited_by: who invited them (their turn then offers Stay in conversation / Leave & ...)."""
    _actor(state, actor)
    active = (state["clock"] < state["settings"]["beats"] and state["_island"]["stage"] == "actions"
              and actor not in state["_island"]["actions"])
    room = room_of(state, actor)
    invite = pending_invite(state, actor) if active else None
    moves = []
    if active and state["moves_left"][actor] > 0:
        moves = [other for other in ROOMS if other != room and (other != PUBLIC_ROOM or seats_left(state) > 0)]
    targets = []
    if active and state["_island"]["quota_policy"] is not None:
        targets = [t for t in state["rooms"][room] if can_invite(state, actor, t, leaving=True)]
    return {
        "stay": active,
        "move_to": moves,
        "start_with": targets,
        "invited_by": invite["people"][0] if invite else None,
        "leave": invite is not None,  # Leave & stay
    }


def earlier_room_talk(state, convo, limit=None):
    """The Fire Pit's earlier talk, every round so far (nothing resets between rounds), for continuity:
    [{"speaker", "text", "heard_by", "round", "clock"}], oldest first. heard_by: who in THIS
    conversation actually heard that line (they were there then), so nobody recalls talk they missed.
    Only public Fire Pit lines; private chats never come along. limit: the latest lines only (None: all)."""
    if convo is None or convo.get("kind") != "group":
        return []
    out, now = [], (state.get("round", 0), state.get("clock", 0))
    for row in state.get("dialogue_log") or []:
        # (the Fire Pit's talk is logged with scope "room"; "public" kept for older records)
        if (row.get("room") != convo.get("room") or row.get("scope") not in ("room", "public")
                or row.get("clock") is None or (row.get("round", 0), row["clock"]) >= now):
            continue
        heard_by = [p for p in convo["people"] if p in (row.get("listeners") or []) or p == row.get("speaker")]
        if heard_by:
            out.append({"speaker": row["speaker"], "text": row["text"], "heard_by": heard_by,
                        "round": row.get("round"), "clock": row.get("clock")})
    return out[-limit:] if limit else out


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
    # the Fire Pit's earlier hours this afternoon, so a conversation picks up where it left off
    view["earlier_here"] = [row for row in earlier_room_talk(state, convo) if actor in row["heard_by"]]
    return view


def next_request(state):
    """Pure scheduler: request a turn, an invitation answer, a line, a reflection, or completion.

    These are engine-owned requests. They do not prescribe the external AI's
    return format. A team-agreed adapter must translate AI output first.
    """
    control = state["_island"]
    if control.get("reads_due"):  # a chat with you just ended: their read on you comes first
        task = control["reads_due"][0]
        return {"kind": "read", "actor": task["actor"], "convo_id": task["convo_id"]}
    while True:
        stage = control["stage"]
        if stage == "actions":
            if is_last_hour(state) and control.get("last_call_clock") != state["clock"]:
                return {"kind": "last_call"}  # until announce_last_call() says it was delivered
            if control.get("action_order") is None:
                policy = state.get("popularity_policy", {})
                control["action_order"] = action_order(state["opinions"], state["players"], **policy)
            index = control["action_index"]
            if index < len(control["action_order"]):
                return {"kind": "action", "actor": control["action_order"][index]}
            control["stage"] = "answers"
        elif stage == "answers":
            waiting = next((c for c in state["convos"] if c["status"] == "pending"
                            and c["kind"] == "private" and c["people"][1] not in c["accepted"]), None)
            if waiting is not None:
                return {"kind": "answer", "actor": waiting["people"][1], "convo_id": waiting["id"]}
            _begin_socializing(state)
            control["stage"] = "lines"
        elif stage == "lines":
            convo = next((c for c in state["convos"] if c["status"] == "active"), None)
            if convo is not None:
                return {"kind": "line", "actor": next_speaker(convo), "convo_id": convo["id"]}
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
            raise ValueError("Unknown Island Time scheduler stage.")


def announce_last_call(state):
    """Caesar has announced the final hour: the scheduler moves on to its turns."""
    if not is_last_hour(state):
        raise ValueError("It isn't the last hour.")
    state["_island"]["last_call_clock"] = state["clock"]


def submit_action(state, actor, action, names):
    """Apply an engine-normalized turn after external decoding.

    Internal schema: {'kind': 'stay'|'move'|'start', ...}. move adds room; start adds target;
    stay may add leave=True (Leave & stay: turn down the invitation you received).
    Moving or inviting someone else while invited turns that invitation down too.
    """
    request = next_request(state)
    if request != {"kind": "action", "actor": actor}:
        raise ValueError("The engine is not waiting for this actor's turn.")
    if not isinstance(action, dict):
        raise ValueError("Decode the action into the engine schema first.")
    kind = action.get("kind")
    if kind == "stay":
        stay(state, actor, leave=bool(action.get("leave")))
    elif kind == "move":
        move(state, actor, action.get("room"))
    elif kind == "start":
        start(state, actor, action.get("target"))
    else:
        raise ValueError("Unsupported action: a turn is stay, move or start a private chat.")
    state["_island"]["action_index"] += 1


def submit_answer(state, actor, accept):
    request = next_request(state)
    if request.get("kind") != "answer" or request.get("actor") != actor:
        raise ValueError("The engine is not waiting for this answer.")
    answer_invite(state, actor, bool(accept))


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