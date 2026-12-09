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
from island import ROOMS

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
                    label = f"Private chat: {who}" + (f" · {room}" if room in ROOMS else "")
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
