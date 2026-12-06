"""
try_interview.py - hear Caesar's opening-night interviews with the real AI.

About 7 AI calls: 1 for all of Caesar's questions, then 1 answer per AI contestant.
Uses the Quick cast plus you. Change PICKS to try different casting picks.

Run: python try_interview.py
"""
from agents import SHOW_NAMES, agent_interview_answer, interview_bio
from host import host_interview_questions

SHOW_NAMES["You"] = "Julia"  # the name the player picked
PICKS = ["funny", "a planner", "a little suspicious"]
CAST = ["You", "Charmer", "Villain", "Loyalist", "Chaos Agent", "Paranoid"]

bios = {r: interview_bio(r, PICKS) for r in CAST}
questions = host_interview_questions(CAST, bios)

for r in CAST:
    print(f"CAESAR: {questions[r]}")
    if r == "You":
        print(f"{SHOW_NAMES[r]}: (you'd type your answer here)\n")
    else:
        print(f"{SHOW_NAMES[r]}: {agent_interview_answer(r, questions[r])}\n")
