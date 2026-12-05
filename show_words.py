"""
show_words.py - Julia's player-facing words, for Turanya's screens.

Everything the player reads that ISN'T written by the AI lives here, in one place:
the clock, turn notices, tips, phase intros, text-box examples, empty states, waiting
quips, relationship words, reveal headings, Caesar's fixed lines, coaching ideas for the
partner chat and the jury, and the Rules master list.

Turanya: import what you need, e.g.
    from show_words import TURN_NOTICES, TIPS, clock_label, your_turn_text, rules_for
Templates use {placeholders}; fill them with .format(...).

House rules for these words:
    - Say "contestants", never "AI", "agent" or "model".
    - Say "Island Time" (never "Island Hour"); "turn" only means whose move it is.
    - Caesar's lines sound like Caesar: warm, dramatic, a little teasing, "darling".
"""

# ---------- the Island Time clock ----------
# Quick runs 12 to 4 pm (4 steps), Standard 12 to 6 pm (6 steps), one hour per step.
# step = the engine's clock number (state["clock"]), starting at 0 for 12 pm.
# The last playable hour is 3 pm in Quick and 5 pm in Standard: that's last call.

def hour_text(hour):
    """13 -> '1 pm', 12 -> '12 pm'."""
    return f"{(hour - 1) % 12 + 1} pm"


def clock_label(step, total_steps):
    """step 0..total_steps-1 -> '2 pm · ends at 6 pm' (12 pm is step 0)."""
    return f"{hour_text(12 + step)} · ends at {hour_text(12 + total_steps)}"


def is_last_call(step, total_steps):
    """The final hour: nobody moves or starts a chat; chats already going can finish."""
    return step == total_steps - 1


# ---------- turn notices (one line each, shown as the island moves) ----------
TURN_NOTICES = {
    "your_turn_in_chat": "You're talking with {other}. Keep talking, or walk away?",
    "your_turn_last_call": "Last call, {name}. You can stay put or finish your chat, but no moving and no new chats.",
    "their_move": "{who}'s turn: {pronoun} walks to the {room}.",
    "their_stay": "{who}'s turn: {pronoun} stays at the {room}.",
    "their_start": "{who}'s turn: {pronoun} pulls {other} aside at the {room}.",
    "their_speak": "{who}'s turn: {pronoun} speaks up at the Fire Pit.",
    "walkout": "{who} walks away from {other}.",
    "chat_done": "{who} and {other} finish their chat at the {room}.",
    "last_call": "Last call! No moving and no new chats this hour. Chats already going can finish.",
    "time_up": "Island Time is over. Back to the bonfire, darlings.",
}


def your_turn_text(name, at_fire_pit, can_move, can_start_chat):
    """'Your turn' that only offers what the player can actually do right now.
    at_fire_pit: True if they're at the Fire Pit (they can speak there; no private chats).
    can_move: moves left and not last call. can_start_chat: private chats left, someone
    free in the room, and not last call."""
    options = []
    if at_fire_pit:
        options.append("speak up")
    if can_move:
        options.append("walk somewhere")
    if can_start_chat and not at_fire_pit:
        options.append("start a private chat")
    options.append("stay put")
    if len(options) == 1:
        return f"Your turn, {name}! Nothing left to do this hour but stay put."
    listed = ", ".join(options[:-1]) + ", or " + options[-1]
    return f"Your turn, {name}! {listed[0].upper() + listed[1:]}."


# How many moves and private chats are left (the top bar).
def allowance_text(moves_left, chats_left):
    moves = f"{moves_left} move{'s' if moves_left != 1 else ''} left"
    chats = f"{chats_left} private chat{'s' if chats_left != 1 else ''} left"
    return f"{moves} · {chats}"


# ---------- Caesar's phase intros (one line as each phase begins) ----------
PHASE_INTROS = {
    "interviews": "First impressions, darlings. Let's see who's made an entrance worth remembering.",
    "pairing": "You came here alone. From this moment on, your fate belongs to someone else, too.",
    "partner_chat": "A little privacy before the madness begins. Use it wisely.",
    "island_time": "Mingle, charm, scheme. Just remember, everyone has something to lose.",
    "confessionals": "Away from the smiling faces, it's time for the truth. The cameras are listening.",
    "vote": "You've had your conversations. Now let's see what they were worth.",
    "final_pitches": "One last chance to convince the people you left behind.",
    "deliberation": "The tables have turned. The people you voted out now hold your fate.",
    "jury_vote": "The jury has heard enough. Time to decide.",
    "reveal": "And now, darlings, the part I've been waiting for. Shall we see what really happened?",
}


# ---------- tips (one line, shown the first time each screen appears) ----------
# A tip's key is also what unlocks the matching Rules topic (see RULES below).
TIPS = {
    "interviews": "First impressions count, and everyone's watching. Try to blend in.",
    "pairing": "Your fates are intertwined, darling. Survive together, impress the jury, and remember: you still have a secret of your own.",
    "partner_chat": "A free private chat with your partner. It doesn't use up your private chats.",
    "island_time": "Each hour, everyone takes a turn. The clock is at the top of the screen.",
    "private_chats": "Private chats only start at the Beach, Kitchen or Hammocks. The Fire Pit is public: everyone there hears you.",
    "blend_in": "The contestants are reading how you talk. Blend in.",
    "notebook": "Only you see your notebook. It comes back at the end.",
    "caesar_notebook": "A peek at Caesar's notebook, since you're outnumbered. His notes, not yours.",
    "caesar_notebook_used": "Caesar just drew on his notebook. The card he used is marked Referenced.",
    "confessionals": "The contestants are confessing to the camera. Only the audience hears them.",
    "immunity": "An immune pair can't be voted out this round.",
    "vote": "Vote out the pair that's most dangerous to you. You can't vote for your own pair or an immune one.",
    "jury_box": "You're on the jury now. Watch, keep notes, and you can still win by staying hidden.",
    "final_pitch": "Tell the jury why your pair deserves to win. Make it count.",
    "deliberation": "Talk it over with your partner before the jury votes. You don't have to agree.",
    "spokesperson": "Caesar picked you to speak for your pair. Make your case.",
    "jury_vote": "Your vote is your own. Which pair played the best game?",
}


# ---------- grey examples inside text boxes ----------
INPUT_PLACEHOLDERS = {
    "name": "Enter your name…",
    "fun_fact": "I once won a pie-eating contest by accident",
    "interview": "Answer Caesar's question in your own words…",
    "partner_chat": "Who do we trust? Who are we voting for?",
    "private_chat": "Ask what they've heard, or plant a seed about someone…",
    "fire_pit": "Everyone here hears this. Make an impression…",
    "final_pitch": "We deserve to win because…",
    "deliberation": "Who played the best game, and why?",
}


# ---------- when something isn't available ----------
EMPTY_STATES = {
    "no_moves_left": "You've used all your moves this round.",
    "no_chats_left": "You've used all your private chats this round.",
    "nobody_here": "Nobody else is here right now.",
    "everyone_busy": "Everyone here is already in a private chat.",
    "fire_pit_no_private": "Private chats can't start at the Fire Pit. Walk somewhere quieter first.",
    "last_call": "It's last call: no moving and no new chats.",
    "nothing_heard": "You haven't heard anything yet. Give it a moment.",
    "notebook_empty": "Your notebook is empty. Your first notes come after Island Time.",
    "waiting": "The others are talking. You'll be up soon.",
}


# ---------- while the contestants talk (rotate these) ----------
WAITING_QUIPS = [
    "Patience, darling. The best schemes are the ones nobody sees coming.",
    "Somewhere on this island, someone is making a promise they won't keep.",
    "Listen closely. People say the most interesting things when they think nobody important is listening.",
    "A quiet contestant is either harmless or dangerous. I never know which, and I adore it.",
    "The Fire Pit hears everything. The Hammocks hear secrets.",
    "Take a breath, darling. You'll want it for the vote.",
    "Every whisper on this island ends up somewhere. The question is where.",
    "Trust is the island's only currency, and everyone's spending it.",
]


# ---------- relationship words (Producer view, reveal) ----------
def relationship_word(score):
    """-5..+5 opinion score -> a word. None (yourself) -> an em dash."""
    if score is None:
        return "—"
    if score <= -4:
        return "can't stand"
    if score <= -2:
        return "dislikes"
    if score <= 1:
        return "neutral"
    if score <= 3:
        return "likes"
    return "loves"


# Hints shown to the player during play: deliberately vague, never the number, and
# never a physical behavior that didn't happen. Show them sparingly (after a chat, or
# on a contestant's card), so the player still has to read the dialogue themselves.
RELATIONSHIP_HINTS = {
    "can't stand": "{who} doesn't seem particularly receptive to you.",
    "dislikes": "There seems to be some tension between you and {who}.",
    "neutral": "{who} is difficult to read.",
    "likes": "{who} seems comfortable around you.",
    "loves": "You seem to have made quite an impression on {who}.",
}


def relationship_hint(who, score):
    """A gameplay hint for one contestant, or "" when there's no score (like yourself)."""
    if score is None:
        return ""
    return RELATIONSHIP_HINTS[relationship_word(score)].format(who=who)


# ---------- vote results ----------
def vote_line(pair_number, names, votes):
    """Pairs are numbered from 1 on screen: vote_line(1, 'Abel & Dylan', 2)."""
    return f"Pair {pair_number} ({names}): {votes} vote{'s' if votes != 1 else ''}"


# ---------- the reveal ----------
REVEAL_HEADINGS = {
    "fooled": "Did you fool the island?",
    "named_count": "Contestants who named you",
    "first_named": "First named",
    "secret_win": "Secret win",
    "secret_win_yes": "Yours",
    "secret_win_no": "Missed",
    "secret_win_unknown": "Undecided",  # some guess never came back usable, so no secret win
    "guess_table": "Everyone's guess, round by round",
    "roles": "Secret roles",
    "missed_chats": "Chats you missed",
    "relationships": "How everyone felt",
    "popularity": "Popularity, round by round",
    "vs_caesar": "You vs Caesar",
    "caesar_ranking": "Caesar thought {safe} were in the most danger, saved them, and bet on {bet} going home instead.",
}


# ---------- Caesar's fixed lines ----------
CAESAR_LINES = {
    "starting_rooms": [
        "Places, everyone! I've arranged the island exactly how I like it: interesting.",
        "Off you go, darlings. I've put everyone right where the drama is.",
        "Everyone to your spots! Some of you will love your neighbors. Some of you won't.",
    ],
    "last_call": [
        "Last call, darlings! No more wandering, no new secrets. Finish the conversations you're having, the vote awaits.",
        "Final hour! Stay where you are and wrap up your whispers. The bonfire is calling.",
    ],
    # Works for Quick and Standard: never names a number of contestants.
    "secret_win": (
        "Every confessional. Every final guess. And not a single contestant saw through you. "
        "{name}, darling, you've pulled off the greatest deception on this island."
    ),
    "secret_win_missed": "Somebody saw right through you, {name}. Shall we find out who?",
    # When human_ever_named() returns None: a guess failed, so the secret win can't be awarded.
    "secret_win_unknown": "The island's verdict on our human is a mystery even to me, darling. No secret win tonight.",
}


def secret_win_line(result, name):
    """result = agents.human_ever_named(guesses): False = won, True = named, None = undecided."""
    key = {False: "secret_win", True: "secret_win_missed"}.get(result, "secret_win_unknown")
    return CAESAR_LINES[key].format(name=name)


# ---------- partner chat: Caesar's coaching (only the human sees these) ----------
# The badge on every bit of help Caesar gives the human (partner coaching, his notebook).
# His welcome card sets it up: "...so perhaps I'll lend them a helping hand."
HELPING_HAND = "Caesar's helping hand"

PARTNER_COACHING_INTRO = "Darling, you're stuck with each other now. You might as well make it interesting."
PARTNER_COACHING = [
    "Who do you think we can trust?",
    "How should we play this together?",
    "Is there anyone we should keep an eye on?",
    "What do you need from me as a partner?",
    "Should we split up and gather information?",
    "What's your read on the other pairs?",
    "Which pair should we vote out?",
]


# ---------- jury deliberation: Caesar's coaching (only the human sees these) ----------
JURY_COACHING_INTRO = "You've been on the other side of their schemes, darling. Use what you know."
JURY_COACHING = [
    "Who treated us fairly?",
    "Who played the smartest game?",
    "Who betrayed someone to get here?",
    "Do we agree, or are we splitting our votes?",
    "What should I say if Caesar picks me to speak?",
]


# ---------- the Rules master list ----------
# The Rules button shows these. "unlocks" = the TIPS key whose first appearance opens the
# topic ("intro" = open from the start). Locked topics show only their title and lock_text.
# "unlocks" can also be a list: the topic opens when ANY of those tips has shown.
# "feature" = only listed if that feature made it into the build (see rules_for).
# A line can also be (text, conditions) to show it only sometimes:
#   {"standard": True} = Standard only, {"feature": "deliberation"} = only if that's built.
RULES = [
    {
        "key": "win", "title": "Two ways to win", "unlocks": "intro",
        "lines": [
            "The jury: survive the votes with your partner, then win over the jury.",
            ("Stay hidden: if no contestant ever names you as the human, in any confessional "
             "or final guess, you win on your own, even from the jury.", {"feature": "detection"}),
        ],
    },
    {
        "key": "pairs", "title": "Pairs and the vote", "unlocks": "intro",
        "lines": [
            "Caesar picks the pairs. You're voted out together and win together.",
            "Each round, everyone votes out one pair. You can't vote for your own.",
        ],
    },
    {
        "key": "immunity", "title": "Immunity", "unlocks": "intro", "standard_only": True,
        "lines": [
            "In Standard, Caesar makes one pair immune in round 1. They can't be voted out that round.",
        ],
    },
    {
        "key": "partner_chat", "title": "Partner chat", "unlocks": "partner_chat",
        "feature": "partner_chat", "lock_text": "Unlocks when you meet your partner",
        "lines": [
            "Each round starts with a short private chat with your partner.",
            "It's free: it doesn't use up your private chats. Promises are remembered, but nothing is binding.",
        ],
    },
    {
        "key": "island_time", "title": "Island Time and the clock", "unlocks": "island_time",
        "lock_text": "Unlocks when Island Time starts",
        "lines": [
            "Caesar places everyone around the island. Then the clock runs, one hour at a time: "
            "12 to 4 pm in Quick, 12 to 6 pm in Standard.",
            "Each hour, everyone takes a turn: stay, walk to another room, start a private chat, "
            "or speak at the Fire Pit.",
            "You get 1 move and 1 private chat in Quick, 2 of each in Standard.",
            "The last hour is last call: no moving and no new chats, but chats already going can finish.",
        ],
    },
    {
        "key": "private_chats", "title": "Rooms and private chats", "unlocks": "private_chats",
        "lock_text": "Unlocks during Island Time",
        "lines": [
            "The Fire Pit is public: everyone there hears you.",
            "The Beach, Kitchen and Hammocks are private. Private chats only start there, "
            "and only the two of you hear them.",
            "A private chat lasts 4 lines. You can walk away early, and walking away can say "
            "just as much as staying.",
        ],
    },
    {
        "key": "helping_hand", "title": "Caesar's helping hand", "unlocks": "intro",
        "lines": [
            "You're one person alone against the whole cast, so Caesar lends you a little help. Anything marked \"Caesar's helping hand\" is that help.",
            "It's only ever a look at what he's noticed: his notebook, and question ideas in your partner chat.",
            "He isn't on your side. His pairings, immunity, tie-breaks and eliminations treat everyone the same.",
            "Only you get it. The contestants never see it.",
        ],
    },
    {
        "key": "caesar_notebook", "title": "Caesar's notebook", "unlocks": "caesar_notebook",
        "lock_text": "Unlocks during the interviews",
        "lines": [
            "Caesar takes notes on everyone during the interviews: what they revealed, a quote, and a storyline he suspects.",
            "His notes only hold what everyone heard out loud, never secrets or private chats.",
            "When Caesar draws on a note later, his line is tagged \"From his notebook\" and the card is marked.",
        ],
    },
    {
        "key": "notebook", "title": "Your notebook", "unlocks": "notebook",
        "feature": "notebook", "lock_text": "Unlocks after your first Island Time",
        "lines": [
            "Record who you trust, who you don't, and which pair you think goes home.",
            "Only you see it. At the end, your notes are compared with how everyone really felt.",
        ],
    },
    {
        "key": "confessionals", "title": "Confessionals and the human", "unlocks": "confessionals",
        "lock_text": "Unlocks after your first Island Time",
        "lines": [
            "After Island Time, each contestant tells the camera what they really think.",
            ("They also name who they suspect is the human. You never see their guesses until the end.",
             {"feature": "detection"}),
            ("Before the reveal, every other contestant, jurors included, makes one final guess.",
             {"feature": "detection"}),
        ],
    },
    {
        "key": "vote", "title": "Votes and ties", "unlocks": "vote",
        "lock_text": "Unlocks at the vote",
        "lines": [
            "The pair with the most votes goes home. If there's a tie, Caesar decides.",
            "A pair that's voted out joins the jury.",
        ],
    },
    {
        "key": "jury", "title": "The jury", "unlocks": ["jury_box", "final_pitch"],
        "lock_text": "Unlocks at the final",
        "lines": [
            "The last two pairs pitch to the jury.",
            ("Each jury pair talks it over in private first. You don't have to agree.",
             {"feature": "deliberation"}),
            ("Then Caesar picks a spokesperson from each jury pair, and they debate.",
             {"feature": "deliberation", "standard": True}),
            "Everyone on the jury votes on their own. Caesar breaks a tie.",
        ],
    },
    {
        "key": "reveal", "title": "The reveal", "unlocks": "reveal",
        "lock_text": "Unlocks after the winner",
        "lines": [
            "Everyone's secret role, the chats you missed, how everyone felt, and who suspected you.",
        ],
    },
]

# Features that might not make the Saturday freeze. Turanya: after the freeze, pass
# exactly the ones that made it, e.g. rules_for(seen, standard=False, features={"notebook"}).
# (The default, all of them, is only for testing.)
ALL_FEATURES = {"partner_chat", "notebook", "deliberation", "detection"}


def rules_for(seen_tips, *, standard, features=None):
    """The Rules list as the player should see it now.
    seen_tips: set of TIPS keys already shown (plus 'reveal' once the game is over).
    standard:  True for Standard mode, False for Quick. Required, and must be named
               (standard=...), so Quick can never show Standard-only rules by accident.
    features:  which optional features are in the build (default: all of ALL_FEATURES),
               so the Rules never describe something that isn't there.
    Returns [{"title", "lines", "locked", "lock_text"}]."""
    features = ALL_FEATURES if features is None else set(features)
    shown = []
    for topic in RULES:
        if topic.get("standard_only") and not standard:
            continue
        if topic.get("feature") and topic["feature"] not in features:
            continue
        lines = []
        for line in topic["lines"]:
            text, needs = (line, {}) if isinstance(line, str) else line
            if needs.get("standard") and not standard:
                continue
            if needs.get("feature") and needs["feature"] not in features:
                continue
            lines.append(text)
        unlocks = topic["unlocks"] if isinstance(topic["unlocks"], list) else [topic["unlocks"]]
        locked = "intro" not in unlocks and not any(key in seen_tips for key in unlocks)
        shown.append({
            "title": topic["title"],
            "lines": [] if locked else lines,
            "locked": locked,
            "lock_text": topic.get("lock_text", "") if locked else "",
        })
    return shown


# ---------- input cards (labels, tips and examples) ----------
# Separate from TIPS, whose string values unlock Rules topics.
INPUT_TIPS = {
    "name": {"label": "Your name on the show", "tip": "Everyone on the island, Caesar included, will call you this. Letters only, up to 15.", "example": INPUT_PLACEHOLDERS["name"]},
    "casting": {"label": "Casting picks", "tip": "Three optional this-or-that picks. Caesar turns them into your casting bio, so there are no wrong answers.", "example": None},
    "intro": {"label": "Your answer", "tip": TIPS["interviews"], "example": INPUT_PLACEHOLDERS["interview"]},
    "island_action": {"label": "Your move", "tip": "Choose from the actions available to you this hour.", "example": None},
    "fire_pit": {"label": "Say it to everyone at the Fire Pit", "tip": "Everyone at the Fire Pit hears this. Good for alliances, accusations, or stirring the pot.", "example": INPUT_PLACEHOLDERS["fire_pit"]},
    "island_line": {"label": "Your message", "tip": "Only the two of you hear this. Ask what they really think, make a deal, or test their loyalty.", "example": INPUT_PLACEHOLDERS["private_chat"]},
    "speak": {"label": "Your turn to talk", "tip": "Everyone hears this. Keep it to one or two sentences.", "example": "I'll say it: Selena has been way too quiet."},
    # Compatibility for the older interface; do not expose a human confessional in the new flow.
    "confess": {"label": "Your confession", "tip": "Only the audience hears this. The other contestants never see it.", "example": "I don't trust Selena at all."},
    "vote": {"label": "Who should go home?", "tip": TIPS["vote"], "example": None},
    "pitch": {"label": "Your pitch to the jury", "tip": TIPS["final_pitch"], "example": INPUT_PLACEHOLDERS["final_pitch"]},
    "jury_vote": {"label": "Which pair should win?", "tip": TIPS["jury_vote"], "example": None},
}

CASTING_PICKS = [
    ("Funny", "Serious", "funny", "serious"),
    ("Planner", "Wing it", "a planner", "someone who wings it"),
    ("Trusting", "Suspicious", "trusting", "a little suspicious"),
]

NOTEBOOK_QUESTIONS = [
    "How much do you trust your partner? (1 to 5)",
    "Who do you trust most?",
    "Who do you trust least?",
    "Who do you want to get to know next round?",
    "Which pair do you think goes home tonight?",
]

# Engine phase keys are intentionally unchanged.
PHASE_NOW = {
    "name": "Pick the name everyone on the island will call you.",
    "opening": "Caesar is welcoming everyone to Agent Island.",
    "intro": "Interviews: " + PHASE_INTROS["interviews"],
    "pairing": "Pairs: " + TIPS["pairing"],
    "round_twist": "Caesar is preparing the next round.",
    "partner_chat": PHASE_INTROS["partner_chat"],
    "island_hour": "Island Time: " + TIPS["island_time"],
    "talk": "Group talk: everyone takes turns speaking to the whole island.",
    "confessionals": "Confessionals: " + TIPS["confessionals"],
    "vote": "The vote: " + TIPS["vote"],
    "elimination": "Elimination: Caesar reveals who's leaving the island.",
    "final_pitches": "The final: " + PHASE_INTROS["final_pitches"],
    "deliberation": PHASE_INTROS["deliberation"],
    "jury_vote": "Jury vote: the eliminated contestants decide which pair wins.",
    "final_result": "Caesar is revealing the winners.",
    "finished": "Game over. Time to find out who everyone really was.",
}


if __name__ == "__main__":
    print(clock_label(2, 6), "|", clock_label(3, 4), "last call:", is_last_call(3, 4))
    print(allowance_text(1, 0))
    print(your_turn_text("Julia", at_fire_pit=False, can_move=True, can_start_chat=True))
    print(your_turn_text("Julia", at_fire_pit=True, can_move=False, can_start_chat=False))
    print(your_turn_text("Julia", at_fire_pit=False, can_move=False, can_start_chat=False))
    print(TURN_NOTICES["their_start"].format(who="Justin", pronoun="he", other="Hailey", room="Beach"))
    print(vote_line(1, "Abel & Dylan", 2), "|", relationship_word(-3), "|",
          relationship_hint("Selena", 4), "|", repr(relationship_hint("You", None)))
    print(CAESAR_LINES["secret_win"].format(name="Julia"))
    seen = {"partner_chat", "island_time", "vote", "jury_box"}
    for t in rules_for(seen, standard=False, features={"notebook"}):
        print("-", t["title"], ("(" + t["lock_text"] + ")") if t["locked"] else t["lines"])