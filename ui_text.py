"""ui_text.py - every word the player reads, in one place.

Edit wording here without touching app.py. Nothing in this file calls the AI.

TIPS:        a tip + grey example for each of the 11 player inputs
PHASE_NOW:   the "what's happening now" line shown at the top of every phase
HOW_TO_PLAY: Caesar's How to Play (DRAFT: swap in Julia's script when it's ready)
"""

# ---------- tips for the 11 player inputs ----------
# "tip" sits under the box; "example" is the grey placeholder text inside it
# (it disappears when the player starts typing). Inputs without a text box
# have example=None.

TIPS = {
    # 1. before the game
    "name": {
        "label": "Your name on the show",
        "tip": "Everyone on the island, Caesar included, will call you this. Letters only, up to 15.",
        "example": "e.g. Tess",
    },
    # 2. (Thursday) casting picks screen
    "casting": {
        "label": "Casting picks",
        "tip": "Three quick this-or-that picks. Caesar turns them into your casting bio, so there are no wrong answers.",
        "example": None,
    },
    # 3. Caesar's interview (today's "intro" turn)
    "intro": {
        "label": "Your answer",
        "tip": "One or two sentences. This is the island's first impression of you, so give them something to remember.",
        "example": "Honestly? I'm here to make friends... and maybe one or two enemies.",
    },
    # 4. Island Hour: choosing what to do this beat
    "island_action": {
        "label": "Your move",
        "tip": "Pick one thing to do: walk to a room, pull someone aside, speak at the Fire Pit, or stay and listen.",
        "example": None,
    },
    # 5. Island Hour: speaking out loud at the Fire Pit
    "fire_pit": {
        "label": "Say it to everyone at the Fire Pit",
        "tip": "Everyone at the Fire Pit hears this. Good for alliances, accusations, or stirring the pot.",
        "example": "Quick question for everyone: who was whispering at the Beach?",
    },
    # 6. Island Hour: a line inside a private 1-on-1
    "island_line": {
        "label": "Your message",
        "tip": "Only the two of you hear this. Ask what they really think, make a deal, or test their loyalty.",
        "example": "Real talk: can I trust you at the vote tonight?",
    },
    # 7. Classic mode group talk
    "speak": {
        "label": "Your turn to talk",
        "tip": "Everyone hears this. Keep it to one or two sentences.",
        "example": "I'll say it: Selena has been way too quiet.",
    },
    # 8. confessional
    "confess": {
        "label": "Your confession",
        "tip": "Only the audience hears this. The other contestants never see it, so say what you really think.",
        "example": "I don't trust Selena at all. Voting her pair out the first chance I get.",
    },
    # 9. elimination vote
    "vote": {
        "label": "Who should go home?",
        "tip": "Pick the pair you want sent home. Your own pair and any immune pair aren't on the list.",
        "example": None,
    },
    # 10. final pitch
    "pitch": {
        "label": "Your pitch to the jury",
        "tip": "Convince the jury your pair deserves to win. Remind them of the moves you made and the promises you kept.",
        "example": "We played honest from day one, and we never betrayed anyone at this table.",
    },
    # 11. jury vote
    "jury_vote": {
        "label": "Which pair should win?",
        "tip": "You're out, but you still decide who wins. Vote for the pair that played the best game.",
        "example": None,
    },
}

# Tier 2 (Friday): the player notebook questions live here once they're built.
NOTEBOOK_QUESTIONS = [
    "How much do you trust your partner? (1 to 5)",
    "Who do you trust most?",
    "Who do you trust least?",
    "Who do you want to get to know next round?",
    "Which pair do you think goes home tonight?",
]


# ---------- "what's happening now" (one line per engine phase) ----------

PHASE_NOW = {
    "name": "Pick the name everyone on the island will call you.",
    "opening": "Caesar is welcoming everyone to Agent Island.",
    "intro": "Introductions: everyone tells the island who they are.",
    "pairing": "Pairs: Caesar splits everyone up. Pairs win together and go home together.",
    "round_twist": "Caesar might have a twist for tonight...",
    "island_hour": "Island Hour: walk between rooms, pull people aside, and listen in. It runs 6:00 to 9:00 pm.",
    "talk": "Group talk: everyone takes turns speaking to the whole island.",
    "confessionals": "Confessionals: everyone talks privately to the camera.",
    "vote": "The vote: everyone picks the pair they want sent home.",
    "elimination": "Elimination: Caesar reveals who's leaving the island.",
    "final_pitches": "The final: the last two pairs make their case to the jury.",
    "jury_vote": "Jury vote: the eliminated players decide who wins.",
    "final_result": "Caesar is crowning the winners.",
    "finished": "Game over. Time to find out who everyone really was.",
}


# ---------- Caesar's How to Play ----------
# DRAFT in Caesar's voice. Replace with Julia's final script (same shape:
# a list of (heading, text) sections) when it's ready.

HOW_TO_PLAY_IS_DRAFT = True

HOW_TO_PLAY = [
    ("Welcome, darling!",
     "I'm Caesar, your host. You're about to join Agent Island, where every other "
     "contestant is an AI with a secret personality. Charmers, villains, loyalists... "
     "you'll have to work out who's who."),
    ("Pairs",
     "I'll split everyone into pairs. Your partner is your partner for the whole game: "
     "you go home together, and you win together. Choose your friends wisely!"),
    ("Island Hour",
     "Every evening from 6:00 to 9:00 pm, the island comes alive. On each turn you can "
     "walk to another room, pull someone aside for a private 1-on-1, speak to everyone "
     "at the Fire Pit, or simply stay and listen. You only hear what's said in your "
     "room, and private chats are just between the two of you."),
    ("Every word counts",
     "The contestants remember what they hear. Charm them and they'll protect you. "
     "Cross them and they'll remember that too. You'll never see their feelings "
     "until the very end."),
    ("Confessionals and the vote",
     "After Island Hour, everyone tells the camera what they really think. Then the "
     "whole island votes a pair out. You can't vote for your own pair."),
    ("The final",
     "When two pairs remain, each makes a final pitch. The players you voted out "
     "become the jury, and they choose the winner. So be careful who you burn on "
     "the way up!"),
    ("The reveal",
     "At the end, I'll show you everyone's secret role and every private conversation "
     "you missed. Yes, including what they said about you. Good luck, darling!"),
]