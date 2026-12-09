"""human.py - the human player's turns.

Each turn has two parts:
  - a check function (is_valid_...) that only looks at the answer
  - an input function (human_...) that keeps asking until the answer passes

The check functions don't use input(), so the Streamlit version can reuse them later.

Names: the code uses role keys ("Villain"), but the player only ever SEES show
names ("Selena"), so roles stay hidden until the end screen.
"""

from agents import SHOW_NAMES
import show_words

HUMAN_NAME = "You"

# Flip to True once Julia's ranked agent_vote() is pushed. Bella's counter
# needs every ballot in a round to use the same format (all numbers or all lists).
RANKED_VOTES = False


def show_name(role, names=None):
    """Role key -> name the player sees ("Villain" -> "Selena", "You" -> the name you picked).
    names: this game's own names (the app passes them, since each game deals its own cast)."""
    return (names if names is not None else SHOW_NAMES).get(role, role)


def role_from_show_name(typed, players):
    """What the player typed ("selena") -> role key ("Villain"), or None if no match.

    Only matches players in the list, and ignores capitals and extra spaces.
    """
    typed = typed.strip().lower()
    for role in players:
        if show_name(role).lower() == typed:
            return role
    return None


# ---------- player name (so the AIs can't tell who the human is) ----------

MAX_NAME_LENGTH = 15


RESERVED_NAMES = {"you", "caesar", "game", "human", "ai", "bot", "robot", "player", "the human"}  # speaker labels, or names that would give it away


def name_problem(name):
    """What's wrong with a name, or None if it works:
    "invalid" (letters only, up to 15), "taken" (a contestant's name) or "reserved" (the show's own words).
    The screen turns these into show_words.NAME_INVALID / NAME_TAKEN / NAME_RESERVED."""
    name = (name or "").strip()
    if not (0 < len(name) <= MAX_NAME_LENGTH and name[0].isalpha()
            and all(c.isalpha() or c in " -'" for c in name)):
        return "invalid"
    if name.lower() in {n.lower() for role, n in SHOW_NAMES.items() if role != HUMAN_NAME}:
        return "taken"
    if name.lower() in RESERVED_NAMES | {role.lower() for role in SHOW_NAMES}:  # role names would leak roles
        return "reserved"
    return None


def is_valid_player_name(name):
    """Letters (plus spaces, - or '), 15 characters max, and not already taken."""
    return name_problem(name) is None


def name_message(name):
    """The words to show when a name doesn't work (Julia's, from show_words), or "" if it does."""
    problem = name_problem(name)
    if problem == "taken":
        return show_words.NAME_TAKEN.format(name=name.strip())
    if problem == "reserved":
        return show_words.NAME_RESERVED
    return show_words.NAME_INVALID if problem else ""


def set_player_name(name):
    """Show the player under this name everywhere (transcript, pairs, host).

    The code still uses "You" as the player's key; only the displayed name changes.
    SHOW_NAMES is shared with agents.py, host.py and game.py, so this updates all of them.
    """
    SHOW_NAMES[HUMAN_NAME] = name.strip()


def human_pick_name():
    """Ask the player what name to use on the show. Call once, before intros."""
    while True:
        name = input("What's your name on the show? ")
        if is_valid_player_name(name):
            set_player_name(name)
            return name.strip()
        print(name_message(name))


def format_pair(pair, names=None):
    a, b = pair
    return f"{show_name(a, names)} & {show_name(b, names)}"


# ---------- checks (no input() here) ----------

def is_valid_speech(text):
    return len(text.strip()) > 0


def is_valid_partner(choice, players):
    """choice is a role key. Must be a player still in the game, and not yourself."""
    return choice in players and choice != HUMAN_NAME


def is_valid_vote(choice, pair_options, my_pair):
    """Vote must be a pair number on the ballot, and not your own pair."""
    return choice.isdigit() and int(choice) in pair_options and int(choice) != my_pair


def parse_ranking(text):
    """ "2, 0" or "2 0" -> [2, 0]. Returns None if it isn't all numbers."""
    parts = text.replace(",", " ").split()
    if not parts or not all(p.isdigit() for p in parts):
        return None
    return [int(p) for p in parts]


def is_valid_ranking(ranking, pair_options, my_pair):
    """A ranking must list every pair on the ballot except yours, each exactly once."""
    allowed = [p for p in pair_options if p != my_pair]
    return (
        ranking is not None
        and len(ranking) == len(allowed)
        and set(ranking) == set(allowed)
    )


# ---------- turns (these ask you to type) ----------

def human_speak(prompt="Your turn to talk: "):
    while True:
        text = input(prompt)
        if is_valid_speech(text):
            return text.strip()
        print("Say something! You can't skip your turn.")


def human_pick_partner(players):
    """Shows show names, returns the role key, e.g. you type "Selena" -> returns "Villain"."""
    options = [p for p in players if p != HUMAN_NAME]
    names = ", ".join(show_name(p) for p in options)
    while True:
        typed = input(f"Pick a partner ({names}): ")
        choice = role_from_show_name(typed, options)
        if choice and is_valid_partner(choice, players):
            return choice
        print("That's not someone you can pick, try again.")


def human_vote(pair_options, my_pair, pairs=None):
    """pair_options: pair numbers on the ballot. my_pair: your pair number.
    pairs (optional): the pairs list, so the ballot can show who's in each pair.

    Returns a ranked list like [2, 0] (most-wanted-out first) when RANKED_VOTES
    is on, otherwise a single pair number.
    """
    allowed = [p for p in pair_options if p != my_pair]

    if pairs:
        print("Who should go home?")
        for p in allowed:
            print(f"  Pair {p + 1}: {format_pair(pairs[p])}")

    # Only one pair to vote for: no need to ask
    if len(allowed) == 1:
        print(f"Only one pair to vote for, so your vote goes to Pair {allowed[0] + 1}.")
        return [allowed[0]] if RANKED_VOTES else allowed[0]

    displayed = [p + 1 for p in allowed]
    if not RANKED_VOTES:
        while True:
            choice = input(f"Vote for a pair {displayed}: ").strip()
            internal = str(int(choice) - 1) if choice.isdigit() else ""
            if is_valid_vote(internal, pair_options, my_pair):
                return int(internal)
            print("That's not a valid pair, try again.")

    while True:
        text = input(f"Rank the pairs, most wanted out first, e.g. {', '.join(map(str, displayed))}: ")
        typed = parse_ranking(text)
        ranking = [p - 1 for p in typed] if typed else None

        # Listed all but one? Fill in the last one for them.
        if ranking and len(ranking) == len(allowed) - 1:
            missing = [p for p in allowed if p not in ranking]
            if len(missing) == 1:
                ranking.append(missing[0])

        if is_valid_ranking(ranking, pair_options, my_pair):
            return ranking
        print(f"List each of these pairs once, in order: {displayed}. Try again.")


# ---------- Island Hour ----------
# Bella's engine calls human_island_action(view) on the player's turn. view is the
# player's private view from island.agent_view(): only what they heard, their own
# budgets, and view["action_options"], the moves that are legal right now:
#   {"stay": bool, "move_to": [rooms], "start_with": [role keys], "leave": bool, "speak": bool}
# It returns the same action dict the AI's decoder returns:
#   {"kind": "stay"} / {"kind": "move", "room": "Beach"} / {"kind": "start", "target": "Villain"}
#   {"kind": "leave"} / {"kind": "speak", "text": "..."}
# (Lines INSIDE a 1-on-1 are asked separately, through human_speak.)

def my_room(view):
    return next((room for room, people in view.get("rooms", {}).items() if HUMAN_NAME in people), None)


def my_convo(view):
    return next((c for c in view.get("convos", []) if HUMAN_NAME in c.get("people", [])), None)


def island_clock(view):
    """'2 pm' from the view's clock (Island Time runs from 12 pm, one hour per step)."""
    from show_words import hour_text
    beats = view.get("settings", {}).get("beats") or 1
    return hour_text(12 + min(view.get("clock", 0), beats))


def island_menu(view, names=None):
    """Legal choices as a list of (label, action). No input(), so Streamlit can use it
    for buttons. A speak action has no text yet; ask for it once it's picked."""
    options = view.get("action_options", {})
    convo = my_convo(view)
    menu = []
    if options.get("speak"):
        menu.append(("Say something to everyone at the Fire Pit", {"kind": "speak"}))
    for target in options.get("start_with", []):
        menu.append((f"Start a private chat with {show_name(target, names)}", {"kind": "start", "target": target}))
    if options.get("leave"):
        others = [p for p in convo["people"] if p != HUMAN_NAME] if convo else []
        who = " and ".join(show_name(p, names) for p in others) or "this conversation"
        menu.append((f"Walk away from {who}", {"kind": "leave"}))
    for room in options.get("move_to", []):
        menu.append((f"Go to the {room}", {"kind": "move", "room": room}))
    if options.get("stay"):
        label = "Keep talking" if convo else stay_label(my_room(view))
        menu.append((label, {"kind": "stay"}))
    return menu


def stay_label(room):
    """Staying is always a legal move, but only the Fire Pit has a group talk to listen to."""
    return show_words.ISLAND_ACTIONS["listen" if room == "Fire Pit" else "stay"]["label"]


def is_valid_island_choice(choice, menu):
    """choice is what the player typed: a menu number from 1 to len(menu)."""
    choice = choice.strip()
    return choice.isdigit() and 1 <= int(choice) <= len(menu)


def island_situation(view, names=None):
    """A few lines telling the player where they are and what they can still do,
    in Julia's words from show_words.py. Line 0 is a header for the terminal (the
    app shows its own header and skips it); the app's "Your move" card shows the rest."""
    import show_words
    room = my_room(view)
    beats = view.get("settings", {}).get("beats") or 1
    step = min(view.get("clock", 0), beats - 1)
    last_call = show_words.is_last_call(step, beats)
    options = view.get("action_options", {})
    convo = my_convo(view)
    me = show_name(HUMAN_NAME, names)

    lines = [f"--- Island Time · {show_words.clock_label(step, beats)} | You're at the {room} ---"]
    if convo:
        others = " and ".join(show_name(p, names) for p in convo["people"] if p != HUMAN_NAME)
        lines.append(show_words.TURN_NOTICES["your_turn_in_chat"].format(other=others))
    elif last_call:
        lines.append(show_words.TURN_NOTICES["your_turn_last_call"].format(name=me))
    else:
        lines.append(show_words.your_turn_text(me, room == "Fire Pit", bool(options.get("move_to")),
                                               bool(options.get("start_with"))))
    lines.append(show_words.clock_label(step, beats))
    here = [show_name(p, names) for p in view.get("rooms", {}).get(room, []) if p != HUMAN_NAME]
    lines.append("Here with you: " + (", ".join(here) if here else "nobody"))
    moves = view.get("moves_left", {}).get(HUMAN_NAME)
    talks = view.get("convos_left", {}).get(HUMAN_NAME)
    if moves is not None and talks is not None:
        lines.append(show_words.allowance_text(moves, talks))
    if view.get("cooldown", {}).get(HUMAN_NAME):
        lines.append("You just finished a private chat, so you can't start another one yet.")
    return lines


def human_island_action(view):
    """The player's Island Hour turn in the terminal. Returns an engine action dict."""
    for line in island_situation(view):
        print(line)

    menu = island_menu(view)
    if not menu or [action for _, action in menu] == [{"kind": "stay"}]:
        print("Nothing else you can do right now, so you stay put.")
        return {"kind": "stay"}

    for number, (label, _) in enumerate(menu, start=1):
        print(f"  {number}: {label}")

    while True:
        choice = input(f"What do you do? [1-{len(menu)}]: ")
        if is_valid_island_choice(choice, menu):
            break
        print(f"Pick a number from 1 to {len(menu)}.")

    action = dict(menu[int(choice) - 1][1])
    if action["kind"] == "speak":
        action["text"] = human_speak("What do you say to the Fire Pit? ")
    return action


if __name__ == "__main__":
    # Quick test: python human.py (no API calls, no key needed)
    players = ["You", "Charmer", "Villain", "Loyalist", "Observer", "Chaos Agent"]
    pairs = [("You", "Charmer"), ("Villain", "Loyalist"), ("Observer", "Chaos Agent")]

    name = human_pick_name()
    print(f"You're on the show as {show_name('You')}")
    print("You said:", human_speak())
    partner = human_pick_partner(players)
    print(f"Partner: {show_name(partner)} (role key for the code: {partner})")
    print("Voted for pair:", human_vote([0, 1, 2], my_pair=0, pairs=pairs))

    print("\n--- Ranked voting test (4 pairs, you're in pair 0) ---")
    RANKED_VOTES = True
    pairs.append(("Paranoid", "Strategist"))
    print("Your ranking:", human_vote([0, 1, 2, 3], my_pair=0, pairs=pairs))