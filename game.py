"""Agent Island's rule engine and terminal runner.

Run this file to start the terminal game.
Importing it does not initialize an AI client or start a game.
Published team functions are connected; the launcher uses confirmed team policies.
"""

import inspect
import io
import os
import random
import re
import uuid
import threading
from contextlib import contextmanager, redirect_stdout
from copy import deepcopy
from pathlib import Path


HUMAN_NAME = "You"
DEFAULT_PRIVATE_VISIBILITY = "participants"
DEFAULT_QUOTA_POLICY = "starter"

DEFAULT_PLAYERS = [
    HUMAN_NAME,
    "Charmer",
    "Villain",
    "Loyalist",
    "Observer",
    "Chaos Agent",
]
QUICK_PLAYERS = [HUMAN_NAME, "Charmer", "Villain", "Loyalist", "Chaos Agent", "Paranoid"]
STANDARD_PLAYERS = DEFAULT_PLAYERS + ["Paranoid", "Strategist"]

NO_INPUT = object()


def future_hooks():
    """Placeholders to connect after agreeing on team interfaces."""
    return {
        "guess_human": None,
        "human_ever_named": None,
        "partner_line": None,
        "deliberation_line": None,
        "pick_spokesperson": None,
        "choose_pairs": None,
        "interview_bio": None,
        "interview_questions": None,
        "interview_answer": None,
        "pair_pitch": None,
        "pitch_idea": None,
        "jury_vote": None,
        "break_tie": None,
        "write_notes": None,
        # Engine adapter slots only; external formats are not yet agreed.
        "island_action": None,
        "decode_island_action": None,
        "island_line": None,
        "island_answer": None,
        "island_offscreen": None,
        "decode_island_offscreen": None,
        "island_reflect": None,
        "decode_island_reflection": None,
        "island_read": None,  # THE ISLAND'S READ on the player after each chat with them
        "explain_calls": None,  # CAESAR'S REASONS for his calls, written when the game ends
        "island_vote": None,
        "decode_island_vote": None,
        "human_island_action": None,
        "round_twist": None,
        "decode_round_twist": None,
        "host_prediction": None,
        "decode_host_prediction": None,
        "round_decision": None,
    }


# The AI prompts read one shared name table (agents.SHOW_NAMES). Each game keeps its own names in
# services["names"]; game_cast() copies them in under this lock for each step and then puts the table back, so
# two games on one server (the public preview) can never borrow each other's cast mid-step.
CAST_LOCK = threading.RLock()


@contextmanager
def game_cast(services):
    """with game_cast(services): one game's names in every prompt, then the table is put back.
    Held under CAST_LOCK, so no other game can step (or swap names) in between."""
    import agents
    import host
    with CAST_LOCK:
        before = dict(agents.SHOW_NAMES)
        rules = (agents.GAME_RULES, agents.SCENE_RULES, host.HOST_PERSONALITY)
        agents.use_cast({role: name for role, name in services["names"].items() if role in agents.DEFAULT_CAST})
        if HUMAN_NAME in services["names"]:
            agents.SHOW_NAMES[HUMAN_NAME] = services["names"][HUMAN_NAME]
        # This game's pronouns (everyone's, the player's own pick included), only while it steps
        line = agents.game_pronouns_line(services.get("pronouns"))
        if line:
            agents.GAME_RULES, agents.SCENE_RULES, host.HOST_PERSONALITY = (text + line for text in rules)
        try:
            yield
        finally:
            agents.GAME_RULES, agents.SCENE_RULES, host.HOST_PERSONALITY = rules
            agents.use_cast({role: name for role, name in before.items() if role in agents.DEFAULT_CAST})
            if HUMAN_NAME in before:
                agents.SHOW_NAMES[HUMAN_NAME] = before[HUMAN_NAME]


def deal_cast(services, rng=None):
    """Deal this game a random cast (names to personalities) and remember it in its services."""
    import agents
    cast = agents.deal_cast(rng) if rng else agents.deal_cast()
    services["names"].update(cast)
    return cast


def load_services(hooks=None, *, connect_team=True):
    """Load published team adapters, optionally disabling them for rule tests."""
    from agents import (
        PERSONALITIES,
        SHOW_NAMES,
        agent_intro,
        agent_speak,
        agent_confess,
        agent_vote,
        agent_write_notes,
    )
    from host import (
        host_open,
        host_announce_pairs,
        host_announce_elimination,
    )
    from human import human_speak, human_vote, human_pick_name, is_valid_player_name
    from save import save_game

    services = {
        "names": dict(SHOW_NAMES),  # this game's own copy: two games never share one cast table
        "active_roles": set(PERSONALITIES),
        "intro": agent_intro,
        "speak": agent_speak,
        "confess": agent_confess,
        "vote": agent_vote,
        "host_open": host_open,
        "host_pairs": host_announce_pairs,
        "host_elimination": host_announce_elimination,
        "human_speak": human_speak,
        "human_vote": human_vote,
        "human_pick_name": human_pick_name,
        "validate_name": is_valid_player_name,
        **future_hooks(),
        "write_notes": agent_write_notes,
        "save_game": save_game,
    }

    if connect_team:
        from adapters import island_hooks
        services.update(island_hooks())
        from agents import interview_bio, agent_interview_answer, agent_self_intro, agent_partner_wish, agent_casting_picks
        from host import host_interview_questions, host_interview_question, host_interview_close
        services.update(interview_bio=interview_bio,
                        interview_questions=host_interview_questions,  # the old 2-line batch
                        interview_self_intro=agent_self_intro,
                        interview_question=host_interview_question,
                        interview_answer=agent_interview_answer,
                        interview_close=host_interview_close,
                        partner_wish=agent_partner_wish,
                        casting_picks=agent_casting_picks)
        services["team_private_visibility"] = DEFAULT_PRIVATE_VISIBILITY

    import llm
    fake = getattr(llm, "FAKE_AI", None)
    services["ai_mode"] = ("fake" if fake else "real") if type(fake) is bool else "unknown"
    services["model"] = getattr(llm, "MODEL", None)
    services["provider"] = getattr(llm, "AI_PROVIDER", None)

    if hooks is not None:
        unknown = set(hooks) - set(future_hooks())
        if unknown:
            raise ValueError("Unknown future adapter key.")
        if any(value is not None and not callable(value) for value in hooks.values()):
            raise ValueError("Future adapters must be callable or None.")
        services.update(hooks)

    return services


def new_game(players=None, *, island_mode=None, private_visibility=None,
             quota_policy=None, pick_name=False):
    players = list(
        (QUICK_PLAYERS if island_mode == "quick" else DEFAULT_PLAYERS) if players is None else players
    )

    if len(players) < 4 or len(players) % 2:
        raise ValueError(
            "The game needs an even number of at least four players."
        )

    if any(
        not isinstance(name, str) or not name
        for name in players
    ):
        raise ValueError(
            "Every player needs a non-empty role key."
        )

    if (
        len(set(players)) != len(players)
        or players.count(HUMAN_NAME) != 1
    ):
        raise ValueError(
            "Players must be unique and include exactly one 'You'."
        )

    if island_mode is not None:
        from island import SETTINGS
        if island_mode not in SETTINGS:
            raise ValueError("Only Quick and Standard are in the final-week scope.")
        if len(players) != SETTINGS[island_mode]["players"]:
            raise ValueError("The initial roster does not match the selected game length.")
    if private_visibility not in (None, "participants", "room"):
        raise ValueError("Unknown private-room visibility policy.")
    if quota_policy not in (None, "both", "starter"):
        raise ValueError("Unknown invitation quota policy.")

    return {
        "phase": "name" if pick_name else "opening",
        "island_mode": island_mode,
        "island_policies": {"private_visibility": private_visibility, "quota_policy": quota_policy},
        "round": 0,
        "cast": players[:],
        "public_order": {person: i for i, person in enumerate(random.sample(players, len(players)))},
        "features": {},
        "human_guesses": [],
        "required_guesses": [],
        "human_named": None,
        "secret_win": False,
        "jury_winner": None,
        "pair_chats": [],
        "player_picks": [],
        "interview_bios": {},
        "interview_questions": {},
        "interview_asked": [],
        "intro_answers": {},
        "players": players,
        "pairs": [],
        "pairing_status": None,
        "pairing_announcement": None,
        "pairing_lines": None,  # Caesar's line for each pair, same order as "pairs" (None: random pairs)
        "pairing_send_off": None,
        "partner_wishes": [],  # [{"wisher", "wish", "why", "granted"}]: Caesar and the reveal only
        "transcript": [],
        "confessionals": {},
        "notes": {},
        "player_notebook": [],
        "votes": {},
        "eliminated": [],
        "round_history": [],
        "final_pitches": {},
        "jury_votes": {},
        "winner": None,
        "reveal_data": None,
        "scores": {},
        "turn_index": 0,
        "waiting_for": None,
        "blocked_reason": None,
        "events": [],
        "immune_pairs": [],
        "_host_predictions": [],
        "popularity_policy": {"minimum_weight": 1.0, "popularity_scale": 1.0},
        "action_notices": [],
        "dialogue_log": [],
        "recording_version": 1,
        "ai_mode": "unknown",
        "provider": None,
    }


def show(name, names):
    if name not in names and name != HUMAN_NAME:
        raise ValueError(
            "A contestant is missing a show-name mapping."
        )

    return names.get(name, name)


BALLOT_HEADING = "Tonight's ballot:"  # shown above the pairs right before a vote


def format_pairs(pairs, names):
    # Player-facing, so pairs are numbered from 1 (the code still counts from 0)
    return "\n".join(
        f"Pair {i + 1}: {show(a, names)} & {show(b, names)}"
        for i, (a, b) in enumerate(pairs)
    )


def jury_ballot_for(goes_home):
    """Every vote the player sees sends a pair home, the jury's too. The engine still counts a
    juror's ballot as the finalist pair that STAYS (and wins), so the human's choice is converted
    here, at the input boundary: send pair 0 home -> ballot 1, send pair 1 home -> ballot 0.
    Saved jury_votes keep meaning "the pair this juror kept", for evaluate.py and the reveal."""
    if goes_home not in (0, 1) or type(goes_home) is not int:
        raise ValueError("The jury sends home finalist pair 0 or 1.")
    return 1 - goes_home


def totals_text(totals, pairs, names, send_home=False):
    """Vote totals in words, one line per pair: 'Pair 1 (Abel & Dylan): 2 votes'.
    send_home=True labels them '... 2 votes to send home' (the jury's)."""
    from show_words import vote_line
    return "\n".join(
        vote_line(i + 1, f"{show(pairs[i][0], names)} & {show(pairs[i][1], names)}", totals.get(i, 0), send_home)
        for i in range(len(pairs))
    )


def make_pairs(players):
    if (
        not players
        or len(players) % 2
        or len(set(players)) != len(players)
    ):
        raise ValueError(
            "Pairing needs a non-empty, unique, even-sized roster."
        )

    shuffled = list(players)
    random.shuffle(shuffled)

    return [
        (shuffled[i], shuffled[i + 1])
        for i in range(0, len(shuffled), 2)
    ]


def checked_pairing(result, players):
    """Validate the engine-owned pairing adapter contract, not a guessed AI API.

    An adapter returns {'pairs': [[role, role], ...], 'announcement': public_text}.
    This matches the published host_pick_pairs return format.
    Every active role must occur exactly once, with no invented contestants.
    """
    if not isinstance(result, dict):
        raise ValueError("A pairing adapter must return pairs and a public announcement.")
    pairs = result.get("pairs")
    if not isinstance(pairs, (list, tuple)) or len(pairs) * 2 != len(players):
        raise ValueError("The pairing must cover the entire active roster.")
    flattened, checked = [], []
    for pair in pairs:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError("Each pair must contain exactly two role keys.")
        if any(not isinstance(name, str) or name not in players for name in pair):
            raise ValueError("Pairs may contain only active role keys.")
        checked.append(tuple(pair))
        flattened.extend(pair)
    if len(set(flattened)) != len(players) or set(flattened) != set(players):
        raise ValueError("Every active contestant must appear exactly once.")
    return checked, checked_text(result.get("announcement"))


def prepare_pairing(state, services):
    """Choose pairs once; invalid adapter output falls back to random pairing.

    choose_pairs is connected to the published host_pick_pairs function through
    the shared adapters module. Only public data reaches that adapter.
    """
    if state.get("_pairing_draft"):
        state.update(deepcopy(state.pop("_pairing_draft")))
    if state.get("pairing_status") is not None:
        return
    collect_partner_wishes(state, services)
    callback = services.get("choose_pairs")
    pairs, announcement = None, None
    reason = "adapter_not_connected"
    if callback is not None:
        view = {
            "players": state["players"][:], "transcript": state["transcript"][:],
            "player_picks": state.get("player_picks", [])[:],
            "bios": deepcopy(state.get("interview_bios", {})),
            "questions": deepcopy(state.get("interview_questions", {})),
            "answers": deepcopy(state.get("intro_answers", {})),
            "names": {name: show(name, services["names"]) for name in state["players"]},
            "notebook": deepcopy(state.get("caesar_notebook") or {}),  # Caesar's own interview notes
            "wishes": deepcopy(state.get("partner_wishes") or []),  # private: only Caesar sees these
        }
        try:
            with redirect_stdout(io.StringIO()):
                result = callback(view)
            pairs, announcement = checked_pairing(result, state["players"])
            lines = result.get("pair_lines")
            if isinstance(lines, list) and len(lines) == len(pairs) and all(isinstance(l, str) and l.strip() for l in lines):
                state["pairing_lines"] = [checked_text(l) for l in lines]  # same order as state["pairs"]
                state["pairing_send_off"] = checked_text(result.get("send_off") or "") if result.get("send_off") else None
        except (ValueError, TypeError):
            reason = "invalid_adapter_output"
    if callback is not None:
        output_check(state, "pairing", pairs is not None)
    if pairs is None:
        pairs = make_pairs(state["players"])
        state["pairing_status"] = {"source": "random", "reason": reason}
    else:
        state["pairing_status"] = {"source": "host", "reason": None}
    state["pairs"] = pairs
    state["pairing_announcement"] = announcement
    if state["pairing_status"]["source"] != "host":
        state["pairing_lines"], state["pairing_send_off"] = None, None  # random pairs: cards without lines
    partner_of = {a: b for pair in pairs for a, b in (pair, pair[::-1])}
    for row in state.get("partner_wishes") or []:  # for the reveal: did Caesar grant it?
        row["granted"] = bool(row.get("wish")) and partner_of.get(row["wisher"]) == row["wish"]


def collect_partner_wishes(state, services):
    """Before Caesar pairs everyone, each contestant privately names who they'd like as a partner,
    from the public interviews alone. Only Caesar sees the wishes; the reveal shows them.
    The human can wish too, once the screen offers it: state["player_partner_wish"] (a role key).
    Skipped when the service isn't connected, and never repeated on a saved game."""
    wish = services.get("partner_wish")
    if not callable(wish) or state.get("partner_wishes"):
        return
    players = state["players"]
    rows = []
    for name in players:
        if name == HUMAN_NAME:
            picked = state.get("player_partner_wish")
            if picked in players and picked != HUMAN_NAME:
                rows.append({"wisher": HUMAN_NAME, "wish": picked, "why": ""})
            continue
        try:
            with redirect_stdout(io.StringIO()):
                row = wish(name, state["transcript"][:], players[:])
        except (ValueError, TypeError):
            row = None
        ok = isinstance(row, dict) and row.get("wish") in players and row.get("wish") != name
        rows.append({"wisher": name, "wish": row["wish"] if ok else None,
                     "why": checked_text(row.get("why") or "") if ok and row.get("why") else ""})
    state["partner_wishes"] = rows


def find_my_pair(name, pairs):
    for i, pair in enumerate(pairs):
        if name in pair:
            return i

    return None


def eligible_pairs(state, name):
    own_pair = find_my_pair(name, state["pairs"])

    if own_pair is None:
        raise ValueError(
            "An active voter is missing from the pairs."
        )

    return [
        i
        for i in range(len(state["pairs"]))
        if i != own_pair and i not in state.get("immune_pairs", [])
    ]


def apply_immunity(state, pair_number):
    """Apply a validated immunity decision; never ask AI to enforce it."""
    if not state.get("settings", {}).get("twists", False) or state.get("round") != 1:
        raise ValueError("Immunity is available only in Standard round one.")
    if len(state["pairs"]) <= 2 or type(pair_number) is not int or not 0 <= pair_number < len(state["pairs"]):
        raise ValueError("Immunity requires a valid pair in an elimination round.")
    if state.get("immune_pairs") and state["immune_pairs"] != [pair_number]:
        raise ValueError("Only one pair can receive immunity in a round.")
    state["immune_pairs"] = [pair_number]


def record_host_prediction(state, pair_number):
    """Store a secret prediction without publishing it or awarding scores."""
    if type(pair_number) is not int or not 0 <= pair_number < len(state["pairs"]):
        raise ValueError("The prediction must select an active pair.")
    if pair_number in state.get("immune_pairs", []):
        raise ValueError("The host cannot predict an immune pair's elimination.")
    if any(row["round"] == state["round"] for row in state["_host_predictions"]):
        raise ValueError("The host already predicted this round.")
    state["_host_predictions"].append({
        "round": state["round"], "pair_number": pair_number, "pairs": state["pairs"][:],
    })


def validate_ballot(ballot, options):
    """Accept current single votes or future complete rankings."""
    if type(ballot) is int:
        if ballot not in options:
            raise ValueError(
                "Vote must target an eligible pair."
            )

        return ballot

    if isinstance(ballot, list):
        if (
            any(type(item) is not int for item in ballot)
            or len(ballot) != len(options)
            or len(set(ballot)) != len(ballot)
            or set(ballot) != set(options)
        ):
            raise ValueError(
                "A ranking must include each eligible pair exactly once."
            )

        return ballot[:]

    raise ValueError(
        "Vote must be a pair number or a complete ranking."
    )


def vote_result(votes, pair_count=None):
    if not votes:
        raise ValueError(
            "Cannot count votes: no votes provided."
        )

    ballots = list(votes.values())

    ranked = all(
        isinstance(ballot, list)
        for ballot in ballots
    )

    if not ranked and not all(
        type(ballot) is int
        for ballot in ballots
    ):
        raise ValueError(
            "All ballots must use the same voting format."
        )

    if ranked:
        for ballot in ballots:
            if not ballot:
                raise ValueError(
                    "Ranked ballots cannot be empty."
                )

            if (
                any(
                    type(item) is not int or item < 0
                    for item in ballot
                )
                or len(set(ballot)) != len(ballot)
                or (
                    pair_count is not None
                    and any(
                        item >= pair_count
                        for item in ballot
                    )
                )
            ):
                raise ValueError(
                    "Ranked ballots contain invalid or duplicate pair numbers."
                )

    tally = (
        {}
        if pair_count is None
        else dict.fromkeys(range(pair_count), 0)
    )

    for ballot in ballots:
        choice = ballot[0] if ranked else ballot

        if type(choice) is not int or choice < 0:
            raise ValueError("Invalid pair number.")

        if pair_count is not None and choice not in tally:
            raise ValueError(
                "Vote targets a pair outside the ballot."
            )

        tally[choice] = tally.get(choice, 0) + 1

    highest = max(tally.values())

    tied = [
        number
        for number, count in tally.items()
        if count == highest
    ]

    second_counts = {}

    if ranked and len(tied) > 1:
        second_counts = dict.fromkeys(tied, 0)

        for ballot in ballots:
            if (
                len(ballot) > 1
                and ballot[1] in second_counts
            ):
                second_counts[ballot[1]] += 1

        highest_second = max(second_counts.values())

        tied = [
            number
            for number in tied
            if second_counts[number] == highest_second
        ]

    return {
        "totals": tally,
        "second_choices": second_counts,
        "tied": tied,
        "ranked": ranked,
    }


def count_votes(votes):
    result = vote_result(votes)

    if len(result["tied"]) > 1:
        raise ValueError(
            "A vote tie requires the host tie-break hook."
        )

    return result["tied"][0]


def eliminate_pair(state, pair_number):
    if (
        type(pair_number) is not int
        or not 0 <= pair_number < len(state["pairs"])
    ):
        raise ValueError(
            "Invalid elimination pair number."
        )

    pair = state["pairs"][pair_number]

    if (
        len(pair) != 2
        or any(
            name not in state["players"]
            for name in pair
        )
    ):
        raise ValueError(
            "The selected pair is not an active pair."
        )

    state["players"] = [
        name
        for name in state["players"]
        if name not in pair
    ]

    state["pairs"].pop(pair_number)
    state["eliminated"].extend(pair)

    return pair


def output_check(state, kind, valid):
    """Count normalized provider outcomes, never store raw private model output."""
    state.setdefault("structured_output_audit", []).append(
        {"kind": kind, "round": state["round"], "valid": bool(valid)})


def checked_text(text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError(
            "A turn must contain non-empty text."
        )

    return text.strip()


def public_line(state, speaker, text):
    text = checked_text(text)
    message = f"{speaker}: {text}"

    state["transcript"].append(message)
    state["events"].append(message)
    for heard in state.get("_heard", {}).values():
        heard.append(message)
    from island import record_dialogue
    record_dialogue(state, speaker, text, "public", state.get("cast", state["players"]))


def move_to(state, phase):
    state.update(
        phase=phase,
        turn_index=0,
        waiting_for=None,
        blocked_reason=None,
    )


def need_input(state, kind, value):
    if value is NO_INPUT:
        state["waiting_for"] = kind
        return True

    return False


def block(state, message):
    state["blocked_reason"] = message
    return state


def call_with_notes(callback, arguments, state, name):
    """Pass only this contestant's own private notes."""
    parameters = inspect.signature(callback).parameters
    private = {}
    if "my_notes" in parameters:
        private["my_notes"] = state["notes"].get(name, [])[:]
    if "my_opinions" in parameters:
        private["my_opinions"] = deepcopy(state.get("opinions", {}).get(name, {}))
    return callback(*arguments, **private)


def heard_transcript(state, name):
    if state.get("island_mode") and name in state.get("_heard", {}):
        return state["_heard"][name][:]
    return state["transcript"][:]


def begin_social_phase(state):
    if state.get("island_mode") is None:
        move_to(state, "talk")
        return
    from island import SETTINGS
    state["settings"] = dict(SETTINGS[state["island_mode"]])
    state["settings"]["twists"] = state["settings"]["twists"] and state["round"] == 1
    move_to(state, "round_twist")


def host_tie_break(state, services, result, purpose):
    callback = services.get("break_tie")

    if callback is None:
        block(
            state,
            "Waiting for a team-provided host tie-break adapter.",
        )
        return None

    decision = callback(
        state["transcript"][:],
        state["pairs"][:],
        result["tied"][:],
        purpose,
        **caesar_memory_kwargs(callback, state),
    )

    if decision is None:
        block(state, "Caesar's tie-break is unavailable after one retry.")
        return None
    if (
        not isinstance(decision, dict)
        or type(decision.get("pair_number")) is not int
        or decision["pair_number"] not in result["tied"]
        or not isinstance(decision.get("reason"), str)
        or not decision["reason"].strip()
    ):
        raise ValueError(
            "Host tie-break must choose a tied pair and give a reason."
        )

    def pair_names(match):
        number = int(match.group(1))
        if 0 <= number < len(state["pairs"]):
            return " & ".join(show(person, services["names"]) for person in state["pairs"][number])
        return "that pair"
    reason = re.sub(r"\bPair\s+(\d+)\b", pair_names, decision["reason"], flags=re.I)
    public_line(state, "Caesar", reason)

    return decision["pair_number"]


def announce_immunity(state, names, pair_number, announcement=None):
    """Show the checked outcome and Caesar's public line, never the raw decision."""
    pair = state["pairs"][pair_number]
    label = f"{show(pair[0], names)} & {show(pair[1], names)}"
    public_line(state, "Game", f"IMMUNITY: {label}")
    text = announcement.strip() if isinstance(announcement, str) else ""
    # The announcement is a public field. Reject obvious prediction disclosure;
    # this guard does not claim to prove the meaning of arbitrary model text.
    if not text or re.search(r"\b(?:predict\w*|forecast\w*|secret\w*)\b", text, re.I):
        text = f"{label}, your pair is safe from elimination this round."
    public_line(state, "Caesar", text)


def advance_interview(state, services, player_input):
    """Published interview API. One public line per step, so the screen can pace them.

    With Julia's interview services (the real game), every interview is 4 lines:
      1. the contestant's self-intro (services["interview_self_intro"]; the human's is built
         from their casting answers, so they don't type anything here)
      2. Caesar's question, built on that intro (services["interview_question"])
      3. their answer (the human types this one)
      4. Caesar's reaction plus his notebook card (services["interview_close"])
    Without them, it's the old 2-line interview from one up-front batch of questions.
    Host callbacks get only role keys and public lines, never the game state.
    """
    required = ("interview_bio", "interview_questions", "interview_answer")
    if any(not callable(services.get(key)) for key in required):
        return block(state, "Waiting for the complete published interview interface.")
    self_intro = services.get("interview_self_intro")
    ask_one = services.get("interview_question")
    close = services.get("interview_close")
    four_lines = callable(self_intro) and callable(ask_one)
    if not state.get("interview_order"):
        picks = state.get("player_picks", [])
        if (not isinstance(picks, list) or len(picks) > 3 or
                any(not isinstance(pick, str) or not pick.strip() or len(pick) > 100 for pick in picks)):
            raise ValueError("Casting picks must contain up to three non-empty phrases.")
        roster = state["players"][:]
        # Everyone's casting answers: the human's from the form, each contestant's dealt fresh this game
        dealer = services.get("casting_picks")
        cast_picks = state.setdefault("cast_picks", {})
        for name in roster:
            if name != HUMAN_NAME and callable(dealer) and name not in cast_picks:
                cast_picks[name] = list(dealer(name))
        with redirect_stdout(io.StringIO()):
            bios = {name: checked_text(services["interview_bio"](
                        name, picks[:] if name == HUMAN_NAME else cast_picks.get(name, [])))
                    for name in roster}
            questions = {} if four_lines else services["interview_questions"](roster[:], dict(bios))
        if not four_lines:
            if not isinstance(questions, dict) or set(questions) != set(roster):
                raise ValueError("Interview questions must map every active role key to one question.")
            questions = {name: checked_text(questions[name]) for name in roster}
        state["interview_bios"] = bios
        state["player_bio"] = bios[HUMAN_NAME]
        state["interview_questions"] = questions  # four-line interviews fill this one at a time
        # Interview in a random order: state["players"] starts with the human, so
        # going in that order meant the human always answered first (a giveaway)
        state["interview_order"] = random.sample(roster, len(roster))
        if (state.get("demo_interview_first") or os.environ.get("AGENT_ISLAND_DEMO") == "1") and HUMAN_NAME in roster:
            # Class demo only (this game's demo_interview_first, or AGENT_ISLAND_DEMO=1): the human goes first, so the audience fills in
            # casting and answers Caesar straight away. Normal games stay random.
            state["interview_order"] = [HUMAN_NAME] + [r for r in state["interview_order"] if r != HUMAN_NAME]
    order = state["interview_order"]
    name = order[state["turn_index"]]
    speaker = show(name, services["names"])
    asked = state.setdefault("interview_asked", [])
    log = state.setdefault("interview_log", {}).setdefault(name, [])  # this interview, line by line
    intros = state.setdefault("interview_self_intros", {})

    # Line 1: the self-intro
    if four_lines and name not in intros:
        with redirect_stdout(io.StringIO()):
            if name == HUMAN_NAME:
                line = self_intro(name, state["interview_bios"][name],
                                  state.get("player_fun_fact"), state.get("player_picks", [])[:])
            else:
                line = self_intro(name, state["interview_bios"][name])
        line = checked_text(line)
        public_line(state, speaker, line)
        log.append(f"{speaker}: {line}")
        intros[name] = line
        return state

    # Line 2: Caesar's question
    if name not in asked:
        if four_lines:
            with redirect_stdout(io.StringIO()):
                state["interview_questions"][name] = checked_text(ask_one(name, intros[name]))
        question = state["interview_questions"][name]
        public_line(state, "Caesar", question)
        log.append(f"Caesar: {question}")
        state["interview_current_question"] = question
        asked.append(name)
        return state

    # Line 3: the answer
    answers = state.setdefault("interview_answers", {}).setdefault(name, [])
    if not answers:
        if name == HUMAN_NAME:
            if need_input(state, "intro", player_input):
                return state
            answer = checked_text(player_input)
        else:
            earlier = log[:-1] if four_lines else None  # their own intro, so the answer stays consistent
            answerer = services["interview_answer"]
            extra = {}  # the interviews before this one, for answerers that take them (the agents' does)
            if earlier and "before" in inspect.signature(answerer).parameters:
                logs = state.get("interview_log") or {}
                extra["before"] = [line for role in order[:state["turn_index"]] for line in logs.get(role, [])]
            with redirect_stdout(io.StringIO()):
                if earlier:
                    answer = checked_text(answerer(name, state["interview_current_question"], earlier, **extra))
                else:
                    answer = checked_text(services["interview_answer"](name, state["interview_current_question"]))
        public_line(state, speaker, answer)
        log.append(f"{speaker}: {answer}")
        answers.append(answer)
        state.setdefault("intro_answers", {})[name] = answer
        state["waiting_for"] = None
        if callable(close):
            return state  # Caesar speaks next

    # Line 4: Caesar's reaction and his notebook card
    elif callable(close):
        own_lines = ([intros[name]] if name in intros else []) + answers
        extra = {}  # the interviews already heard today, for closers that take them (Caesar's does)
        if "earlier" in inspect.signature(close).parameters:
            logs = state.get("interview_log") or {}
            extra["earlier"] = [line for role in order[:state["turn_index"]] for line in logs.get(role, [])]
        with redirect_stdout(io.StringIO()):
            result = close(name, log[:], own_lines, **extra)
        reaction = checked_text(result.get("reaction") or "Thank you.")
        public_line(state, "Caesar", reaction)
        log.append(f"Caesar: {reaction}")
        entry = result.get("entry")
        notebook = state.setdefault("caesar_notebook", {})  # shown to the human, never to contestants
        notebook[name] = ({"id": f"interview_{name}", "contestant": name, "name": speaker,
                           "phase": "interview", "source_lines": log[:], **entry} if entry else None)

    state["interview_current_question"] = None
    state["turn_index"] += 1
    if state["turn_index"] == len(state["players"]):
        move_to(state, "pairing")
    return state


def caesar_memory_kwargs(callback, state):
    """Hand Caesar his notebook, but only to host functions that accept it (memory=...)."""
    try:
        accepts = "memory" in inspect.signature(callback).parameters
    except (TypeError, ValueError):
        accepts = False
    return {"memory": deepcopy(state.get("caesar_notebook") or {})} if accepts else {}


# Caesar moments whose notebook citations the player may see as they happen. Immunity and
# secret predictions stay hidden until the reveal.
PUBLIC_CAESAR_MOMENTS = {"pairing", "elimination", "tie-break"}


def collect_caesar_traces(state):
    """After each step: store what Caesar retrieved and cited, and which notebook cards he used.
    Traces stay in the saved state for the reveal, Producer view and evaluation."""
    try:
        import caesar_memory
    except ImportError:
        return
    notebook_ids = {e["id"] for e in (state.get("caesar_notebook") or {}).values() if e}
    for trace in caesar_memory.drain_traces():
        state.setdefault("caesar_trace", []).append(trace)  # every trace, kept private until the reveal
        if trace["moment"] not in PUBLIC_CAESAR_MOMENTS:
            continue  # immunity reasoning and secret predictions never light anything up
        used = [i for i in trace["cited"] if i in notebook_ids]
        state["notebook_used"] = used  # only his LATEST public decision's cards; [] clears the marks
        if used:
            state.setdefault("notebook_citations", {})[trace["line"]] = used
        heard = [i for i in trace["cited"] if str(i).startswith("line_")]  # something said on the island
        if heard and not trace.get("fallback"):
            state.setdefault("island_citations", {})[trace["line"]] = heard


class StepBusy(RuntimeError):
    """A concurrent callback must wait for the in-flight engine action."""


_STEP_LOCK = threading.Lock()


def step(state, services, player_input=NO_INPUT, *, expected_revision=None):
    """Commit one complete action atomically; reruns never see partial mutations."""
    if not _STEP_LOCK.acquire(blocking=False):
        raise StepBusy("The engine is already advancing. Please wait.")
    try:
        revision = state.get("step_revision", 0)
        if expected_revision is not None and expected_revision != revision:
            raise StepBusy("This action has already been handled.")
        pending = deepcopy(state)
        try:
            import caesar_memory
            caesar_memory.reset_traces()
        except ImportError:
            pass
        try:
            _step(pending, services, player_input)
            collect_caesar_traces(pending)
        except BaseException:
            # Keep a completed pairing decision private if its announcement failed.
            # Retrying reuses that decision, but no partial public result is committed.
            if state.get("phase") == "pairing" and pending.get("pairing_status") is not None:
                keys = ("pairs", "pairing_status", "pairing_announcement", "pairing_lines",
                        "pairing_send_off", "partner_wishes", "player_partner_wish")
                state["_pairing_draft"] = {k: deepcopy(pending[k]) for k in keys if k in pending}
            raise
        pending["step_revision"] = revision + 1
        state.clear()
        state.update(pending)
        return state
    finally:
        _STEP_LOCK.release()


def _step(state, services, player_input=NO_INPUT):
    """Advance one action or wait for input or a missing adapter.

    Only events and public transcript entries are public.
    The full state contains private information.
    """
    state["events"] = []
    state["event_meta"] = []  # island.tag_event's description of each event, by its place in events
    state["blocked_reason"] = None
    if state.get("ai_mode", "unknown") == "unknown":
        state["ai_mode"] = services.get("ai_mode", "unknown")
        state["model"] = services.get("model")
        state["provider"] = services.get("provider")

    features = state.setdefault("features", {})
    features.update(detection=bool(services.get("guess_human") and state.get("island_mode")),
                    partner_chat=bool(services.get("partner_line") and state.get("island_mode")),
                    starting_rooms=bool(services.get("partner_line") and state.get("island_mode")),
                    deliberation=bool(services.get("deliberation_line") and state.get("island_mode")))
    names = services["names"]
    phase = state["phase"]

    if phase == "finished":
        return state

    if (
        player_input is not NO_INPUT
        and state["waiting_for"] is None
    ):
        raise ValueError(
            "The engine is not waiting for player input."
        )

    if phase == "name":
        if need_input(state, "name", player_input):
            return state
        name = checked_text(player_input)
        validator = services.get("validate_name")
        if validator is None or not validator(name):
            raise ValueError("Choose an available, valid show name.")
        names[HUMAN_NAME] = name
        state["player_display_name"] = name
        move_to(state, "opening")

    elif phase == "opening":
        for name in state["cast"]:
            show(name, names)

            if (
                name != HUMAN_NAME
                and name not in services["active_roles"]
            ):
                raise ValueError(
                    "A selected AI personality is not enabled in agents.py."
                )

        public_line(
            state,
            "Caesar",
            services["host_open"](random.sample(state["cast"], len(state["cast"]))),
        )

        move_to(state, "intro")

    elif phase in ("partner_chat", "vote_huddle", "notebook", "final_guesses", "jury_deliberation"):
        from round_flow import advance
        advance(state, services, player_input)

    elif phase == "confessionals" and features["detection"]:
        from round_flow import confessionals
        confessionals(state, services)

    elif phase == "intro" and any(services.get(key) is not None for key in
                                   ("interview_bio", "interview_questions", "interview_answer")):
        advance_interview(state, services, player_input)

    elif phase in (
        "intro",
        "talk",
        "confessionals",
        "vote",
    ):
        name = state["players"][state["turn_index"]]

        kind = {
            "intro": "intro",
            "talk": "speak",
            "confessionals": "confess",
            "vote": "vote",
        }[phase]

        if (
            name == HUMAN_NAME
            and need_input(state, kind, player_input)
        ):
            return state

        if name == HUMAN_NAME:
            answer = player_input

        elif phase == "intro":
            answer = services["intro"](name)

        elif phase in ("talk", "confessionals"):
            callback = services[
                "speak" if phase == "talk" else "confess"
            ]

            answer = call_with_notes(
                callback,
                (
                    name,
                    heard_transcript(state, name),
                    state["pairs"][:],
                ),
                state,
                name,
            )

        else:
            # Suppress private reasoning printed by agent_vote.
            captured = io.StringIO()

            with redirect_stdout(captured):
                if state.get("island_mode"):
                    callback = services.get("island_vote")
                    decoder = services.get("decode_island_vote")
                    if callback is None or decoder is None:
                        return block(state, "Waiting for agreed opinion-aware voting adapters.")
                    from island import agent_view
                    raw = callback(name, agent_view(state, name))
                    answer = decoder(raw)
                else:
                    answer = call_with_notes(
                        services["vote"],
                        (
                            name,
                            heard_transcript(state, name),
                            state["pairs"][:],
                            "" if features["detection"] else state["confessionals"].get(name, ""),
                        ),
                        state,
                        name,
                    )

            if "[ask_ai]" in captured.getvalue():
                state["events"].append(
                    "AI vote encountered a retry or fallback."
                )

        if phase == "vote":
            try:
                ballot = validate_ballot(answer, eligible_pairs(state, name))
            except ValueError:
                if name != HUMAN_NAME:
                    output_check(state, "vote", False)
                raise
            if name != HUMAN_NAME:
                output_check(state, "vote", True)
            previous = next(iter(state["votes"].values()), NO_INPUT)
            if previous is not NO_INPUT and isinstance(previous, list) != isinstance(ballot, list):
                raise ValueError(
                    "Human and AI ballots must use the same format. "
                    "Keep ranked voting disabled until both input providers support it."
                )
            state["votes"][name] = ballot

        elif phase == "confessionals":
            state["confessionals"][name] = checked_text(answer)

        else:
            public_line(
                state,
                show(name, names),
                answer,
            )

        state["waiting_for"] = None
        state["turn_index"] += 1

        if state["turn_index"] == len(state["players"]):
            next_phase = {
                "intro": "pairing",
                "talk": "confessionals",
                "confessionals": "vote",
                "vote": "elimination",
            }[phase]

            move_to(state, next_phase)

            if next_phase == "vote":
                state["votes"] = {}

                state["events"].append(BALLOT_HEADING)
                state["events"].append(
                    format_pairs(state["pairs"], names)
                )

    elif phase == "pairing":
        if (callable(services.get("partner_wish")) and HUMAN_NAME in state["players"]
                and not state.get("partner_wishes") and "player_partner_wish" not in state):
            if need_input(state, "partner_wish", player_input):
                return state
            if player_input is not None and (
                    not isinstance(player_input, str) or player_input == HUMAN_NAME
                    or player_input not in state["players"]):
                raise ValueError("Choose another active contestant or skip your partner wish.")
            state["player_partner_wish"] = player_input
            state["waiting_for"] = None
        prepare_pairing(state, services)

        public_line(
            state,
            "Caesar",
            state["pairing_announcement"] or services["host_pairs"](state["pairs"][:]),
        )

        state["events"].append(
            format_pairs(state["pairs"], names)
        )

        if len(state["pairs"]) > 2:
            state["round"] = 1
            begin_social_phase(state)
        else:
            move_to(state, "final_pitches")

    elif phase == "round_twist":
        combined = services.get("round_decision")
        if combined is not None:
            view = {key: deepcopy(state[key]) for key in ("players", "pairs", "transcript", "settings", "round")}
            view["caesar_notebook"] = deepcopy(state.get("caesar_notebook") or {})
            for _ in range(2):
                try:
                    with redirect_stdout(io.StringIO()):
                        result = combined(view)
                    if not isinstance(result, dict) or result.get("kind") not in ("none", "immunity"):
                        raise ValueError("Only no twist or immunity is enabled for the demo.")
                    immune = result.get("pair_number") if result["kind"] == "immunity" and state["settings"]["twists"] else None
                    if immune is not None and (type(immune) is not int or immune not in range(len(state["pairs"]))):
                        raise ValueError("Immunity requires a valid pair number.")
                    if result["kind"] == "immunity" and state["settings"]["twists"] and immune is None:
                        raise ValueError("Immunity requires a valid target.")
                    prediction = result.get("prediction")
                    if type(prediction) is not int or prediction not in range(len(state["pairs"])) or prediction == immune:
                        raise ValueError("Prediction must target a non-immune pair.")
                    break
                except ValueError:
                    continue
            else:
                return block(state, "Team host decision remains invalid after one retry.")
            if immune is not None:
                apply_immunity(state, immune)
                announce_immunity(state, names, immune, result.get("announcement"))
            record_host_prediction(state, prediction)
            if result.get("ranking"):  # Caesar's risk ranking, for the reveal's "You vs Caesar" tab
                state.setdefault("caesar_rankings", {})[str(state["round"])] = {
                    "ranking": list(result["ranking"]),   # pair numbers, most at risk first
                    "pairs": deepcopy(state["pairs"]),    # the pairs those numbers meant that round
                }
            state["_round_decision_ready"] = state["round"]
            move_to(state, "prediction")
            return state
        if state["settings"]["twists"]:
            callback = services.get("round_twist")
            decoder = services.get("decode_round_twist")
            if callback is None or decoder is None:
                return block(state, "Waiting for agreed immunity-twist adapters.")
            for _ in range(2):
                raw = callback(state["transcript"][:], state["pairs"][:])
                try:
                    result = decoder(raw)
                    if not isinstance(result, dict) or result.get("kind") not in ("none", "immunity"):
                        raise ValueError("Only no twist or immunity is enabled for the demo.")
                    if result["kind"] == "immunity":
                        number = result.get("pair_number")
                        apply_immunity(state, number)
                        announcement = raw.get("announcement") if isinstance(raw, dict) else None
                        announce_immunity(state, names, number, announcement)
                    break
                except ValueError:
                    continue
            else:
                state["events"].append("No twist applied after one invalid-decision retry.")
        move_to(state, "prediction")

    elif phase == "prediction":
        if state.get("_round_decision_ready") == state["round"]:
            from round_flow import start_social
            start_social(state, services)
            return state
        callback = services.get("host_prediction")
        decoder = services.get("decode_host_prediction")
        if callback is None or decoder is None:
            return block(state, "Waiting for agreed secret host-prediction adapters.")
        for _ in range(2):
            raw = callback(state["transcript"][:], state["pairs"][:])
            try:
                number = decoder(raw)
                record_host_prediction(state, number)
                break
            except ValueError:
                continue
        else:
            return block(state, "Host prediction remains invalid after one retry; review its adapter.")
        from round_flow import start_social
        start_social(state, services)

    elif phase == "island_hour":
        from island_engine import advance
        return advance(state, services, player_input, player_input is not NO_INPUT)

    elif phase == "elimination":
        if set(state["votes"]) != set(state["players"]):
            raise ValueError(
                "Every active contestant must cast one ballot."
            )

        for name, ballot in state["votes"].items():
            validate_ballot(
                ballot,
                eligible_pairs(state, name),
            )

        result = vote_result(
            state["votes"],
            len(state["pairs"]),
        )

        state["events"].append(
            "Vote totals:\n" + totals_text(result["totals"], state["pairs"], names)
        )
        if len(result["tied"]) > 1:
            state["events"].append("The vote is tied. Caesar will decide which tied pair goes home.")

        # Every elimination tie, in every mode, must be decided by Caesar.
        if len(result["tied"]) > 1:
            out = host_tie_break(
                state,
                services,
                result,
                "eliminate",
            )

            if out is None:
                return state

        else:
            out = result["tied"][0]

        before = state["pairs"][:]
        pair = before[out]

        announcement = services["host_elimination"](
            pair,
            state["transcript"][:],
            **caesar_memory_kwargs(services["host_elimination"], state),
        )

        public_line(
            state,
            "Caesar",
            announcement,
        )


        eliminate_pair(state, out)

        official = (
            f"ELIMINATED: "
            f"{show(pair[0], names)} & {show(pair[1], names)}"
        )

        state["transcript"].append(
            f"Game: {official}"
        )
        # everyone heard it announced at the bonfire: it goes in every contestant's memory too, so
        # nobody keeps talking about last round's immunity as if it still held
        for heard in state.get("_heard", {}).values():
            heard.append(f"Game: {official}")
        state["events"].append(official)

        state["round_history"].append({
            "round": state["round"],
            "pairs": before,
            "votes": {
                name: (
                    ballot[:]
                    if isinstance(ballot, list)
                    else ballot
                )
                for name, ballot in state["votes"].items()
            },
            "confessionals": dict(state["confessionals"]),
            "totals": result["totals"],
            "eliminated": pair,
            "immune_pairs": state.get("immune_pairs", [])[:],
        })

        state["immune_pairs"] = []

        move_to(state, "round_end")
        if services.get("write_notes") is not None and state.get("island_mode") is None:
            state["events"].append("Recording private memory notes...")

    elif phase == "round_end":
        callback = services.get("write_notes") if state.get("island_mode") is None else None

        if callback is not None:
            participants = [
                name
                for pair in state["round_history"][-1]["pairs"]
                for name in pair
                if name != HUMAN_NAME
            ]
            index = state["turn_index"]
            if index < len(participants):
                name = participants[index]
                previous = state["notes"].get(name, [])

                notes = callback(
                    name,
                    state["transcript"][:],
                    state["pairs"][:],
                    previous[:],
                )

                if (
                    not isinstance(notes, list)
                    or not 1 <= len(notes) <= 2
                    or any(
                        not isinstance(note, str)
                        or not note.strip()
                        for note in notes
                    )
                ):
                    raise ValueError(
                        "Memory notes must be one or two non-empty strings."
                    )

                state["notes"][name] = previous + notes
                state["turn_index"] += 1
                state["events"].append(
                    f"Private memory notes recorded: {state['turn_index']}/{len(participants)}."
                )
                if state["turn_index"] < len(participants):
                    return state

        if len(state["pairs"]) == 2:
            state["events"].append(
                "FINALISTS:\n"
                + format_pairs(state["pairs"], names)
            )

            move_to(state, "final_pitches")

        else:
            state["round"] += 1
            begin_social_phase(state)

    elif phase == "final_pitches":
        pair_number = state["turn_index"]

        if (
            pair_number == 0
            and services.get("pair_pitch") is None
        ):
            return block(
                state,
                "Waiting for a team-provided finalist-pair pitch adapter.",
            )

        pair = state["pairs"][pair_number]

        if HUMAN_NAME in pair:
            # The AI partner's private suggestion, made once and kept in the state, so reruns and
            # reloads never ask for it again. Only the partner's own memory goes in.
            if "pitch_idea" not in state and services.get("pitch_idea"):
                partner = next(p for p in pair if p != HUMAN_NAME)
                try:
                    idea = services["pitch_idea"](
                        partner,
                        state.get("_heard", {}).get(partner, [])[:],
                        state.get("notes", {}).get(partner, [])[:],
                        state.get("opinions", {}).get(partner, {}),
                        [p for p in state.get("eliminated", []) if p != HUMAN_NAME],
                    )
                except Exception:
                    idea = None
                state["pitch_idea"] = {"partner": partner, "text": idea} if idea else None
            if need_input(state, "pitch", player_input):
                return state

            text = checked_text(player_input)

        else:
            callback = services.get("pair_pitch")

            if callback is None:
                return block(
                    state,
                    "Waiting for a team-provided finalist-pair pitch adapter.",
                )

            extra = {}  # the finalists' own memories and the jurors, for pitchers that take them
            if "heard" in inspect.signature(callback).parameters:
                both = [f"{names.get(row['speaker'], row['speaker'])}: {row['text']}"  # in order, one copy of anything both heard
                        for row in state.get("dialogue_log", [])
                        if pair[0] in (row.get("listeners") or []) or pair[1] in (row.get("listeners") or [])]
                extra = {"heard": both,
                         "jurors": [p for p in state.get("eliminated", []) if p in state["cast"]]}
            text = checked_text(
                callback(
                    pair,
                    state["transcript"][:],
                    **extra,
                )
            )

        state["final_pitches"][pair_number] = text

        label = (
            f"{show(pair[0], names)} & {show(pair[1], names)}"
        )

        public_line(state, label, text)

        state["waiting_for"] = None
        state["turn_index"] += 1

        if state["turn_index"] == 2:
            if features["deliberation"]:
                from round_flow import start_jury
                start_jury(state)
            else:
                move_to(state, "jury_vote")

    elif phase == "jury_vote":
        if not state["eliminated"]:
            return block(
                state,
                "The jury final needs eliminated contestants.",
            )

        name = state["eliminated"][state["turn_index"]]

        if name == HUMAN_NAME:
            if need_input(state, "jury_vote", player_input):
                return state

            ballot = player_input

        else:
            callback = services.get("jury_vote")

            if callback is None:
                return block(
                    state,
                    "Waiting for a team-provided jury vote-to-win adapter.",
                )

            ballot = call_with_notes(
                callback,
                (
                    name,
                    heard_transcript(state, name),
                    state["pairs"][:],
                    "" if features["detection"] else state["confessionals"].get(name, ""),
                ),
                state,
                name,
            )

        if name != HUMAN_NAME:
            output_check(state, "jury_vote", type(ballot) is int and ballot in (0, 1))
        if type(ballot) is not int or ballot not in (0, 1):
            raise ValueError(
                "A jury vote must select finalist pair 0 or 1 to win."
            )

        state["jury_votes"][name] = ballot
        state["waiting_for"] = None
        state["turn_index"] += 1

        if state["turn_index"] == len(state["eliminated"]):
            move_to(state, "final_result")

    elif phase == "final_result":
        jury = state["eliminated"]
        if not jury or len(jury) != len(set(jury)):
            raise ValueError("The jury must contain unique eliminated contestants.")
        if len(state["pairs"]) != 2:
            raise ValueError("The final requires exactly two finalist pairs.")
        if set(state["jury_votes"]) != set(jury):
            raise ValueError("Every eliminated contestant must cast exactly one jury vote.")
        if any(type(vote) is not int or vote not in (0, 1) for vote in state["jury_votes"].values()):
            raise ValueError("Jury votes must select finalist pair 0 or 1 to win.")
        totals = {
            number: list(
                state["jury_votes"].values()
            ).count(number)
            for number in (0, 1)
        }

        highest = max(totals.values())

        tied = [
            number
            for number, count in totals.items()
            if count == highest
        ]

        if len(tied) > 1:
            winner = host_tie_break(
                state,
                services,
                {"tied": tied},
                "win",
            )

            if winner is None:
                return state

        else:
            winner = tied[0]

        state["winner"] = state["pairs"][winner]
        pair = state["winner"]

        # Every vote in the game sends a pair home, the jury's too. A juror's ballot names the
        # pair they want to stay; with two finalist pairs, that's a vote to send the other home.
        send_home = {i: totals.get(1 - i, 0) for i in (0, 1)}
        state["events"].append(
            "The jury's vote:\n" + totals_text(send_home, state["pairs"], names, send_home=True)
        )

        public_line(
            state,
            "Game",
            (
                # With the secret win still to settle, the jury's pair isn't the final winner yet
                ("THE JURY'S CHOICE, LAST PAIR STANDING: " if features["detection"] else "WINNERS: ")
                + f"{show(pair[0], names)} & {show(pair[1], names)}"
            ),
        )

        state["jury_winner"] = tuple(state["winner"])
        if features["detection"]:
            move_to(state, "final_guesses")
        else:
            from round_flow import finish
            finish(state, services)

    else:
        raise ValueError("Unknown game phase.")

    return state


def read_player_input(state, services):
    kind = state["waiting_for"]

    if kind == "name":
        return services["human_pick_name"]()
    if kind == "partner_wish":
        candidates = [p for p in state["players"] if p != HUMAN_NAME]
        for number, person in enumerate(candidates, 1):
            print(f"{number}: {services['names'].get(person, person)}")
        while True:
            answer = services["human_speak"]("Your private partner wish (number, or skip): ").strip()
            if answer.lower() == "skip":
                return None
            if answer.isdigit() and 1 <= int(answer) <= len(candidates):
                return candidates[int(answer) - 1]
            print("Choose a listed number, or type skip.")
    if kind == "jury_watch":
        return True
    if kind == "jury_listen":
        return None  # the terminal juror doesn't listen in
    if kind == "notebook":
        return None  # Optional notebook: the terminal skips; the web form collects it.
    if kind == "vote_huddle":
        while True:
            choice = services["human_speak"]("Talk privately with your partner before voting? [yes/skip]: ").strip().lower()
            if choice in ("yes", "skip"):
                return choice == "yes"
    if kind == "vote_huddle_line":
        return services["human_speak"]("Your private pre-vote line (or /skip to stop): ")
    if kind in ("partner_line", "jury_line"):
        return services["human_speak"]("Your line to your partner or fellow jurors: ")

    if kind == "island_action":
        callback = services.get("human_island_action")
        if callback is None:
            from island import MissingAgreement
            raise MissingAgreement("Waiting for the team's Island Hour human-input adapter.")
        from island import agent_view
        return callback(agent_view(state, HUMAN_NAME))

    if kind == "island_answer":
        for _ in range(3):  # three unclear answers count as no, so a script can never loop forever
            choice = services["human_speak"]("Someone invited you to a private chat. Go? [yes/no]: ").strip().lower()
            if choice in ("yes", "y", "no", "n"):
                return choice.startswith("y")
        return False
    if kind == "island_line":
        text = services["human_speak"]("Your message (or PASS to stay quiet, END to leave a private chat): ")
        return text.strip().upper() if text.strip().upper() in ("PASS", "END") else text

    if kind == "jury_vote":
        print(
            "Jury vote: send one more pair home. The pair left standing wins."
        )

        print(
            format_pairs(
                state["pairs"],
                services["names"],
            )
        )

        while True:
            choice = services["human_speak"](
                "Send which pair home? [1, 2]: "
            ).strip()

            if choice in ("1", "2"):
                return jury_ballot_for(int(choice) - 1)

            print("Please enter 1 or 2.")

    if kind == "vote":
        own_pair = find_my_pair(
            HUMAN_NAME,
            state["pairs"],
        )

        return services["human_vote"](
            eligible_pairs(state, HUMAN_NAME),
            own_pair,
            pairs=state["pairs"][:],
        )

    prompts = {
        "intro": "Your answer to Caesar: " if state.get("interview_questions") else "Introduce yourself: ",
        "speak": "Your turn to talk: ",
        "confess": "Your private confessional: ",
        "pitch": "Make your finalist pair's pitch: ",
    }

    return services["human_speak"](
        prompts[kind]
    )


def save_progress(state, services):
    """Save each game in its own folder."""
    callback = services.get("save_game")

    if callback is None:
        return

    game_id = state.setdefault(
        "game_id",
        uuid.uuid4().hex,
    )
    folder = str(Path("games") / game_id)

    try:
        snapshot = deepcopy(state)
        for convo in snapshot.get("convos", []):
            convo.pop("_pending_lines", None)
        state["save_path"] = callback(
            snapshot,
            folder=folder,
        )

    except Exception as error:
        state["save_error"] = type(error).__name__

        print(
            f"WARNING: Game could not be saved "
            f"({type(error).__name__})."
        )


def run_game(services=None, players=None, *, island_mode=None,
             private_visibility=None, quota_policy=None, pick_name=False):
    services = (
        load_services()
        if services is None
        else services
    )

    state = new_game(players, island_mode=island_mode, private_visibility=private_visibility,
                     quota_policy=quota_policy, pick_name=pick_name)
    previous_phase = None
    answer = NO_INPUT

    try:
        if island_mode is not None and (private_visibility is None or quota_policy is None):
            from island import MissingAgreement
            raise MissingAgreement("Agree private-room visibility and invitation quotas before enabling Island Hour.")
        if island_mode is not None and services.get("team_private_visibility") is not None and private_visibility not in (None, services["team_private_visibility"]):
            from island import MissingAgreement
            raise MissingAgreement("Team dialogue prompts currently require participants-only privacy; align prompts before room-wide visibility.")
        while state["phase"] != "finished":
            if state["phase"] != previous_phase:
                print(
                    f"\nCurrent phase: {state['phase']} "
                    f"(round {state['round']})"
                )

                previous_phase = state["phase"]

            step(state, services, answer)
            answer = NO_INPUT

            for event in state["events"]:
                print(event)

            if state["blocked_reason"]:
                state["stop_reason"] = "missing_team_interface"

                print(
                    "\nPAUSED:",
                    state["blocked_reason"],
                )
                print(
                    "The engine has not declared a winner."
                )

                return state

            if state["waiting_for"]:
                answer = read_player_input(
                    state,
                    services,
                )

        state["stop_reason"] = "finished"
        return state

    except KeyboardInterrupt:
        state["stop_reason"] = "interrupted"
        raise

    except Exception as error:
        from island import MissingAgreement
        if isinstance(error, MissingAgreement):
            state["stop_reason"] = "missing_team_interface"
            state["blocked_reason"] = str(error)
            print("\nPAUSED:", state["blocked_reason"])
            return state
        state["stop_reason"] = "error"
        state["error_type"] = type(error).__name__
        raise

    finally:
        save_progress(state, services)


def startup_config(mode="quick", *, private_visibility=DEFAULT_PRIVATE_VISIBILITY,
                   quota_policy=DEFAULT_QUOTA_POLICY):
    """Shared terminal/Streamlit setup with the team's confirmed policy defaults.

    Streamlit: options = startup_config(...); state = new_game(**options).
    Terminal: run_game(**startup_config(...)). Both use load_services().
    """
    if mode not in ("quick", "standard", "classic"):
        raise ValueError("Choose Quick, Standard, or Classic mode.")
    players = {"quick": QUICK_PLAYERS, "standard": STANDARD_PLAYERS,
               "classic": DEFAULT_PLAYERS}[mode][:]
    options = {
        "players": players, "island_mode": None if mode == "classic" else mode,
        "private_visibility": private_visibility, "quota_policy": quota_policy,
        "pick_name": True,
    }
    new_game(**options)  # Validate settings without importing any AI modules.
    if mode != "classic":
        from island import MissingAgreement
        if private_visibility is None or quota_policy is None:
            raise MissingAgreement(
                "Island Hour requires visibility and quota settings. "
                "Use startup_config() to load the confirmed participants/starter defaults."
            )
        if private_visibility == "room":
            raise MissingAgreement(
                "Team dialogue prompts currently specify participants-only privacy. "
                "Align those prompts before enabling room-wide listening."
            )
    return options


def main(argv=None):
    """Official Island Hour launcher; Classic is an explicit fallback."""
    import argparse
    parser = argparse.ArgumentParser(description="Play Agent Island. Quick is the default mode.")
    parser.add_argument("--mode", choices=("quick", "standard", "classic"), default="quick")
    parser.add_argument("--private-visibility", choices=("participants", "room"),
                        default=DEFAULT_PRIVATE_VISIBILITY)
    parser.add_argument("--quota-policy", choices=("both", "starter"),
                        default=DEFAULT_QUOTA_POLICY)
    args = parser.parse_args(argv)
    from island import MissingAgreement
    try:
        options = startup_config(args.mode, private_visibility=args.private_visibility,
                                 quota_policy=args.quota_policy)
    except (ValueError, MissingAgreement) as error:
        print("SETUP REQUIRED:", error)
        return 2
    try:
        state = run_game(**options)
        return 0 if state["phase"] == "finished" else 2
    except KeyboardInterrupt:
        print("\nGame stopped by the player.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())