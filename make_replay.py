"""make_replay.py - turn a finished real-AI game into the app's replay for its mode.

Usage:
    python make_replay.py games/game_2026-12-08_19-30-00.json

It checks the game is finished, used real AI, and has a dialogue log, then copies
it to replays/standard.json or replays/quick.json (by the game's mode).
Commit that file so the public preview can show it. Anything the human typed
(name, bio, fun fact, chats) is in the replay, so only use a game you're happy to share.
"""

import json
import os
import sys

import replay


def make_replay(source, folder=None):
    """Copy a saved game to replays/<mode>.json. Returns the new path."""
    with open(source, encoding="utf-8") as file:
        record = json.load(file)
    mode = record.get("island_mode")
    if mode not in replay.REPLAY_FILES:
        raise ValueError(f"Unknown game mode: {mode!r}")
    problems = replay.problems(record, mode)
    if problems:
        raise ValueError("This game can't be a replay: " + "; ".join(problems) + ".")
    path = replay.replay_path(mode, folder)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        json.dump(record, file, indent=2, ensure_ascii=False)
    return path


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        path = make_replay(sys.argv[1])
    except (OSError, ValueError) as error:
        sys.exit(str(error))
    with open(path, encoding="utf-8") as file:
        scenes = replay.build_scenes(json.load(file))
    print(f"Saved {path} ({len(scenes)} scenes). Commit it to show it in the app.")
