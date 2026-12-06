"""
try_island.py - try Julia's Island Hour functions with the real AI, on a small fake game.

About 6 AI calls total, so it's cheap. Use it to check how agents SOUND and whether
their JSON answers parse, before Bella's engine is ready.

Run: click play on this file (needs your GROQ_API_KEY in .env).
Comment out any section you don't need, to save tokens.
"""
import random

from agents import (
    SHOW_NAMES, agent_say, agent_offscreen_convo, agent_reflect, choose_action,
)

random.seed(7)  # same random choices every run, so you can compare prompt changes

# A small made-up game, in the shape the engine will use (Island Hour plan keys)
game = {
    "round": 1,
    "pairs": [("Charmer", "You"), ("Villain", "Loyalist"), ("Observer", "Chaos Agent")],
    "rooms": {
        "Fire Pit": ["You", "Charmer", "Loyalist"],
        "Beach": ["Villain", "Chaos Agent"],
        "Kitchen": ["Observer"],
        "Hammocks": [],
    },
    "convos": [],
    "private_log": [],
    "opinions": {
        "Villain": {"Loyalist": 2, "Chaos Agent": -1, "Charmer": -2, "You": 0},
        "Chaos Agent": {"Observer": 2, "Villain": 0, "Loyalist": -1},
        "Charmer": {"You": 2, "Loyalist": 1},
    },
    "notes": {
        "Villain": ["Dylan trusts me completely.", "Abel is too popular. He has to go."],
        "Chaos Agent": ["Zayn is my partner and he keeps quiet. Good."],
    },
    "moves_left": {"Charmer": 2, "Villain": 2, "Observer": 2},
    "convos_left": {"Charmer": 2, "Villain": 2, "Observer": 2},
    "cooldown": {},
}
fire_pit_lines = [
    "Abel: Okay, who's making dinner tonight? Because it's not going to be me.",
    "Dylan: I'll cook. Selena and I already talked about pulling our weight.",
]

print("=== 1. agent_say: a line at the Fire Pit (public) ===")
fire_pit = {"room": "Fire Pit", "people": game["rooms"]["Fire Pit"], "lines": fire_pit_lines}
print("Abel:", agent_say("Charmer", fire_pit, game), "\n")

print("=== 2. agent_say: a private 1-on-1 at the Beach ===")
beach = {"id": 1, "round": 1, "room": "Beach", "people": ["Villain", "Chaos Agent"],
         "lines": ["Hailey: So... you and Dylan are tight, huh?"], "last_speaker": "Chaos Agent",
         "lines_left": 3, "visible_to_player": False}
print("Selena:", agent_say("Villain", beach, game), "\n")

print("=== 3. agent_offscreen_convo: a whole hidden 1-on-1 in one call ===")
lines = agent_offscreen_convo(beach, game)
print("\n".join(lines) if lines else "(empty: the AI's JSON didn't parse, check the prompt)", "\n")

print("=== 4. agent_reflect: opinions + memory note (JSON) ===")
heard = beach["lines"] + lines
result = agent_reflect("Villain", heard, ["Charmer", "You", "Loyalist", "Observer", "Chaos Agent"],
                       game["notes"]["Villain"], game["opinions"]["Villain"])
print("Opinion changes:", {SHOW_NAMES.get(k, k): v for k, v in result["opinions"].items()})
print("Note:", result["note"], "\n")

print("=== 5. choose_action: no AI, so it's free; 10 picks each ===")
for agent in ["Charmer", "Observer", "Villain"]:
    picks = [choose_action(agent, game) for _ in range(10)]
    summary = []
    for p in picks:
        target = p.get("with") or p.get("to")
        summary.append(p["action"] + (" " + SHOW_NAMES.get(target, target) if target else ""))
    print(f"{SHOW_NAMES[agent]}: {', '.join(summary)}")
