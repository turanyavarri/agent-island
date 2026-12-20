"""Private round chats, human detection, notebook windows and jury deliberation."""
from copy import deepcopy
from contextlib import redirect_stdout
import io
import random

import island

HUMAN = "You"
PHASES = {"vote_huddle", "partner_chat", "notebook", "final_guesses", "jury_deliberation"}


def own_view(state, actor):
    """One actor's context, with no guesses, coaching, notebook or other secrets."""
    return {"notes": {actor: deepcopy(state.get("notes", {}).get(actor, []))},
            "opinions": {actor: deepcopy(state.get("opinions", {}).get(actor, {}))},
            "transcript": state.get("_heard", {}).get(actor, state["transcript"])[:],
            # public facts, so the agent knows who's still in and who's immune THIS round
            "round": state.get("round"), "players": list(state.get("players") or []),
            "pairs": deepcopy(state.get("pairs") or []), "immune_pairs": list(state.get("immune_pairs") or [])}


def call(callback, *args, **kwargs):
    with redirect_stdout(io.StringIO()):
        return callback(*args, **kwargs)


def seed_opinions(state):
    for actor in state["players"]:
        state.setdefault("_heard", {}).setdefault(actor, state["transcript"][:])
        if actor != HUMAN and actor not in state.setdefault("opinions", {}):
            row = {other: 0 for other in random.sample(state["cast"], len(state["cast"])) if other != actor}
            partner = next((other for pair in state["pairs"] if actor in pair for other in pair if other != actor), None)
            if partner is not None:
                row[partner] = 2
            state["opinions"][actor] = row


def start_social(state, services):
    import game
    if services.get("partner_line") and state.get("island_mode"):
        seed_opinions(state)
        state["_pair_chat"] = {"queue": random.sample(state["pairs"], len(state["pairs"])),
                               "index": 0, "current": None, "stage": "partner"}
        game.move_to(state, "partner_chat")
    else:
        enter_island(state, services)


def enter_island(state, services):
    import game
    island.prepare(state, state["island_mode"], **state["island_policies"])
    game.move_to(state, "island_hour")
    if state.get("features", {}).get("starting_rooms"):
        import show_words
        game.public_line(state, "Caesar", random.choice(show_words.CAESAR_LINES["starting_rooms"]))


def chat_line(state, convo, actor, text, services, audience):
    import game
    if convo["kind"] in ("partner", "vote_huddle"):
        if actor not in convo["people"]:
            raise ValueError("Only this pair may speak in their private chat.")
        audience = convo["people"][:]
    text = game.checked_text(text)
    message = f"{game.show(actor, services['names'])}: {text}"
    convo["lines"].append(message)
    convo["listeners"] = audience[:]
    if convo["kind"] == "jury_debate":
        game.public_line(state, game.show(actor, services["names"]), text)
        state["dialogue_log"][-1]["clock"] = None
        return
    for observer in audience:
        state.setdefault("_heard", {}).setdefault(observer, state["transcript"][:]).append(message)
    island.record_dialogue(state, actor, text, "private" if convo["kind"] in ("partner", "vote_huddle") else "jury", audience, room=convo["kind"], convo=convo)
    state["dialogue_log"][-1]["clock"] = None
    if HUMAN in audience:
        state["events"].append(message)
        island.tag_event(state, "line", scope=convo["kind"], convo=convo.get("id"), convo_kind=convo["kind"],
                         people=list(convo["people"]), speaker=actor, clock=None)
    elif convo["kind"] in ("partner", "vote_huddle") and set(convo["people"]) == set(state.get("_pair_chat", {}).get("listen") or []):
        # A juror listening in, invisibly: only the player's own feed, memory and the record change.
        state["events"].append(message)
        island.tag_event(state, "line", scope="watched", convo=convo.get("id"), convo_kind=convo["kind"],
                         people=list(convo["people"]), speaker=actor, clock=None)
        state.setdefault("_heard", {}).setdefault(HUMAN, []).append(message)
        state["dialogue_log"][-1]["watched"] = True
        convo["visible_to_player"] = True  # the reveal won't list it as missed


def is_juror(state):
    return HUMAN in state.get("cast", []) and HUMAN not in state.get("players", [])


def advance_chat(state, services, supplied, value):
    import game
    control = state["_pair_chat"]
    stage = control["stage"]
    if (stage in ("partner", "vote_huddle") and "listen" not in control and is_juror(state)
            and state.get("features", {}).get("detection")):
        # From the jury box, the player may listen in on one pair's strategy chat (at the start of a
        # round) and one pair's check-in (before the vote), or skip
        if game.need_input(state, "jury_listen", value):
            return
        if value is not None and (type(value) is not int or not 0 <= value < len(state["pairs"])):
            raise ValueError("Pick a pair to listen to, or none.")
        control["listen"] = sorted(state["pairs"][value]) if value is not None else []
        state["waiting_for"] = None
        return
    if control["index"] == len(control["queue"]):
        if stage == "vote_huddle":
            game.move_to(state, "vote")
            state["votes"] = {}
            state["events"].append(game.BALLOT_HEADING)  # so the list doesn't read as part of the chat
            state["events"].append(game.format_pairs(state["pairs"], services["names"]))
            return
        if stage == "partner":
            enter_island(state, services)
            return
        if stage == "jury_pair" and state.get("island_mode") == "standard" and len(control["queue"]) > 1:
            people = [row["person"] for row in state["jury_spokespeople"]]
            control.update(queue=[people], index=0, current=None, stage="jury_debate")
        else:
            game.move_to(state, "jury_vote")
            return
    if control["current"] is None:
        people = random.sample(list(control["queue"][control["index"]]), 2)
        if HUMAN in people and control["stage"] == "partner" and state.get("round") == 1:
            # The very first partner chat: the human knows nobody yet, so the partner opens.
            # After that it's a coin flip, so sometimes the human comes in with their own news.
            people = [p for p in people if p != HUMAN] + [HUMAN]
        control["current"] = {"people": people, "lines": [], "round": state["round"],
                              "kind": control["stage"], "id": len(state.setdefault("pair_chats", [])) + 1}
    convo = control["current"]
    if stage == "vote_huddle" and HUMAN in convo["people"] and "accepted" not in convo:
        if game.need_input(state, "vote_huddle", value):
            return
        if type(value) is not bool:
            raise ValueError("Choose whether to join the pre-vote chat.")
        convo["accepted"] = value
        state["waiting_for"] = None
        if value:
            return
        convo["skipped"] = True
        state.setdefault("pair_chats", []).append(deepcopy(convo))
        control.update(index=control["index"] + 1, current=None)
        return
    if len(convo["lines"]) == 4:
        if control["stage"] == "jury_pair":
            result = call(services["pick_spokesperson"], convo["people"][:], convo["lines"][:])
            if not isinstance(result, dict) or result.get("spokesperson") not in convo["people"]:
                raise ValueError("Spokesperson must belong to the jury pair.")
            # Keep the raw explanation private; public text cannot quote the pair talk.
            person = result["spokesperson"]
            state.setdefault("jury_spokespeople", []).append({"person": person, "pair": convo["people"][:]})
            if state.get("island_mode") == "standard":
                game.public_line(state, "Caesar", f"{game.show(person, services['names'])}, you'll speak for your pair.")
        state.setdefault("pair_chats", []).append(deepcopy(convo))
        control["index"] += 1
        control["current"] = None
        return
    actor = convo["people"][len(convo["lines"]) % 2]
    kind = "vote_huddle_line" if stage == "vote_huddle" else "partner_line" if stage == "partner" else "jury_line"
    if actor == HUMAN:
        if game.need_input(state, kind, value):
            return
        if stage == "vote_huddle" and value == "/skip":
            convo["skipped"] = True
            state.setdefault("pair_chats", []).append(deepcopy(convo))
            control.update(index=control["index"] + 1, current=None)
            state["waiting_for"] = None
            return
        text = game.checked_text(value)
    else:
        if supplied:
            raise ValueError("Not waiting for this participant's input.")
        if control["stage"] in ("partner", "vote_huddle"):
            text = call(services["partner_line"], actor, deepcopy(convo), own_view(state, actor))
        else:
            pitches = list(state["final_pitches"].values())
            own_pair_lines = next((row["lines"] for row in state.get("pair_chats", [])
                                   if row["kind"] == "jury_pair" and actor in row["people"]), [])
            text = call(services["deliberation_line"], actor, deepcopy(convo), own_view(state, actor),
                        deepcopy(state["pairs"]), pitches,
                        "pair" if control["stage"] == "jury_pair" else "spokespeople", own_pair_lines[:])
    audience = convo["people"][:]
    if control["stage"] not in ("partner", "vote_huddle"):
        audience = list(dict.fromkeys(audience + [p for pair in state["pairs"] for p in pair]))
        if control["stage"] == "jury_debate":
            audience = state["cast"][:]
    chat_line(state, convo, actor, text, services, audience)
    state["waiting_for"] = None


def start_jury(state):
    import game
    pairs = [row["eliminated"][:] for row in state["round_history"]]
    state["_pair_chat"] = {"queue": pairs, "index": 0, "current": None, "stage": "jury_pair"}
    state["jury_spokespeople"] = []
    game.move_to(state, "jury_deliberation")


def collect_guess(state, services, actor, kind):
    key = {"round": state["round"], "guesser": actor, "kind": kind}
    required = state.setdefault("required_guesses", [])
    if key not in required:
        required.append(key)
    records = state.setdefault("human_guesses", [])
    if any(all(row.get(k) == v for k, v in key.items()) for row in records):
        return
    heard = state.get("_heard", {}).get(actor, state["transcript"])[:]
    raw = call(services["guess_human"], actor, heard, state["cast"][:], state["round"], kind,
               state.get("notes", {}).get(actor, [])[:])
    valid = (isinstance(raw, dict) and all(raw.get(k) == v for k, v in key.items())
             and isinstance(raw.get("why", ""), str) and raw.get("guess") in state["cast"]
             and raw.get("guess") != actor)
    import game
    game.output_check(state, "human_guess", valid)
    records.append({**key, "guess": raw["guess"] if valid else None,
                    "why": raw.get("why", "").strip() if valid else ""})
    if kind == "confessional":
        state["confessionals"][actor] = records[-1]["why"]


def confessionals(state, services):
    import game
    people = [person for person in state["players"] if person != HUMAN]
    index = state["turn_index"]
    collect_guess(state, services, people[index], "confessional")
    state["turn_index"] += 1
    if state["turn_index"] == len(people):
        if services.get("partner_line") and state.get("island_mode"):
            state["_pair_chat"] = {"queue": random.sample(state["pairs"], len(state["pairs"])),
                                   "index": 0, "current": None, "stage": "vote_huddle"}
            game.move_to(state, "vote_huddle")
        else:
            game.move_to(state, "vote")
            state["votes"] = {}
            state["events"].append(game.BALLOT_HEADING)  # so the list doesn't read as part of the chat
            state["events"].append(game.format_pairs(state["pairs"], services["names"]))


def advance(state, services, value):
    import game
    if state["phase"] in ("partner_chat", "vote_huddle", "jury_deliberation"):
        advance_chat(state, services, value is not game.NO_INPUT, value)
    elif state["phase"] == "notebook":
        if game.need_input(state, "notebook", value):
            return
        from notebook import save_player_notebook
        save_player_notebook(state, value)
        game.move_to(state, "confessionals")
    elif state["phase"] == "final_guesses":
        people = [person for person in state["cast"] if person != HUMAN]
        collect_guess(state, services, people[state["turn_index"]], "final")
        state["turn_index"] += 1
        if state["turn_index"] == len(people):
            # Exact expected slots are supplied; duplicates cannot hide missing guesses.
            expected = state["required_guesses"]
            matched = [row for row in state["human_guesses"]
                       if {k: row[k] for k in ("round", "guesser", "kind")} in expected]
            named = services["human_ever_named"](matched, HUMAN, expected=len(expected))
            state["human_named"] = named
            state["secret_win"] = named is False
            if state["secret_win"]:
                state["winner"] = (HUMAN,)
            import show_words
            game.public_line(state, "Caesar", show_words.secret_win_line(named, game.show(HUMAN, services["names"])))
            finish(state, services)


def finish(state, services=None):
    import game
    from reveal import build_reveal
    game.move_to(state, "finished")
    state["reveal_data"] = build_reveal(state)
    explain = (services or {}).get("explain_calls")
    if callable(explain) and not state.get("caesar_reasons"):  # CAESAR'S REASONS, for the reveal
        try:
            state["caesar_reasons"] = [{k: v for k, v in row.items() if not k.startswith("_")} for row in explain(state)]
        except Exception:  # the reveal never waits on this; the page says he kept them to himself
            state["caesar_reasons"] = []


def starting_rooms(state):
    """Spread partners apart; minimize incoming mutual scores among roommates.

    Enumerate balanced placements (at most eight contestants). All tied best
    arrangements are sampled uniformly by reservoir sampling. No participant,
    including the human, receives a fixed slot or special room.
    """
    people = random.sample(state["players"], len(state["players"]))
    rooms = random.sample(list(island.ROOMS), len(island.ROOMS))
    n = len(people)
    capacities = {room: n // 4 + int(i < n % 4) for i, room in enumerate(rooms)}
    partner = {a: b for pair in state["pairs"] for a in pair for b in pair if a != b}
    placement = {room: [] for room in rooms}
    best, count, chosen = float("inf"), 0, None
    opinions = state["opinions"]
    def visit(index, score):
        nonlocal best, count, chosen
        if index == n:
            if score < best:
                best, count, chosen = score, 1, deepcopy(placement)
            elif score == best:
                count += 1
                if random.randrange(count) == 0:
                    chosen = deepcopy(placement)
            return
        person = people[index]
        for room in rooms:
            others = placement[room]
            if len(others) == capacities[room] or partner.get(person) in others:
                continue
            delta = sum(opinions.get(person, {}).get(other, 0) + opinions.get(other, {}).get(person, 0)
                        for other in others)
            others.append(person)
            visit(index + 1, score + delta)
            others.pop()
    visit(0, 0)
    if chosen is None:
        raise ValueError("No balanced starting layout separates the partners.")
    return {room: chosen[room] for room in island.ROOMS}
