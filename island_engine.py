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


def _show_line(state, message, room):
    spectator = island.HUMAN in state["cast"] and island.HUMAN not in state["players"]
    if (spectator and room == "Fire Pit") or (island.HUMAN in state["players"] and island.room_of(state, island.HUMAN) == room):
        state["events"].append(message)


def _batch(state, services, convo, actor):
    """Generate hidden AI dialogue once; publish/hear it one line at a time."""
    if _missing(services, "island_offscreen", "decode_island_offscreen"):
        return False
    # A batch gets only this conversation's shared spoken history, never
    # either character's private history or the full public transcript.
    shared = island.dialogue_view(state, actor, convo)
    shared["notes"] = {}
    shared["confessionals"] = {}
    shared["opinions"] = {}
    shared["memory"] = {}  # one call writes BOTH people's lines, so neither one's private notepad goes in
    raw = _call(services["island_offscreen"], island.conversation_view(convo), shared)
    lines = _call(services["decode_island_offscreen"], raw)
    if not isinstance(lines, list) or len(lines) != convo["lines_left"]:
        raise ValueError("Decode off-screen dialogue into exactly the remaining number of lines.")
    expected = island.next_speaker(convo)
    checked = []
    for line in lines:
        if not isinstance(line, dict) or line.get("speaker") != expected:
            raise ValueError("Off-screen lines must strictly alternate the actual participants.")
        checked.append({"speaker": expected, "text": island._text(line.get("text"))})
        expected = next(name for name in convo["people"] if name != expected)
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

    old_clock = state["clock"]
    request = island.next_request(state)
    flush_notices(state, services["names"])
    if state["clock"] != old_clock:
        state["events"].append("Island time: " + island.clock_text(state))
        if island.is_freeze_beat(state) and not state.get("features", {}).get("starting_rooms"):
            state["events"].append("Final beat: no new actions. Finishing existing conversations.")
    kind = request["kind"]
    if kind == "last_call":
        import game, random, show_words
        game.public_line(state, "Caesar", random.choice(show_words.CAESAR_LINES["last_call"]))
        return state
    if kind == "done":
        phase = "notebook" if state.get("features", {}).get("detection") else "confessionals"
        state.update(phase=phase, turn_index=0, waiting_for=None)
        state["events"].append("Island Time has ended. Private reflections are complete.")
        return state

    spectator = island.HUMAN in state["cast"] and island.HUMAN not in state["players"]
    if spectator and state.get("features", {}).get("detection") and request["kind"] in ("action", "line"):
        if state["_island"].get("spectator_clock") != state["clock"]:
            if not provided:
                state["waiting_for"] = "jury_watch"
                return state
            if player_input is not True:
                raise ValueError("A juror can only continue watching Island Time.")
            state["_island"]["spectator_clock"] = state["clock"]
            state["waiting_for"] = None
            provided = False
    actor = request["actor"]
    if actor == island.HUMAN and not provided:
        state["waiting_for"] = "island_action" if kind == "action" else "island_line"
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
            if isinstance(action, dict) and action.get("kind") == "speak":
                if _missing(services, "island_line"):
                    return _blocked(state, "Waiting for the Island Hour dialogue adapter.")
                action = dict(action)
                action["text"] = _call(services["island_line"], actor, None, island.dialogue_view(state, actor))
        room = island.room_of(state, actor)
        island.submit_action(state, actor, action, services["names"])
        if action["kind"] == "speak":
            _show_line(state, state["transcript"][-1], room)

    elif kind == "line":
        convo = next(c for c in state["convos"] if c["id"] == request["convo_id"])
        visible = island._visible(state, convo, island.HUMAN)
        room = convo["room"]
        if actor == island.HUMAN:
            text = player_input
        else:
            if "_pending_lines" not in convo and not visible and room != "Fire Pit":
                if not _batch(state, services, convo, actor):
                    return _blocked(state, "Waiting for agreed off-screen conversation adapters.")
            if convo.get("_pending_lines"):
                line = convo["_pending_lines"][0]
                if line["speaker"] != actor:
                    raise ValueError("Cached dialogue does not match the next speaker.")
                text = line["text"]
            else:
                if _missing(services, "island_line"):
                    return _blocked(state, "Waiting for the Island Hour dialogue adapter.")
                text = _call(services["island_line"], actor, island.conversation_view(convo), island.dialogue_view(state, actor, convo))
        message = island.submit_line(state, actor, text, services["names"])
        if convo.get("_pending_lines"):
            convo["_pending_lines"].pop(0)
        if visible:
            state["events"].append(message)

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
