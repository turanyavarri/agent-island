"""replay.py - turn a saved game into a replay anyone can watch, no API key needed.

A finished game's record (save.py) keeps every line in dialogue_log, with who
could hear it. build_scenes() turns that into scenes (casting, each hour,
the vote, the jury...) as the human player experienced them. With
show_unheard=True it also includes the conversations the human never heard,
marked so viewers can tell the difference.

Replays live in replays/standard.json and replays/quick.json and are committed
with the code. Make one from a finished real game with make_replay.py.
"""

import json
import os

from game import HUMAN_NAME
from island import ROOMS, ALL_ROOM_NAMES, rooms_for

REPLAY_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "replays")
REPLAY_FILES = {"standard": "standard.json", "quick": "quick.json"}


def replay_path(mode, folder=None):
    return os.path.join(folder or REPLAY_FOLDER, REPLAY_FILES[mode])


def available(folder=None):
    """Modes that have a replay file, in display order."""
    return [mode for mode in REPLAY_FILES if os.path.exists(replay_path(mode, folder))]


def load(mode, folder=None):
    with open(replay_path(mode, folder), encoding="utf-8") as file:
        return json.load(file)


def problems(record, mode=None):
    """Why a saved game can't be a replay ([] means it can)."""
    found = []
    if record.get("phase") != "finished":
        found.append("the game isn't finished")
    if record.get("ai_mode") != "real":
        found.append("it used simulated replies, not real AI")
    if not record.get("dialogue_log"):
        found.append("it has no dialogue log")
    if mode and record.get("island_mode") != mode:
        found.append(f"it's a {record.get('island_mode')} game, not {mode}")
    return found


def names(record):
    """Role -> show name, with the human's chosen name."""
    shown = dict(record.get("show_names") or {})
    shown[HUMAN_NAME] = record.get("player_display_name") or shown.get(HUMAN_NAME) or "You"
    return shown


def clock_label(clock):
    """Island Time starts at noon; each beat is an hour."""
    hour = 12 + int(clock)
    return f"{hour - 12 if hour > 12 else hour} {'PM' if hour >= 12 else 'AM'}"


def _who(speaker, shown):
    return shown.get(speaker, speaker)


def _people(people, shown):
    return " & ".join(_who(p, shown) for p in people)


def build_scenes(record, show_unheard=False):
    """A list of scenes: {"title": str, "items": [...]}.

    Items are dicts with "kind":
      "line"    speaker, text, host (Caesar), unheard (the human never heard it)
      "banner"  text (a game announcement, e.g. IMMUNITY or the winner)
      "label"   text, unheard (which private conversation this is)
      "notice"  text (someone moved, as the human saw it)
    """
    shown = names(record)
    beats = int((record.get("settings") or {}).get("beats") or 6)
    pairing_text = (record.get("pairing_announcement") or "").strip()
    notices = [n for n in record.get("action_notices") or []
               if n.get("kind") == "move" and HUMAN_NAME in (n.get("visible_to") or [])]
    used_notices = set()

    scenes = []
    state = {"round": None, "clock": "start", "jury": False, "convo": None, "had_clock": False, "huddle": False}

    def new_scene(title):
        scenes.append({"title": title, "items": []})
        state["convo"] = None

    def add(item):
        if not scenes:
            new_scene("Opening")
        scenes[-1]["items"].append(item)

    def add_moves(round_number, clock):
        for index, notice in enumerate(notices):
            if index in used_notices or notice.get("round") != round_number:
                continue
            if notice.get("clock") is not None and notice["clock"] > clock:
                continue
            used_notices.add(index)
            movers = notice.get("people") or []
            mover = _people(movers, shown)
            verb = "walks" if len(movers) == 1 else "walk"
            add({"kind": "notice", "text": f"{mover} {verb} to the {notice.get('room')}"})

    for entry in record.get("dialogue_log") or []:
        heard = HUMAN_NAME in (entry.get("listeners") or []) or entry.get("watched")  # a juror watching the room
        if not heard and not show_unheard:
            continue
        round_number, clock, scope = entry.get("round"), entry.get("clock"), entry.get("scope")
        text = str(entry.get("text") or "")

        if round_number != state["round"]:
            state.update(round=round_number, clock="start", jury=False, had_clock=False, huddle=False)
            new_scene("Casting · meet the islanders" if round_number == 0 else f"Round {round_number}")
        if round_number == 0 and pairing_text and text.strip() == pairing_text:
            new_scene("The pairing")
        if clock is not None and clock != state["clock"]:
            state["clock"], state["had_clock"] = clock, True
            title = f"Round {round_number} · {clock_label(clock)}"
            new_scene(title + (" · the vote" if clock >= beats else ""))
            add_moves(round_number, clock)
        elif clock is None and scope == "private" and state["had_clock"] and not state["huddle"] \
                and state["clock"] is not None and state["clock"] < beats and HUMAN_NAME in (entry.get("participants") or []):
            state["huddle"] = True
            new_scene(f"Round {round_number} · partner check-in before the vote")
        if scope == "jury" and not state["jury"]:
            state["jury"] = True
            new_scene("Jury deliberation")

        if entry.get("speaker") == "Game":
            if state["jury"]:
                new_scene("The verdict")
            add({"kind": "banner", "text": text})
            continue
        if scope in ("private", "room"):
            room = entry.get("room")
            convo = (entry.get("convo_id"), room, tuple(entry.get("participants") or ()))
            if convo != state["convo"]:
                state["convo"] = convo
                if scope == "room":
                    label = f"Group talk at the {room}" if room else "Group talk"
                else:
                    who = _people(entry.get("participants") or [], shown)
                    label = f"Private chat: {who}" + (f" · {room}" if room in ALL_ROOM_NAMES else "")
                add({"kind": "label", "text": label + (" (the human never heard this)" if not heard else ""),
                     "unheard": not heard})
        else:
            state["convo"] = None
        add({"kind": "line", "speaker": _who(entry.get("speaker"), shown), "text": text,
             "host": entry.get("speaker") == "Caesar", "unheard": not heard})

    return [scene for scene in scenes if scene["items"]]


def summary(record):
    """One line for the replay header: mode, players, model, date."""
    mode = (record.get("island_mode") or "").title()
    players = len(record.get("cast") or [])
    model = record.get("model") or "AI"
    date = (record.get("saved_at") or "")[:10]
    human = names(record)[HUMAN_NAME]
    return f"{mode} game · {players} contestants · {human} played the human · {model} · {date}"


def as_state(record):
    """The record shaped like a live game state, for the reveal screens."""
    state = dict(record)
    for key in ("winner", "jury_winner"):
        if state.get(key):
            state[key] = tuple(state[key])
    state["pairs"] = [tuple(pair) for pair in state.get("pairs") or []]
    state.setdefault("events", [])
    state.setdefault("waiting_for", None)
    return state


# ---------- checkpoints: the replay as frozen moments of the real game ----------
#
# build_scenes() above is the plain transcript (kept for the "Full transcript" view).
# build_checkpoints() is the main replay: one checkpoint per moment of the game, built from the
# game's own schedule (every hour of every round, even the quiet ones) and its structured records
# (round_history for votes and eliminations, jury_votes, player_notebook...), not only from the
# lines that happened to be said. The list never depends on what the viewer has switched on, so a
# checkpoint id ("r1-h2") always means the same moment.

TABS = ["Intros", "Pairs", "Partners", "Island Time", "Notebook", "Vote", "Elimination", "Final"]  # app.PHASE_TABS order
STAGES = ["start", "strategy", "hours", "checkin", "vote", "pitches", "jury", "verdict"]
VERDICT_PREFIXES = ("THE JURY'S CHOICE", "WINNERS:")


def _is_verdict(entry):
    return entry.get("speaker") == "Game" and str(entry.get("text") or "").startswith(VERDICT_PREFIXES)


def _stage_of(entry, beats, current):
    """Which stage of its round a dialogue entry belongs to. current: the stage reached so far
    (stages only move forward), for lines whose own fields don't say (Caesar between pitches...)."""
    clock, scope, room, speaker = entry.get("clock"), entry.get("scope"), entry.get("room"), str(entry.get("speaker") or "")
    if _is_verdict(entry):
        return "verdict"
    if room == "partner":
        return "strategy"
    if room == "vote_huddle":
        return "checkin"
    if scope == "jury":
        return "jury"
    if clock is not None and clock < beats:
        return "hours"
    if " & " in speaker and scope == "public":
        return "pitches"
    if clock is not None and clock >= beats:
        return current if STAGES.index(current) >= STAGES.index("pitches") else "vote"
    return current


def heard(entry):
    """The human heard this line (or watched it from the jury box)."""
    return HUMAN_NAME in (entry.get("listeners") or []) or bool(entry.get("watched"))


def record_rooms(record):
    """The four rooms this recording used: older games had a Kitchen where the Hot Tub is now."""
    names = set((record.get("rooms") or {}).keys())
    for snap in record.get("room_snapshots") or []:
        names |= set((snap.get("rooms") or {}).keys())
    for row in (record.get("action_notices") or []):
        names |= {row.get("room"), row.get("origin")}
    for row in (record.get("dialogue_log") or []):
        names.add(row.get("room"))
    return rooms_for(names)


def rooms_at(record, round_number, clock):
    """Where everyone was at the END of hour `clock` of a round, as recorded.
    Returns (rooms, unknown, convos): rooms {room: [people]}, unknown [people whose room in that
    round was never recorded], convos [{"people", "room"}] that were going on that hour.

    New games save a snapshot of the rooms each hour (room_snapshots). Older games are rebuilt:
    every move is recorded with where the person came from, and every Island Time line with the
    room it was said in. Someone who never moved or spoke in a round that wasn't the last has no
    recorded room: they're returned in `unknown`, never guessed."""
    room_set = record_rooms(record)
    notices = [n for n in record.get("action_notices") or [] if n.get("round") == round_number]
    convos = [{"people": list(n["people"]), "room": n["room"]} for n in notices
              if n.get("kind") == "start" and n.get("clock") == clock]
    for snap in record.get("room_snapshots") or []:
        if snap.get("round") == round_number and snap.get("clock") == clock:
            return {room: list(snap["rooms"].get(room, [])) for room in room_set}, [], convos
    roster = roster_for(record, round_number)
    beats = int((record.get("settings") or {}).get("beats") or 6)
    start = {}
    for notice in notices:  # where each mover was before their first move
        if notice.get("kind") == "move":
            for person in notice.get("people") or []:
                start.setdefault(person, notice.get("origin"))
    moved = set(start)
    for entry in record.get("dialogue_log") or []:  # non-movers: the room they spoke or chatted in
        if entry.get("round") != round_number or entry.get("clock") is None or entry["clock"] >= beats:
            continue
        if entry.get("room") in room_set:
            for person in [entry.get("speaker")] + list(entry.get("participants") or []):
                if person in roster and person not in moved:
                    start.setdefault(person, entry["room"])
    for notice in notices:
        if notice.get("kind") in ("start", "finished") and notice.get("room") in room_set:
            for person in notice.get("people") or []:
                if person not in moved:
                    start.setdefault(person, notice["room"])
    last_round = max([h.get("round", 0) for h in record.get("round_history") or []] or [0])
    if round_number == last_round:  # the saved rooms are this round's, at its end
        for room, people in (record.get("rooms") or {}).items():
            for person in people:
                if person in roster and person not in moved:
                    start.setdefault(person, room)
    where = dict(start)
    for notice in notices:
        if notice.get("kind") == "move" and notice.get("clock") is not None and notice["clock"] <= clock:
            for person in notice.get("people") or []:
                where[person] = notice.get("room")
    rooms = {room: [p for p in roster if where.get(p) == room] for room in room_set}
    unknown = [p for p in roster if where.get(p) not in room_set]
    return rooms, unknown, convos


def roster_for(record, round_number):
    """Who was still playing in a round (from round_history)."""
    for past in record.get("round_history") or []:
        if past.get("round") == round_number:
            return [p for pair in past.get("pairs") or [] for p in pair]
    return list(record.get("players") or [])


def partner_of(record, person=HUMAN_NAME):
    for past in record.get("round_history") or []:
        for a, b in past.get("pairs") or []:
            if person in (a, b):
                return b if a == person else a
    return next((b if a == person else a for a, b in record.get("pairs") or [] if person in (a, b)), None)


def out_in_round(record, person=HUMAN_NAME):
    """The round someone was voted out in, or None."""
    for past in record.get("round_history") or []:
        if person in (past.get("eliminated") or []):
            return past.get("round")
    return None


def build_checkpoints(record):
    """The replay's checkpoints, in order. Each is a dict:
      id     stable, e.g. "casting", "r1-h2", "r2-vote", "final-verdict"
      tab    which tab of the phase strip lights up (TABS)
      title  e.g. "Round 1 · Island Time · 2 pm"
      kind   casting | pairing | start | strategy | hour | notebook | checkin | vote | pitches | jury | verdict
      round, clock
      entries  [(index, entry)] dialogue-log lines of this moment, heard or not (the app filters)
    """
    beats = int((record.get("settings") or {}).get("beats") or 6)
    history = record.get("round_history") or []
    rounds = [h.get("round") for h in history] or sorted({e.get("round") for e in record.get("dialogue_log") or []
                                                          if e.get("round")})
    final_round = rounds[-1] if rounds else 1
    pairing_text = (record.get("pairing_announcement") or "").strip()

    buckets = {}  # checkpoint id -> entries
    stage = {}
    in_pairing = False
    for index, entry in enumerate(record.get("dialogue_log") or []):
        round_number = entry.get("round") or 0
        if round_number == 0:
            if pairing_text and str(entry.get("text") or "").strip() == pairing_text:
                in_pairing = True
            buckets.setdefault("pairing" if in_pairing else "casting", []).append((index, entry))
            continue
        current = stage.get(round_number, "start")
        found = _stage_of(entry, beats, current)
        if STAGES.index(found) < STAGES.index(current) and found not in ("strategy", "checkin", "hours"):
            found = current  # stages only move forward (chats are labelled by their own fields)
        if STAGES.index(found) > STAGES.index(current):
            stage[round_number] = found
        if found == "hours":
            key = f"r{round_number}-h{entry['clock']}"
        elif found in ("pitches", "jury", "verdict"):
            key = f"final-{found}"
        else:
            key = f"r{round_number}-{found}"
        buckets.setdefault(key, []).append((index, entry))

    # Caesar's line that announces the winners belongs with the verdict, not the jury room
    jury, verdict = buckets.get("final-jury", []), buckets.get("final-verdict", [])
    if verdict and jury and jury[-1][1].get("speaker") == "Caesar" and jury[-1][0] == verdict[0][0] - 1:
        buckets["final-verdict"] = [jury.pop()] + verdict

    checkpoints = []

    def add(cp_id, tab, title, kind, round_number=None, clock=None, always=True):
        entries = buckets.get(cp_id, [])
        if always or entries:
            checkpoints.append({"id": cp_id, "tab": tab, "title": title, "kind": kind,
                                "round": round_number, "clock": clock, "entries": entries})

    add("picks", "Intros", "Casting call · Julia's casting card", "picks")
    add("casting", "Intros", "Casting · meet the islanders", "casting")
    add("pairing", "Pairs", "The pairing", "pairing")
    notebook_rounds = {n.get("round") for n in record.get("player_notebook") or []}
    for round_number in rounds:
        r = f"Round {round_number}"
        add(f"r{round_number}-start", "Pairs", f"{r} · Immunity", "start", round_number, always=False)
        add(f"r{round_number}-strategy", "Partners", f"{r} · Partner strategy chat", "strategy", round_number)
        for clock in range(beats):
            add(f"r{round_number}-h{clock}", "Island Time",
                f"{r} · Island Time · {hour_label(clock)}", "hour", round_number, clock)
        if round_number in notebook_rounds:
            add(f"r{round_number}-notebook", "Notebook", f"{r} · Julia's notebook", "notebook", round_number)
        add(f"r{round_number}-checkin", "Vote", f"{r} · Check-in and the vote", "checkin", round_number)
        add(f"r{round_number}-vote", "Elimination", f"{r} · The elimination", "vote", round_number)
    add("final-pitches", "Final", "The final · pitches", "pitches", final_round)
    add("final-jury", "Final", "The final · the jury talks it over", "jury", final_round)
    add("final-verdict", "Final", "The final · the verdict", "verdict", final_round)
    leftovers = set(buckets) - {cp["id"] for cp in checkpoints}
    if leftovers:  # a line we couldn't place must still be shown, never dropped
        checkpoints[-1]["entries"] = sorted(checkpoints[-1]["entries"] + [x for k in leftovers for x in buckets[k]],
                                            key=lambda pair: pair[0])
    player = names(record)[HUMAN_NAME]
    for cp in checkpoints:
        cp["title"] = cp["title"].replace("Julia's", f"{player}'s")
    return checkpoints


def hour_label(clock):
    from show_words import hour_text
    return hour_text(12 + int(clock))


def vote_rows(record, round_number):
    """[(pair, votes)] for a round, in pair order, from round_history (not from dialogue)."""
    for past in record.get("round_history") or []:
        if past.get("round") == round_number:
            totals = past.get("totals") or {}
            return [(tuple(pair), int(totals.get(str(i), totals.get(i, 0)) or 0))
                    for i, pair in enumerate(past.get("pairs") or [])]
    return []


def round_record(record, round_number):
    return next((h for h in record.get("round_history") or [] if h.get("round") == round_number), {})


def snapshot_lines(record, checkpoints, position):
    """Every line the human had on screen by the end of checkpoint `position`, in order, in the
    live feed's own wording: what the casting board and Caesar's notebook are paced by
    (casting_board.casting_board(shown=...)). So in a replay they open as they were AT that
    moment: no partner before the pairing, nobody out before their elimination, no sightings
    from later hours."""
    import casting_board
    import screen_extras
    from game import format_pairs
    shown_names = names(record)
    out = []
    seen_hours = set()
    for cp in checkpoints[:position + 1]:
        for _, entry in cp["entries"]:
            if not heard(entry):
                continue
            speaker, text = entry.get("speaker"), str(entry.get("text") or "")
            out.append(f"{speaker}: {text}")
            if shown_names.get(speaker, speaker) != speaker:
                out.append(f"{shown_names[speaker]}: {text}")
        if cp["kind"] == "pairing":
            first = (record.get("round_history") or [{}])[0].get("pairs") or record.get("pairs") or []
            out.append(format_pairs([tuple(p) for p in first], shown_names))
        if cp["kind"] == "hour":
            seen_hours.add((cp["round"], cp["clock"]))
            for notice in record.get("action_notices") or []:
                if (notice.get("round"), notice.get("clock")) == (cp["round"], cp["clock"]) \
                        and casting_board.human_can_see(record, notice):
                    out.append(screen_extras.notice_line(notice, shown_names))
        if cp["kind"] == "vote":
            pair = round_record(record, cp["round"]).get("eliminated") or []
            if len(pair) == 2:
                out.append(f"ELIMINATED: {shown_names.get(pair[0], pair[0])} & {shown_names.get(pair[1], pair[1])}")
    return out


def snapshot_notebook(record, checkpoints, position):
    """The player's notebook pages written by the end of checkpoint `position`."""
    done = {cp["round"] for cp in checkpoints[:position + 1] if cp["kind"] == "notebook"}
    return [entry for entry in record.get("player_notebook") or [] if entry.get("round") in done]


def snapshot_record(record, checkpoints, position):
    """The record with only the dialogue heard up to checkpoint `position`: for the paced
    "Full transcript" (build_scenes on it shows the game as far as this moment)."""
    keep = {index for cp in checkpoints[:position + 1] for index, _ in cp["entries"]}
    hours = {(cp["round"], cp["clock"]) for cp in checkpoints[:position + 1] if cp["kind"] == "hour"}
    return dict(record, dialogue_log=[e for i, e in enumerate(record.get("dialogue_log") or []) if i in keep],
                action_notices=[n for n in record.get("action_notices") or []  # never a move from later on
                                if (n.get("round"), n.get("clock")) in hours])
