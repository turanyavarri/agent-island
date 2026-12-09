"""make_replay.py - turn a finished real-AI game into the app's replay for its mode.

Usage:
    python make_replay.py games/game_2026-12-08_19-30-00.json

It checks the game is finished, used real AI, and has a dialogue log, then copies
it to replays/standard.json or replays/quick.json (by the game's mode).
Commit that file so the public preview can show it. Anything the human typed
(name, bio, fun fact, chats, notebook) is in the replay, so only use a game you're happy to share.
Debug-only fields (token counts, prompt checks, each agent's private memory copy) are left out:
see DEBUG_FIELDS. Everything the replay and the reveal show is kept.
"""

import json
import os
import sys

import replay


# Fields the replay and reveal never read: engine bookkeeping, token counts, prompt-check logs, and
# _heard (each agent's own copy of what it heard, about 140 KB, all of it already in dialogue_log).
DEBUG_FIELDS = {"tokens", "structured_output_audit", "_heard", "_notice_cursor", "_round_decision_ready",
                "island_policies", "popularity_policy", "cooldown", "notebook_used", "interview_current_question"}


def public_record(record):
    """The saved game without DEBUG_FIELDS."""
    return {key: value for key, value in record.items() if key not in DEBUG_FIELDS}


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
        json.dump(public_record(record), file, indent=2, ensure_ascii=False)
    return path


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        path = make_replay(sys.argv[1])
    except (OSError, ValueError) as error:
        sys.exit(str(error))
    with open(path, encoding="utf-8") as file:
        checkpoints = replay.build_checkpoints(json.load(file))
    print(f"Saved {path} ({len(checkpoints)} checkpoints). Commit it to show it in the app.")
