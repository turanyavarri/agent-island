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
# The last hour is 3 pm in Quick and 5 pm in Standard: that's last call (a normal hour, announced).

def hour_text(hour):
    """13 -> '1 pm', 12 -> '12 pm'."""
    return f"{(hour - 1) % 12 + 1} pm"


def clock_label(step, total_steps):
    """step 0..total_steps-1 -> '2 pm · ends at 6 pm' (12 pm is step 0)."""
    return f"{hour_text(12 + step)} · ends at {hour_text(12 + total_steps)}"


def is_last_call(step, total_steps):
    """The final hour: Caesar announces it, and it plays like any other hour."""
    return step == total_steps - 1


# ---------- turn notices (one line each, shown as the island moves) ----------
TURN_NOTICES = {
    "your_turn_in_chat": "{other} invited you to a private chat. Stay in the conversation, or leave and do something else?",
    "your_turn_last_call": "Last call, {name}: it's the final hour. Make your last conversations count.",
    "their_move": "{who}'s turn: {pronoun} walks to the {room}.",
    "their_stay": "{who}'s turn: {pronoun} stays at the {room}.",
    "their_start": "{who}'s turn: {pronoun} pulls {other} aside at the {room}.",
    "their_invite": "{who}'s turn: {pronoun} invites {other} to a private chat at the {room}.",
    "decline": "{who} turns down the private chat with {other}.",
    "walkout": "{who} walks away from {other}.",
    "chat_done": "{who} and {other} finish their chat at the {room}.",
    "last_call": "Last call! This is the final hour of Island Time. The vote is approaching.",
    "time_up": "Island Time is over. Back to the bonfire, everyone.",
}


def your_turn_text(name, at_fire_pit, can_move, can_start_chat):
    """'Your turn' that only offers what the player can actually do right now.
    at_fire_pit: no private chats start there. can_move: moves left (and somewhere to go).
    can_start_chat: an invitation left and someone free in the room."""
    options = []
    if can_move:
        options.append("move")
    if can_start_chat and not at_fire_pit:
        options.append("start a private chat")
    options.append("stay")
    if len(options) == 1:
        return f"Your turn, {name}! Nothing to spend this hour: stay, then talk with whoever's here."
    listed = ", ".join(options[:-1]) + ", or " + options[-1]
    return f"Your turn, {name}! Pick ONE: {listed}."


# How many moves and private chat invitations are left (for this whole Island Time).
def allowance_text(moves_left, chats_left):
    moves = f"{moves_left} move{'s' if moves_left != 1 else ''} left"
    chats = f"{chats_left} invitation{'s' if chats_left != 1 else ''} left"
    return f"{moves} · {chats}"


# ---------- Caesar's opening (fixed script: no AI call, instant, always matches noon) ----------
# {cast} becomes the roll call, like "Selena, Dylan, Hailey, Bella, Justin and Abel".
OPENING_SPEECH = (
    "And we're live! It's noon on Agent Island, the cameras are rolling, and what a cast we have today! "
    "{cast}, come on down and wave to the lovely people at home. "
    "Let's get to know each other, shall we? First impressions count."
)


# ---------- Caesar's phase intros (one line as each phase begins) ----------
PHASE_INTROS = {
    "interviews": "First impressions, everyone. Let's see who's made an entrance worth remembering.",
    "pairing": "You came here alone. From this moment on, your fate belongs to someone else, too.",
    "partner_chat": "A little privacy before the madness begins. Use it wisely.",
    "island_time": "Mingle, charm, scheme. Just remember, everyone has something to lose.",
    "confessionals": "Away from the smiling faces, it's time for the truth. The cameras are listening.",
    "vote": "You've had your conversations. Now let's see what they were worth.",
    "final_pitches": "One last chance to convince the people you left behind.",
    "deliberation": "The tables have turned. The people you voted out now hold your fate.",
    "jury_vote": "The jury has heard enough. One more pair goes home.",
    "reveal": "And now, the part I've been waiting for. Shall we see what really happened?",
    "immunity": "One lucky pair gets a little breathing room.",
    "last_call": "Last call! Island Time is nearly over.",
    "notebook": "Any interesting discoveries? Jot them down while they're fresh.",
    "jury_box": "Your island vacation isn't quite over yet.",
    "vote_results": "The votes are in.",
    "jury_result": "The jury has made its choice. But there's one little secret we haven't settled yet.",
    "final_guesses": "One last guess from everyone. Who's been hiding in plain sight?",
    "partner_huddle": "Before you send anyone packing, have a little word with your other half.",
}


# ---------- "Your job": one literal instruction per phase, under Caesar's line ----------
# Caesar's line (PHASE_INTROS) brings the personality; this says exactly what to do.
# Every vote, elimination and jury alike, asks the player which pair to SEND HOME.
# Turanya: don't read these directly; call phase_guide() below, which picks the right key
# for the engine's phase and the right wording for a finalist, a juror or a voted-out player.
YOUR_JOB = {
    "interviews": "Get to know the contestants and think about who you'd want as your partner. When it's your turn, answer Caesar's questions in your own words.",
    "pairing": "Caesar announces every pair. Find your partner, and notice who's with whom.",
    "immunity": "This pair is safe from elimination for this round only.",
    "partner_chat": "Plan privately with your partner before Island Time starts.",
    "island_time": "Each hour: take your turn, then socialize. Use it to learn who to trust and who to send home.",
    "last_call": "The final hour plays like any other: take your turn, then talk. Next come your notebook, a check-in with your partner, and the vote.",
    "notebook": "Write down your impressions, only you can see them. Or skip to continue.",
    "confessionals": "The other contestants are recording private confessionals: who do they think the human is? The vote is next.",
    "vote": "Vote to SEND ONE PAIR HOME. They join the jury, which picks the winner at the final.",
    "vote_results": "See how the island voted, and who's going home.",
    "jury_box": "You're on the jury now: watch the rest of the game, then help pick the winning pair at the final. Your secret mission is still on.",
    "final_pitches": "Write your pair's pitch to the jury: why should they keep you?",
    "deliberation": "Talk the finalists over with your partner. You don't have to agree.",
    "jury_vote": "Vote to SEND ONE LAST PAIR HOME. The remaining pair wins the jury's vote.",
    "final_guesses": "Every other contestant makes one last private guess about who the human is.",
    "jury_result": "The remaining pair wins the jury's vote. One secret is still left: did anyone ever name the human?",
    "reveal": "See who was who, every guess about the human, the chats you missed and what Caesar wrote in his notebook.",
    "partner_huddle": "Talk the vote over with your partner. You each vote on your own, and you don't have to agree.",
}

# The same phase reads differently depending on where you stand at the final.
YOUR_JOB_AS = {
    ("final_pitches", "juror"): "Listen to the finalists' pitches. You'll vote soon.",
    ("deliberation", "finalist"): "The jury is talking it over. Finalists watch, but don't speak.",
    ("jury_vote", "finalist"): "The jury is voting on which pair goes home. Finalists don't vote: wait for the result.",
}

# ---------- the rules for this moment (2-4 short lines under "Your job" on Caesar's card) ----------
# Just-in-time teaching: each card says only what matters RIGHT NOW. Lines can be (text, conditions)
# like RULES: {"quick": True}, {"standard": True}, {"round2": True} (Standard round 2 onward),
# {"immunity": True} (an immune pair this round). Placeholders: {moves} {chats} {end} {last}
# {round} are filled by phase_guide().
PHASE_POINTS = {
    "interviews": [
        "Listen for what each person cares about: you'll choose allies and votes from this.",
        "Everyone is secretly guessing who the human is. Answer like a contestant, short and natural.",
        "Caesar saves a card on each person. Open the Casting board anytime to look back.",
    ],
    "pairing": [
        "You and your partner are voted out together, and win together.",
        "You each still vote on your own.",
        "Every other pair is competition. Look at who got paired with whom.",
    ],
    "partner_chat": [
        "Private and free: it doesn't use your Island Time invitations or messages.",
        "Agree on who to trust and who to watch. Stuck? Caesar's helping hand has questions.",
        "Your partner is a contestant too, and they're also guessing who the human is.",
    ],
    "island_time": [
        ("Round {round}: noon to {end}. Your moves and invitations are back.", {"round2": True}),
        "Each hour has two steps. 1 · Take your turn: stay, move, or invite someone in your room to a "
        "private chat. 2 · Socialize: once everyone has taken their turn, the conversations happen.",
        ("You have {moves} and {chats} for this whole Island Time, not each hour. Saying yes to "
         "someone's invitation doesn't use yours. Everyone sends up to 2 messages each hour, and can pass.", {}),
        "The Fire Pit is public and has limited seats: first come, first served. Private chats happen at "
        "the Beach, Hot Tub or Hammocks.",
        "Whoever gets voted out joins the jury that picks the winner, so make friends, not just targets.",
        "At {last} it's last call: the final hour. The vote is approaching.",
    ],
    "last_call": [
        "The final hour plays like any other: take your turn, then talk.",
        "Next: your notebook, a private check-in with your partner, then the vote.",
    ],
    "notebook": [
        "Only you see it. At the reveal it shows how good your reads were.",
        "Skipping is fine.",
    ],
    "confessionals": [
        "You're the one they're trying to find, so you don't do one.",
        "You'll see every guess at the reveal.",
    ],
    "partner_huddle": [
        "Free and private: nobody else hears it.",
        "You each get two lines. Ask who they'd send home and why.",
    ],
    "vote": [
        "Everyone votes on their own, your partner included.",
        ("You can't vote for your own pair or the immune pair.", {"immunity": True}),
        ("You can't vote for your own pair.", {"immunity": False}),
        "The pair with the most votes goes home together. In a tie, Caesar decides and says why.",
        "Going home isn't the end: that pair sits on the jury and votes at the final.",
    ],
    "vote_results": [
        "First the vote count, then who's going home.",
        "The pair voted out joins the jury, and votes at the final.",
    ],
    "immunity": [
        "They can't be voted out this round. Next round, nobody is immune.",
    ],
    "jury_box": [
        "Your new job: watch the island, then at the final talk it over with your partner and vote.",
        "You see every move and every chat that starts, never what's said in private.",
        "You can still win: if nobody ever names you as the human, you win alone.",
    ],
    "final_pitches": [
        "The jury is the pairs you voted out. Remind them of good moments, not bad ones.",
        "Keep it short: a few sentences.",
    ],
    "deliberation": [
        "It's private, between you and your partner. You don't have to agree.",
        "You'll each vote on your own afterwards.",
    ],
    "jury_vote": [
        "The pair you DON'T send home wins the jury's vote.",
        "Every juror votes on their own.",
    ],
    "jury_result": [
        "Winning the jury's vote isn't the only win: if nobody ever named the human, the human wins too.",
    ],
    "final_guesses": [
        "Every guess and every reason appears at the reveal.",
    ],
    "reveal": [],
}
# At the final, finalists and jurors get different lines.
PHASE_POINTS_AS = {
    ("final_pitches", "juror"): ["Listen for who played fair with you, and who didn't."],
    ("deliberation", "finalist"): ["Nothing to do but watch. Your pitch is in."],
    ("jury_vote", "finalist"): ["The jury sends one pair home. The pair left standing wins the jury's vote."],
}


def _fits(conditions, standard, round_number, immunity):
    return all({"quick": not standard, "standard": standard, "round2": standard and round_number >= 2,
                "immunity": immunity}[name] == wanted for name, wanted in conditions.items())


def phase_points(key, status=None, *, standard=False, round_number=1, immunity=False, settings=None):
    """The rules for this moment, ready to show. settings: state["settings"] (beats, max_moves,
    max_convos); without it, Quick's or Standard's defaults."""
    settings = settings or {}
    beats = settings.get("beats", 6 if standard else 4)
    moves = settings.get("max_moves", 2 if standard else 1)
    chats = settings.get("max_convos", 2 if standard else 1)
    fill = {"moves": f"{moves} move{'s' if moves != 1 else ''}",
            "chats": f"{chats} private chat invitation{'s' if chats != 1 else ''}",
            "end": hour_text(12 + beats), "last": hour_text(12 + beats - 1), "round": round_number}
    lines = PHASE_POINTS_AS.get((key, status), PHASE_POINTS.get(key, []))
    out = []
    for line in lines:
        text, conditions = line if isinstance(line, tuple) else (line, {})
        if _fits(conditions, standard, round_number, immunity):
            out.append(text.format(**fill))
    return out


# Phases where the player only watches: the screen labels them "What's happening", not "Your job".
WATCHING = {"confessionals", "vote_results", "jury_result", "final_guesses", "reveal"}

# Engine phase -> the key above. None: no Caesar card for that step.
PHASE_WORDS_KEY = {
    "name": None, "opening": None, "prediction": None, "round_end": None,
    "intro": "interviews", "pairing": "pairing", "round_twist": "immunity",
    "partner_chat": "partner_chat", "island_hour": "island_time", "talk": "island_time",
    "notebook": "notebook", "confessionals": "confessionals", "vote": "vote",
    "elimination": "vote_results", "final_pitches": "final_pitches",
    "jury_deliberation": "deliberation", "jury_vote": "jury_vote",
    "final_guesses": "final_guesses", "final_result": "jury_result", "finished": "reveal",
    "vote_huddle": "partner_huddle",  # Bella: the pre-vote partner check-in, if it gets built
}


def phase_guide(phase, *, last_call=False, voted_out=False, finalist=False, immunity=True,
                standard=False, round_number=1, settings=None, immune_pair=False):
    """Caesar's card for the engine's current phase, worded for this player.
    last_call: Island Time's last hour. voted_out: the human is in the jury box.
    finalist: the human's pair made the final (False at the final = they're a juror).
    immunity: False when this round has no immunity (Quick, or Standard after round 1), so the
    round_twist step shows no immunity card (Caesar's prediction there is secret anyway).
    standard / round_number / settings (state["settings"]): fill the allowances and the clock.
    immune_pair: True when a pair is immune this round (the vote card mentions it).
    Returns {"key", "caesar", "label", "text", "title", "points"}, or None when the phase has no card.
    points: the 2-4 rules for this moment. Show them on the card, under "Your job"."""
    key = PHASE_WORDS_KEY.get(phase)
    if key is None:
        return None
    if key == "immunity" and not immunity:
        return None
    if key == "island_time" and last_call:
        key = "last_call"
    if voted_out and key in ("immunity", "partner_chat", "island_time", "last_call", "vote"):
        key = "jury_box"  # still playing as a juror, but none of these are theirs to do
    at_final = key in ("final_pitches", "deliberation", "jury_vote")
    status = ("finalist" if finalist else "juror") if at_final else None
    text = YOUR_JOB_AS.get((key, status), YOUR_JOB[key])
    watching = key in WATCHING or (key, status) in YOUR_JOB_AS
    title = {"island_time": f"Round {round_number} · Island Time", "last_call": "Last call",
             "vote": f"Round {round_number} · The vote", "partner_huddle": "Before the vote",
             "vote_results": f"Round {round_number} · Results"}.get(key, CARD_TITLES.get(key, ""))
    return {"key": key, "caesar": PHASE_INTROS[key], "title": title,
            "label": "What's happening" if watching else "Your job", "text": text,
            "points": phase_points(key, status, standard=standard, round_number=round_number,
                                   immunity=immune_pair, settings=settings)}


CARD_TITLES = {
    "interviews": "Meet the cast", "pairing": "Meet your partner", "partner_chat": "Partner strategy",
    "notebook": "Your notebook", "confessionals": "Confessionals", "immunity": "Immunity",
    "jury_box": "Welcome to the jury!", "final_pitches": "The final", "deliberation": "The jury talks it over",
    "jury_vote": "The jury vote", "jury_result": "The jury's choice", "final_guesses": "Final guesses",
    "reveal": "The reveal",
}


# ---------- tips (one line, shown the first time each screen appears) ----------
# A tip's key is also what unlocks the matching Rules topic (see RULES below).
TIPS = {
    "interviews": "First impressions count, and everyone's watching. Try to blend in.",
    "pairing": "Your fates are intertwined, darling. Survive together, impress the jury, and remember: you still have a secret of your own.",
    "partner_chat": "A free private chat with your partner. It doesn't use your Island Time invitations.",
    "island_time": "Each hour: take your turn, then socialize. The clock is at the top of the screen.",
    "private_chats": "Private chats only start at the Beach, Hot Tub or Hammocks. The Fire Pit is public: everyone sitting there hears you.",
    "blend_in": "The contestants are reading how you talk. Blend in.",
    "notebook": "Only you see your notebook. It comes back at the end.",
    "caesar_notebook": "A peek at Caesar's notebook, since you're outnumbered. His notes, not yours.",
    "caesar_notebook_used": "Caesar just drew on his notebook. The card he used is marked.",
    "confessionals": "The contestants are confessing to the camera. Only the audience hears them.",
    "immunity": "An immune pair can't be voted out this round.",
    "vote": "Vote to send one pair home: the one most dangerous to you. You can't vote for your own pair or an immune one.",
    "jury_box": "You're on the jury now. Watch, keep notes, and you can still win by staying hidden.",
    "final_pitch": "Tell the jury why your pair deserves to win. Make it count.",
    "deliberation": "Talk it over with your partner before the jury votes. You don't have to agree.",
    "spokesperson": "Caesar picked you to speak for your pair. Make your case.",
    "jury_vote": "The last cut: send one pair home, and the remaining pair wins the jury's vote. Who played the weaker game?",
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
    "no_moves_left": "You've used all your moves this Island Time.",
    "no_chats_left": "You've used all your private chat invitations this Island Time.",
    "nobody_here": "Nobody else is here right now.",
    "everyone_busy": "Everyone here is already in a private chat.",
    "fire_pit_no_private": "Private chats can't start at the Fire Pit. Walk somewhere quieter first.",
    "last_call": "It's the final hour: make it count.",
    "nothing_heard": "You haven't heard anything yet. Give it a moment.",
    "notebook_empty": "Your notebook is empty. Your first notes come after Island Time.",
    "waiting": "The others are talking. You'll be up soon.",
}


# ---------- while the contestants talk (rotate these) ----------
WAITING_QUIPS = [
    "Patience. The best schemes are the ones nobody sees coming.",
    "Somewhere on this island, someone is making a promise they won't keep.",
    "Listen closely. People say the most interesting things when they think nobody important is listening.",
    "A quiet contestant is either harmless or dangerous. I never know which, and I adore it.",
    "The Fire Pit hears everything. The Hammocks hear secrets.",
    "Take a breath. You'll want it for the vote.",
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


# THE ISLAND'S READ after a chat: their own words about you. {read} is their one line.
READ_LINE = "{who}: \u201c{read}\u201d"


def relationship_hint(who, score):
    """A gameplay hint for one contestant, or "" when there's no score (like yourself)."""
    if score is None:
        return ""
    return RELATIONSHIP_HINTS[relationship_word(score)].format(who=who)


# The gold line above the map in the final hour (short: it shares the column with the map).
LAST_CALL_BANNER = "🔔 Last call: the final hour. The vote is approaching."


# ---------- vote results ----------
def vote_line(pair_number, names, votes, send_home=False):
    """Pairs are numbered from 1 on screen: vote_line(1, 'Abel & Dylan', 2).
    send_home=True for the jury: 'Pair 1 (Abel & Dylan): 2 votes to send home'."""
    return f"Pair {pair_number} ({names}): {votes} vote{'s' if votes != 1 else ''}" + (" to send home" if send_home else "")


# The vote screen says why a pair isn't on the ballot. {pairs}: "Dylan & Selena".
IMMUNE_NOT_ON_BALLOT = "{pairs} {verb} immune this round, so {pronoun} not on the ballot."
# The ballot names every pair you CAN'T pick, so the whole field is visible. {pair}: "You & Abel".
OWN_PAIR_NOT_ON_BALLOT = "{pair} is your own pair, so it's not on the ballot."


def immune_note(pair_names):
    """pair_names: ["Dylan & Selena", ...] for the immune pairs. "" when there are none."""
    if not pair_names:
        return ""
    return IMMUNE_NOT_ON_BALLOT.format(pairs=" and ".join(pair_names), verb="are", pronoun="they're")


# ---------- the reveal ----------
REVEAL_HEADINGS = {
    "fooled": "Who suspected you?",
    "named_count": "Contestants who named you",
    "first_named": "First named",
    "secret_win": "Secret win",
    "secret_win_yes": "Yours",
    "secret_win_no": "Missed",
    "secret_win_unknown": "Undecided",  # some guess never came back usable, so no secret win
    "guess_table": "Everyone's guess, round by round",
    "roles": "Secret roles",
    "missed_chats": "Missed conversations",
    "relationships": "Relationships",
    "popularity": "Popularity, round by round",
    "vs_caesar": "You vs. Caesar",
    "wishes": "Partner wishes",
    "wishes_intro": "Before the pairing, each contestant privately told Caesar who they wanted as a partner. Here's whose wish he granted.",
    "wishes_none": "No partner wishes were recorded in this game.",
    "reasons": "Caesar's reasons",
    "reasons_none": "Caesar didn't explain his calls for this game.",
    "caesar_ranking": "Caesar thought {safe} were in the most danger, saved them, and bet on {bet} going home instead.",
}


# CAESAR'S REASONS: what each of his calls is called on the reveal page
CAESAR_CALLS = {
    "pairing": "The pairs",
    "immunity": "Immunity and his secret bet",
    "prediction": "His secret bet",
    "spokesperson": "The jury's spokesperson",
    "tie-break": "Breaking a tie",
}


# ---------- Caesar's fixed lines ----------
CAESAR_LINES = {
    "starting_rooms": [
        "Places, everyone! I've arranged the island exactly how I like it: interesting.",
        "Off you go. I've put everyone right where the drama is.",
        "Everyone to your spots! Some of you will love your neighbors. Some of you won't.",
    ],
    "last_call": [
        "Last call, islanders! It's your final hour. Make those last conversations count.",
        "Final hour, darlings! Move, whisper, scheme: whatever you do next, make it count. The vote awaits.",
    ],
    # Works for Quick and Standard: never names a number of contestants.
    "secret_win": (
        "Every confessional. Every final guess. And not a single contestant saw through you. "
        "{name}, darling, you've pulled off the greatest deception on this island."
    ),
    "secret_win_missed": "Somebody saw right through you, {name}. Shall we find out who?",
    # When human_ever_named() returns None: a guess failed, so the secret win can't be awarded.
    "secret_win_unknown": "The island's verdict on our human is a mystery even to me. No secret win tonight.",
}


def secret_win_line(result, name):
    """result = agents.human_ever_named(guesses): False = won, True = named, None = undecided."""
    key = {False: "secret_win", True: "secret_win_missed"}.get(result, "secret_win_unknown")
    return CAESAR_LINES[key].format(name=name)


# ---------- how many lines you have left in a conversation ----------
def pitch_job(partner_name):
    """Under the partner's suggestion on the pitch screen."""
    return (f"You speak for both of you, {partner_name} included. Use their idea or go your own way. "
            "A few sentences is plenty: this is your pair's only pitch.")


def lines_left_note(mine_left):
    """Shown above your text box in every two-person chat, so you know when to wrap it up.
    mine_left: how many lines YOU still get, counting this one."""
    if mine_left <= 1:
        return "Your last line in this chat, so wrap it up: a parting thought, a promise, or a question to leave them with."
    return f"You have {mine_left} lines left in this chat, including this one."


# ---------- partner chat: Caesar's coaching (only the human sees these) ----------
# The badge on every bit of help Caesar gives the human (partner coaching, his notebook).
# His welcome card sets it up: "...so perhaps I'll lend them a helping hand."
HELPING_HAND = "Caesar's helping hand"

# Caesar's helping hand, one line for wherever the player is (casting_board.helping_hand()
# picks the line and fills it from public information only: the map, your own allowances,
# the pairs and the ballot. Never secret roles, scores, guesses or private chats).
HELPING_HAND_TIPS = {
    "interviews": "Listen for what each contestant cares about. You'll choose allies and votes from it.",
    "interviews_yours": "When Caesar asks you something, answer like a contestant: short, natural, a little personal.",
    "pairing_unknown": "Watch for your name: whoever Caesar pairs you with goes home with you, or wins with you.",
    "partner_chat": "Ask {partner} something real. Try: \"{idea}\"",
    "last_call": "Last call: the final hour plays like any other, so take your turn, then talk. Which pair is the biggest threat to you and your partner?",
    "in_chat": "You're talking with {other}. Ask what they've heard, or end the chat if it's going nowhere. People notice both.",
    "fire_pit_people": "You're at the Fire Pit with {people}. Once everyone has taken their turn, you all talk, and everyone here hears it.",
    "fire_pit_alone": "Nobody's at the Fire Pit with you. {where}",
    "fire_pit_quiet": ("You're at the Fire Pit with {people}. Once everyone has taken their turn, you all talk: "
                       "break the ice by asking who they'd trust with a secret."),
    "can_chat": "{people} {verb} here with you. Invite one to a private chat ({chats} left), or stay and see who turns up.",
    "invited": "{other} wants a private chat. Stay, and you'll talk after everyone's turn. Leaving is free unless you move or invite someone.",
    "you_invited": "You've invited {other}. They answer on their turn, or when the talking starts. If they say no, you get the invitation back.",
    "alone_can_move": "You're alone at the {room}. {where}",
    "here_busy": "{people} {verb} already in a private chat. Stay here, or look for company elsewhere. {where}",
    "here_no_invites": "{people} {verb} here, but you've used your invitations. Stay and see if someone invites you. {where}",
    "moves_left": "You have {moves} left if you want to look for company.",
    "here_met": "{people} {verb} here, but you've already had your private chat with them this round. Stay and talk if they invite you, or move on. {where}",
    "nothing_left": "You've used your moves and invitations this Island Time. Stay put: you still talk with anyone sitting at the Fire Pit, and anyone can still invite you.",
    "busiest": "The {room} has the most people right now ({count}). You have {moves} left.",
    "no_moves": "You're out of moves, so stay put and see who comes to you.",
    "partner_where": "Your partner {partner} is at the {room}.",
    "notebook": "Who would you trust with your vote? Who would you send home? Write it down: it comes back at the reveal.",
    "confessionals": "Nothing to do here. Start thinking about the vote: which pair is the biggest threat to you and {partner}?",
    "partner_huddle": "Ask {partner} who they'd send home and why. You don't have to agree.",
    "partner_huddle_reply": "{partner} told you who they'd send home. Tell them yours, and why. You don't have to agree.",
    "vote": "On your ballot: {options}. Which pair is the biggest threat to you and {partner}?",
    "vote_results": "In a tie, Caesar decides and says why. Whoever goes home joins the jury and votes at the final.",
    "jury_box": "You're on the jury: each hour, pick a room to watch. You hear everything said there, but nobody knows you're watching, and you can't talk to anyone. At the final, you'll help pick the winner.",
    "final_pitches": "Keep it short: one good moment you shared with the jury, and why your pair played well together.",
    "final_pitches_juror": "Listen for who played fair with you, and who didn't.",
    "deliberation": "Talk about who played the best game, and who played you. You don't have to agree.",
    "deliberation_finalist": "Your pitch is in. Watch the jury: what they say hints at how they'll vote.",
    "jury_vote": "The pair you DON'T send home wins. Who played the weaker game?",
    "jury_vote_finalist": "The jury is voting. Fingers crossed.",
    "end": "Watch for the guesses: if nobody ever named you as the human, you win anyway.",
}

PARTNER_COACHING_INTRO = "You're stuck with each other now. You might as well make it interesting."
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
JURY_COACHING_INTRO = "You've been on the other side of their schemes. Use what you know."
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
#   {"standard": True} = Standard only, {"quick": True} = Quick only, {"feature": "deliberation"} = only if that's built.
RULES = [
    {
        # Turanya: show host.how_to_play(standard=...) cards here; these lines are the short version.
        "key": "how_to_play", "title": "How to Play", "unlocks": "intro", "cards": "how_to_play",
        "lines": [
            "You're the only human among the contestants. Blend in.",
            "Win with the jury's vote at the final, or by never being guessed as the human.",
        ],
    },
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
            "Caesar picks the pairs. You compete as a pair: if your pair is voted out, you both join the jury.",
            "Each round, everyone votes for a pair to send home, and the pair with the most votes goes. You can't vote for your own.",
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
            ("Caesar places everyone around the island. Then the clock runs, one hour at a time, "
             "from noon to 4 pm.", {"quick": True}),
            ("Caesar places everyone around the island. Then the clock runs, one hour at a time, "
             "from noon to 6 pm.", {"standard": True}),
            "Each hour has two steps. 1 · Take your turn: everyone gets ONE turn: stay, move to another room "
            "(uses a move), or invite someone in your room to a private chat (uses an invitation). "
            "2 · Socialize: once everyone has taken their turn, the conversations happen.",
            ("You get 1 move and 1 private chat invitation for the whole Island Time, not each hour.", {"quick": True}),
            ("You get 2 moves and 2 private chat invitations each Island Time. They reset at the start of each one.",
             {"standard": True}),
            "In the conversations, everyone sends up to 2 messages each hour. Passing is free. Messages reset every hour.",
            "The last hour is last call: it plays like any other hour. The vote is approaching.",
        ],
    },
    {
        "key": "private_chats", "title": "Rooms and private chats", "unlocks": "private_chats",
        "lock_text": "Unlocks during Island Time",
        "lines": [
            ("The Fire Pit is public: everyone sitting there talks together and hears everything. It seats 3: "
             "first come, first served.", {"quick": True}),
            ("The Fire Pit is public: everyone sitting there talks together and hears everything. It seats 4: "
             "first come, first served.", {"standard": True}),
            "At the Fire Pit everyone gets two chances to speak each hour, in turn order. Send a message or pass.",
            "The Beach, Hot Tub and Hammocks are private. Private chats only start there, and only the two of "
            "you hear them.",
            "Inviting someone uses your turn and one invitation. If they turn it down, you get the invitation "
            "back (not the turn). Being invited never uses yours.",
            "Invited before your turn? On your turn you can stay in the conversation, or leave and stay, move, "
            "or invite someone else. Invited after your turn? You say yes or no when the talking starts.",
            "A private chat lasts the hour: the inviter opens, then you take turns, 2 messages each. Either of "
            "you can end it early.",
            "You can only have one private chat with the same person each Island Time.",
            "The map shows where everyone is and who's talking. Your casting board only keeps what you saw "
            "yourself. Nobody hears a private chat they weren't in.",
        ],
    },
    {
        "key": "helping_hand", "title": "Caesar's helping hand", "unlocks": "intro",
        "lines": [
            "You're one person alone against the whole cast, so Caesar lends you a little help. Anything marked \"Caesar's helping hand\" is that help.",
            "It's only ever a look at what he's noticed: his notebook, and question ideas in your partner chat.",
            "His help is just for you, but his decisions stay fair: his pairings, immunity, tie-breaks and eliminations treat everyone the same.",
            "Only you get it. The contestants never see it.",
        ],
    },
    {
        "key": "caesar_notebook", "title": "Caesar's notebook", "unlocks": "caesar_notebook",
        "lock_text": "Unlocks during the interviews",
        "lines": [
            "Caesar takes notes on everyone during the interviews: what he noticed, and how he thinks things might unfold. They're his reads, and he can be wrong.",
            "His notes only hold what everyone heard out loud, never secrets or private chats.",
            "When Caesar draws on a note later, his line is tagged \"From his notebook\" and the card is marked.",
        ],
    },
    {
        "key": "notebook", "title": "Your notebook", "unlocks": "notebook",
        "feature": "notebook", "lock_text": "Unlocks after your first Island Time",
        "lines": [
            "Record who you trust, who you don't, and which pair you think goes home.",
            "Only you see it. At the end, your notes are compared with the relationship scores the game recorded.",
        ],
    },
    {
        "key": "confessionals", "title": "Confessionals and the human", "unlocks": "confessionals",
        "lock_text": "Unlocks after your first Island Time",
        "lines": [
            "After Island Time, the other contestants each tell the camera, in private, what they really think. You don't do one.",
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
            "A pair that's voted out isn't done: they join the jury and help pick the winning pair.",
        ],
    },
    {
        "key": "jury", "title": "The jury", "unlocks": ["jury_box", "final_pitch"],
        "lock_text": "Unlocks at the final",
        "lines": [
            "Voted out? From the jury box you see every move and every chat that starts on the island, "
            "but never what's said in a private chat.",
            "The last two pairs pitch to the jury.",
            ("Each jury pair talks it over in private first. You don't have to agree.",
             {"feature": "deliberation"}),
            ("Then Caesar picks a spokesperson from each jury pair, and they debate.",
             {"feature": "deliberation", "standard": True}),
            "Every vote in this game sends a pair home, the jury's too: each juror votes on their own to send "
            "one finalist pair home, and the remaining pair wins the jury's vote. Caesar breaks a tie.",
            "The jury's choice isn't always the final word: if nobody ever named the human, the human wins alone.",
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
    Returns [{"key", "cards", "title", "lines", "locked", "lock_text"}].
    cards: "how_to_play" on the How to Play topic (show host.how_to_play's cards), else None."""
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
            if needs.get("quick") and standard:
                continue
            if needs.get("feature") and needs["feature"] not in features:
                continue
            lines.append(text)
        unlocks = topic["unlocks"] if isinstance(topic["unlocks"], list) else [topic["unlocks"]]
        locked = "intro" not in unlocks and not any(key in seen_tips for key in unlocks)
        shown.append({
            "key": topic["key"], "cards": topic.get("cards"),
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
    "casting": {"label": "Casting picks", "tip": "Three this-or-that picks, all required. Caesar turns them into your casting bio, so there are no wrong answers.", "example": None},
    "fun_fact": {"label": "One fun fact about you", "tip": "This becomes part of your public introduction, so everyone hears it. Feel free to make something up: you're playing a character.", "example": INPUT_PLACEHOLDERS["fun_fact"]},
    "intro": {"label": "Your answer", "tip": TIPS["interviews"], "example": INPUT_PLACEHOLDERS["interview"]},
    "island_action": {"label": "Your turn", "tip": "Choose from the actions available to you this hour.", "example": None},
    "fire_pit": {"label": "Say it to everyone at the Fire Pit", "tip": "Everyone at the Fire Pit hears this. Good for alliances, accusations, or stirring the pot.", "example": INPUT_PLACEHOLDERS["fire_pit"]},
    "island_line": {"label": "Your message", "tip": "Only the two of you hear this. Ask what they really think, make a deal, or test their loyalty.", "example": INPUT_PLACEHOLDERS["private_chat"]},
    "speak": {"label": "Your turn to talk", "tip": "Everyone hears this. Keep it to one or two sentences.", "example": "I'll say it: Selena has been way too quiet."},
    # Compatibility for the older interface; do not expose a human confessional in the new flow.
    "confess": {"label": "Your confession", "tip": "Only the audience hears this. The other contestants never see it.", "example": "I don't trust Selena at all."},
    "vote": {"label": "Who should go home?", "tip": TIPS["vote"], "example": None},
    "pitch": {"label": "Your pitch to the jury", "tip": TIPS["final_pitch"], "example": INPUT_PLACEHOLDERS["final_pitch"]},
    "jury_vote": {"label": "Which pair should go home?", "tip": TIPS["jury_vote"], "example": None},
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
    "Which pair do you think goes home this round?",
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
    "jury_vote": "Jury vote: the eliminated contestants send one last pair home. The remaining pair wins the jury's vote.",
    "final_result": "Caesar reveals the jury's choice. One secret is still left.",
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

# ---------- casting: name problems ----------
NAME_TAKEN = "{name} is already part of our cast. Pick another name for the show."
NAME_RESERVED = "That name's taken by the show itself. Pick another."
NAME_INVALID = "Letters only (spaces, - and ' are fine), up to 15."
NOTEBOOK_REFERENCED = "Referenced in Caesar's last announcement"


# ---------- Island Time actions: what each one costs, shown BEFORE the player picks ----------
# Every action uses your one turn this hour; moving and private chats also use up an allowance.
TURN_ONLY = "Uses your turn only"
ISLAND_ACTIONS = {
    "chat": {"label": "Start private chat", "cost": "Uses your turn + 1 invitation",
             "detail": "Invite someone in this room. If they say yes, you talk privately this hour, 2 messages each. "
                       "Turned down? You get the invitation back."},
    "move": {"label": "Move", "cost": "Uses your turn + 1 move",
             "detail": "Walk to another room. You talk with whoever's there once everyone has taken their turn."},
    "stay": {"label": "Stay", "cost": TURN_ONLY, "detail": "Stay where you are this hour."},
    "listen": {"label": "Stay", "cost": TURN_ONLY,
               "detail": "Stay at the Fire Pit and talk with everyone sitting here this hour."},
    "leave": {"label": "Leave & stay", "cost": TURN_ONLY,
              "detail": "Turn the invitation down and stay here. Turning someone down says something too."},
}


# ---------- loading: what's happening, plus a Caesar quip, so a wait never looks broken ----------
LOADING = {
    "joining": ("Preparing your cast", "Every good show needs an entrance."),
    "interview": ("Preparing the next interview", "Let's see who we have next..."),
    "notebook": ("Caesar is taking notes", "Oh, that's worth remembering."),
    "pairing": ("Choosing your pairs", "Now, who would make an interesting match?"),
    "island_time": ("Contestants are taking their turns", "Never a dull moment on this island."),
    "vote": ("Collecting votes", "The suspense is simply unbearable!"),
    "final": ("The jury is getting ready", "Almost time to crown someone."),
    "wishes": ("The contestants are telling Caesar who they want", "Everyone has a wish. Not everyone gets one."),
    "immunity": ("Caesar is deciding who's safe", "Somebody's about to breathe a little easier."),
    "partner_chat": ("Partners are comparing notes", "A little privacy before the madness."),
    "confessionals": ("The contestants are confessing to the camera", "Oh, the things people say when they think no one's listening."),
    "elimination": ("Caesar is counting the votes", "Don't look at me like that. I don't make the rules. Well, I do."),
    "pitches": ("The finalists are making their case", "One last chance to dazzle."),
    "deliberation": ("The jury is talking it over", "Juries are like soufflés. Never rush them."),
    "final_guesses": ("Everyone is making a final guess about the human", "Who's been hiding in plain sight?"),
    "reveal": ("Opening the vault", "All the secrets. Every last one."),
    "jury_result": ("The jury is counting", "One more pair goes home. Who's still standing?"),
}

# Engine phase -> the LOADING entry to show while that phase is working.
LOADING_FOR_PHASE = {
    "name": "joining", "opening": "joining", "intro": "interview", "pairing": "pairing",
    "round_twist": "immunity", "prediction": "immunity", "partner_chat": "partner_chat",
    "island_hour": "island_time", "talk": "island_time", "notebook": "notebook",
    "confessionals": "confessionals", "vote": "vote", "elimination": "elimination",
    "round_end": "elimination", "final_pitches": "pitches", "jury_deliberation": "deliberation",
    "jury_vote": "final", "final_guesses": "final_guesses", "final_result": "jury_result", "finished": "reveal",
}


def loading_for(phase):
    """What to show while the game works on this engine phase: (what's happening, Caesar's quip).
    Turanya: use this instead of "The island is talking...". The pairing step also collects the
    partner wishes first, so it starts with LOADING["wishes"] when that's the slow part."""
    return LOADING[LOADING_FOR_PHASE.get(phase, "island_time")]

# ---------- what's happening on each screen (one bright line, live game and replays) ----------
# Short and subject-free, so the same line works for "you" in a live game and "Julia" in a replay.
# Caesar hosting the show: one scripted line per scene, shown in his bubble when nobody has just
# spoken there. Fixed words (no AI call), so they can never contradict what happened.
HOST_LINES = {
    "picks": "Welcome to Agent Island! Let's get you camera-ready.",
    "casting": "Welcome to Agent Island! Let's meet the contestants.",
    "wish": "First impressions are in. Now, who would you trust to keep you in the game?",
    "pairing": "The moment you've all been waiting for: your partners!",
    "start": "Before the island opens, one pair gets a little protection.",
    "strategy": "A quiet word with your other half. Make it count.",
    "hour": "The island is yours. Make friends, make plans, and mind your secrets.",
    "last_hour": "Time is running out, contestants. Make this hour count.",
    "notebook": "Just you and the camera. What have you noticed?",
    "checkin": "One last word with your partner before the vote.",
    "vote": "You've made your choices. It's time to face the results.",
    "pitches": "Two pairs remain, but there's still one secret left to uncover.",
    "jury": "Jurors, the island is in your hands now.",
    "verdict": "After a season of strategy, alliances and deception… the winners of Agent Island are…",
    "reveal": "The show's over. Ready to find out what really happened?",
}

STAGE_BANNERS = {  # (icon, a bit of show, one line on what happens here)
    "picks": ("🎬", "Welcome to the island!", "Create your contestant and get ready to blend in."),
    "casting": ("🎤", "Meet the competition", "Listen closely. Who would you want by your side?"),
    "wish": ("💌", "Who's got your back?", "Privately tell Caesar who you'd like to team up with."),
    "pairing": ("🤝", "Meet your other half", "Your fates are tied together from here on out."),
    "start": ("🛡️", "Safety is on the line", "One pair will be protected from the next vote."),
    "strategy": ("🗺️", "Get on the same page", "Make a plan before heading into Island Time."),
    "hour": ("🏝️", "Let the games begin", "Build alliances, read the room and keep your secret safe."),
    "last_hour": ("🔔", "Time is running out", "Make your final interaction count."),
    "notebook": ("📓", "What have you learned?", "Record your impressions before the vote."),
    "checkin": ("🗳️", "Decision time", "One last word with your partner, then choose which pair should leave the island."),
    "vote": ("🔥", "The island has spoken", "See who stays and who joins the jury."),
    "pitches": ("🎙️", "One last chance", "The finalists convince the jury that their pair deserves to win."),
    "jury": ("⚖️", "Gone, but not powerless", "The jury's vote decides who wins."),
    "verdict": ("🏆", "And the winners are…", "The jury has made its decision."),
}

# The reveal's opening: two ways to win, each with its own result
REVEAL_RESULTS = {
    "both": ("PERFECT GAME!", "{Who} won the island AND fooled every single contestant."),
    "jury": ("WINNERS!", "The jury handed {who} the island."),
    "secret": ("UNDETECTED!", "Not one contestant figured out {who} {was} the human."),
    "none": ("THAT'S THE GAME!", "What a season. Thanks for playing: here's everything that happened behind your back."),
}
