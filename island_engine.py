"""Bridge Island Hour requests to explicitly configured team adapters.

Published team adapters are configured by game.load_services(). Optional
overrides keep the engine testable. All adapter views exclude other secrets.
"""

import io
from contextlib import redirect_stdout

import island


def _blocked(state, reason):
    state["blocked_reason"] = reason
    return state


def _missing(services, *keys):
    return any(not callable(services.get(key)) for key in keys)


def _call(callback, *arguments):
    """Adapters return data; their diagnostic prints must not leak private context."""
    with redirect_stdout(io.StringIO()):
        return callback(*arguments)


def is_spectator(state):
    return island.HUMAN in state["cast"] and island.HUMAN not in state["players"]


def watched_room(state):
    """The room a juror is watching this hour (the Fire Pit until they pick one)."""
    return state["_island"].get("spectator_room") or "Fire Pit"


def _juror_sees(state, message, room=None, convo=None):
    """A juror watching a room hears what's said there, like a hidden camera. Nobody on the island
    knows: the line's listeners, the AI memories and every prompt stay exactly as they were. Only the
    player's own feed, their memory and the record (for the replay and reveal) mark it as watched."""
    state["events"].append(message)
    island.tag_event(state, "line", room=room, scope="watched", convo=(convo or {}).get("id"),
                     convo_kind=(convo or {}).get("kind"), people=list((convo or {}).get("people") or []))
    state.setdefault("_heard", {}).setdefault(island.HUMAN, []).append(message)
    if state.get("dialogue_log"):
        state["dialogue_log"][-1]["watched"] = True


def _hidden(state, convo):
    """A conversation the player isn't part of: written in one AI call, shown (if at all) line by line."""
    return not island._visible(state, convo, island.HUMAN)


def _batch(state, services, convo, actor):
    """Generate hidden AI dialogue once; publish/hear it one speaking opportunity at a time.
    Each opportunity comes back as words, None (they pass) or island.END (they walk out)."""
    if _missing(services, "island_offscreen", "decode_island_offscreen"):
        return False
    # A batch gets only this conversation's shared spoken history, never
    # either character's private history or the full public transcript.
    shared = island.dialogue_view(state, actor, convo)
    shared["notes"] = {}
    shared["confessionals"] = {}
    shared["opinions"] = {}
    shared["memory"] = {}  # one call writes EVERYONE's lines, so nobody's private notepad goes in
    # ...but the Fire Pit's earlier public talk this afternoon does, marked with who heard each line,
    # so the people still sitting there carry the conversation on
    shared["earlier_here"] = island.earlier_room_talk(state, convo)
    raw = _call(services["island_offscreen"], island.conversation_view(convo), shared)
    lines = _call(services["decode_island_offscreen"], raw)
    order = convo["slots"][convo["slot_index"]:]
    if not isinstance(lines, list) or len(lines) != len(order):
        raise ValueError("Decode off-screen dialogue into exactly one entry per speaking opportunity.")
    checked = []
    for expected, line in zip(order, lines):
        if not isinstance(line, dict) or line.get("speaker") != expected:
            raise ValueError("Off-screen lines must follow the conversation's speaking order.")
        text = line.get("text")
        checked.append({"speaker": expected, "text": None if text is None else (island.END if text == island.END else island._text(text))})
    convo["_pending_lines"] = checked
    return True


def flush_notices(state, names):
    """Deliver each notice once, only to observers allowed to see the activity."""
    from casting_board import human_can_see
    rows = state.get("action_notices", [])
    cursor = state.get("_notice_cursor", 0)
    for row in rows[cursor:]:
        message = "Island: " + island.notice_text(row, names)
        for person in row["visible_to"]:
            if person in state.get("_heard", {}):
                state["_heard"][person].append(message)
        visible_to_human = human_can_see(state, row)
        if visible_to_human and island.HUMAN not in row["visible_to"]:
            state.setdefault("_heard", {}).setdefault(island.HUMAN, []).append(message)
        if visible_to_human:
            state["events"].append(message)
            island.tag_event(state, "notice", room=row["room"], origin=row.get("origin"), notice=row["kind"],
                             people=list(row.get("people") or []), round=row.get("round"), clock=row.get("clock"))
    state["_notice_cursor"] = len(rows)


def advance(state, services, player_input, provided):
    result = _advance(state, services, player_input, provided)
    flush_notices(state, services["names"])
    return result


def _advance(state, services, player_input, provided):
    policies = state["_island"]
    if policies["private_visibility"] is None or policies["quota_policy"] is None:
        return _blocked(state, "Agree private-room visibility and invitation quotas before enabling Island Hour.")
    supported = services.get("team_private_visibility")
    if supported is not None and policies["private_visibility"] != supported:
        return _blocked(state, "Align team dialogue prompts before enabling room-wide private visibility.")

    state["_island"]["reads_on"] = callable(services.get("island_read"))  # THE ISLAND'S READ after your chats
    old_clock = state["clock"]
    request = island.next_request(state)
    flush_notices(state, services["names"])
    if state["clock"] != old_clock:
        state["events"].append("Island Time: " + island.clock_text(state))
        island.tag_event(state, "clock")
    kind = request["kind"]
    if kind == "last_call":
        import game, random, show_words
        game.public_line(state, "Caesar", random.choice(show_words.CAESAR_LINES["last_call"]))
        island.tag_event(state, "announce")
        island.announce_last_call(state)
        return state
    if kind == "done":
        phase = "notebook" if state.get("features", {}).get("detection") else "confessionals"
        state.update(phase=phase, turn_index=0, waiting_for=None)
        state["events"].append("Island Time has ended. Private reflections are complete.")
        island.tag_event(state, "announce")
        return state

    spectator = is_spectator(state)
    if spectator and state.get("features", {}).get("detection") and request["kind"] in ("action", "answer", "line"):
        if state["_island"].get("spectator_clock") != state["clock"]:
            if not provided:
                state["waiting_for"] = "jury_watch"
                return state
            # A juror picks a room to watch each hour (True keeps watching the same one).
            # They can't move anyone, talk, or be seen: it changes nothing on the island.
            if player_input is not True and player_input not in island.ROOMS:
                raise ValueError("A juror can only pick a room to watch.")
            if player_input in island.ROOMS:
                state["_island"]["spectator_room"] = player_input
            state["_island"]["spectator_clock"] = state["clock"]
            state["waiting_for"] = None
            provided = False
    actor = request["actor"]
    if actor == island.HUMAN and not provided:
        state["waiting_for"] = {"action": "island_action", "answer": "island_answer"}.get(kind, "island_line")
        return state
    if actor != island.HUMAN and provided:
        raise ValueError("The engine is not waiting for a human Island Hour turn.")

    if kind == "action":
        if actor == island.HUMAN:
            action = player_input
        else:
            if _missing(services, "island_action", "decode_island_action"):
                return _blocked(state, "Waiting for agreed choose_action and action-decoder adapters.")
            raw = _call(services["island_action"], actor, island.agent_view(state, actor))
            action = _call(services["decode_island_action"], raw)
        island.submit_action(state, actor, action, services["names"])

    elif kind == "answer":
        convo = next(c for c in state["convos"] if c["id"] == request["convo_id"])
        if actor == island.HUMAN:
            accept = bool(player_input)
        else:
            answer = services.get("island_answer")
            accept = True if not callable(answer) else bool(_call(answer, actor, island.conversation_view(convo),
                                                                    island.agent_view(state, actor)))
        island.submit_answer(state, actor, accept)

    elif kind == "line":
        convo = next(c for c in state["convos"] if c["id"] == request["convo_id"])
        visible = island._visible(state, convo, island.HUMAN)
        room = convo["room"]
        if actor == island.HUMAN:
            text = player_input
        else:
            if "_pending_lines" not in convo and _hidden(state, convo):
                _batch(state, services, convo, actor)
                # (without a batch writer, a hidden conversation is written one line at a time, like
                # one you're in: each speaker in their own call, with only their own memory)
            if convo.get("_pending_lines"):
                line = convo["_pending_lines"][0]
                if line["speaker"] != actor:
                    raise ValueError("Cached dialogue does not match the next speaker.")
                text = line["text"]
            else:
                if _missing(services, "island_line"):
                    return _blocked(state, "Waiting for the Island Time dialogue adapter.")
                text = _call(services["island_line"], actor, island.conversation_view(convo), island.dialogue_view(state, actor, convo))
        message = island.submit_line(state, actor, text, services["names"])
        if convo.get("_pending_lines"):
            convo["_pending_lines"].pop(0)
        if message is not None:
            if visible:
                state["events"].append(message)
                island.tag_event(state, "line", room=room, scope="public" if convo["kind"] == "group" else "private",
                                 convo=convo["id"], convo_kind=convo["kind"], people=list(convo["people"]), speaker=actor)
            elif is_spectator(state) and room == watched_room(state):
                _juror_sees(state, message, room=room, convo=convo)
                convo["visible_to_player"] = True  # the reveal won't list it as missed
                for row in state.get("private_log", []):  # the chat may have just finished
                    if row.get("id") == convo.get("id") and row.get("round") == convo.get("round"):
                        row["visible_to_player"] = True

    elif kind == "read":  # THE ISLAND'S READ: one person's take on you after your chat with them
        task = state["_island"]["reads_due"][0]
        reader = services.get("island_read")
        result = None
        if callable(reader):
            try:
                result = _call(reader, actor, island.agent_view(state, actor), task["lines"])
                island.submit_read(state, actor, result)
            except (ValueError, TypeError, KeyError, AttributeError):
                result = None
        if result is None or (state["_island"].get("reads_due") or [{}])[0] is task:
            island.skip_read(state, actor)  # no reader, or a bad reply: the game goes on without it

    elif kind == "reflection":
        if _missing(services, "island_reflect", "decode_island_reflection"):
            return _blocked(state, "Waiting for agreed opinion-reflection and decoder adapters.")
        for _ in range(2):
            raw = _call(services["island_reflect"], actor, island.agent_view(state, actor))
            try:
                result = _call(services["decode_island_reflection"], raw)
                island.submit_reflection(state, actor, result)
                break
            except ValueError:
                continue
        else:
            island.skip_reflection(state, actor)
            state["events"].append("An invalid private reflection was skipped after one retry.")
    else:
        raise ValueError("Unsupported Island Hour request.")

    state["waiting_for"] = None
    return state
