"""app.py - play Agent Island in the browser.

Run it:   streamlit run app.py
Fake AI:  tick "Fake AI" in the sidebar (no tokens), or set FAKE_AI=1 in .env.

The page drives Bella's engine the same way the terminal does: call
game.step() until the engine says what it's waiting for (state["waiting_for"]),
show the matching input, then send the player's answer back into step().

Player view = only what you could hear. Producer view (sidebar) shows the
hidden stuff: where everyone is, every 1-on-1, and the relationship scores.
"""

import traceback

import pandas as pd
import streamlit as st

import adapters
import game
import human
import island
import llm
from game import HUMAN_NAME, NO_INPUT

st.set_page_config(page_title="Agent Island", layout="wide")

MAX_STEPS_PER_CLICK = 3000  # safety net so a bug can't spin forever

PHASE_TITLES = {
    "opening": "Opening",
    "intro": "Introductions",
    "pairing": "Pairs",
    "island_hour": "Island Hour",
    "talk": "Group talk",
    "confessionals": "Confessionals",
    "vote": "Vote",
    "elimination": "Elimination",
    "final_pitches": "Final pitches",
    "jury_vote": "Jury vote",
    "final_result": "Final result",
}

PLAYERS = {
    "quick": None,  # the engine's default 6
    "standard": [HUMAN_NAME, "Charmer", "Villain", "Loyalist", "Observer",
                 "Chaos Agent", "Paranoid", "Strategist"],
}


# ---------- game setup + engine loop ----------

def start_game(mode, visibility, fake):
    """One official setup: the same services and settings as play_island.py."""
    llm.FAKE_AI = fake
    services = game.load_services()
    services.update(adapters.island_hooks())
    policies = dict(adapters.SUGGESTED_POLICIES, private_visibility=visibility)
    state = game.new_game(PLAYERS[mode], island_mode=mode, pick_name=True, **policies)
    st.session_state.update(
        state=state, services=services, feed=[], last_phase=None,
        error=None, saved=False, mode=mode, moves=[],
    )
    run_until_input(NO_INPUT)


# ---------- island map: who's where, who moved ----------

ROOM_ICONS = {"Fire Pit": "🔥", "Beach": "🏖️", "Kitchen": "🍳", "Hammocks": "🌴"}
PAIR_COLORS = ["#e4572e", "#17bebb", "#e0a800", "#76b041", "#7d5ba6", "#2e86ab"]


def snapshot(state):
    """Where everyone is right now (only during Island Hour)."""
    if state.get("phase") != "island_hour" or not state.get("rooms"):
        return None
    return {
        "round": state["round"],
        "clock": state["clock"],
        "where": {person: room for room, people in state["rooms"].items() for person in people},
        "convos": {c["id"]: (c["room"], tuple(c["people"]), c["lines_left"]) for c in state["convos"]},
        "nudges": len(state.get("_island", {}).get("opinion_events", [])),
    }


def name_of(person):
    return game.show(person, st.session_state.services["names"])


def record_moves(before, state):
    """Compare before/after one engine step and log what people did."""
    after = snapshot(state)
    if not before or not after or before["round"] != after["round"]:
        return
    time = human.island_clock({"clock": before["clock"], "settings": state["settings"]})
    my_room = after["where"].get(HUMAN_NAME)
    moves = st.session_state.moves

    def log(text, rooms, people):
        # visible = it involves you, or happened in the room you're standing in
        seen = HUMAN_NAME in people or my_room in rooms
        moves.append({"time": time, "text": text, "visible": seen, "round": state["round"]})

    moved = set()
    for person, room in after["where"].items():
        old = before["where"].get(person)
        if old and old != room:
            moved.add(person)
            log(f"{name_of(person)} walked from the {old} to the {room}", (old, room), (person,))

    for convo_id, (room, people, _) in after["convos"].items():
        if convo_id not in before["convos"]:
            a, b = people
            log(f"{name_of(a)} pulled {name_of(b)} aside at the {room}", (room,), people)

    new_nudges = state.get("_island", {}).get("opinion_events", [])[before["nudges"]:]
    leavers = {n["target"] for n in new_nudges if n["reason"] == "left_conversation"} | moved
    for convo_id, (room, people, lines_left) in before["convos"].items():
        if convo_id not in after["convos"]:
            a, b = people
            leaver = next((p for p in people if p in leavers), None)
            if leaver is None and HUMAN_NAME in people and lines_left > 1:
                leaver = b if a == HUMAN_NAME else a  # the engine doesn't record an AI leaving you
            if leaver:
                other = b if leaver == a else a
                log(f"{name_of(leaver)} walked out on {name_of(other)}", (room,), people)
            elif after["clock"] < state["settings"]["beats"]:
                log(f"{name_of(a)} and {name_of(b)} finished their 1-on-1", (room,), people)


def chip(person, pair_of):
    color = PAIR_COLORS[pair_of.get(person, 0) % len(PAIR_COLORS)]
    me = person == HUMAN_NAME
    weight = "700" if me else "500"
    ring = f"box-shadow:0 0 0 2px {color};" if me else ""
    return (f"<span style='display:inline-block;margin:3px 4px 3px 0;padding:3px 10px;"
            f"border-radius:999px;border:1.5px solid {color};background:{color}22;"
            f"font-weight:{weight};font-size:0.9rem;{ring}'>{name_of(person)}</span>")


def show_island_map(state, producer):
    my_room = next((r for r, people in state["rooms"].items() if HUMAN_NAME in people), None)
    pair_of = {person: i for i, pair in enumerate(state["pairs"]) for person in pair}
    in_convo = {person: c for c in state["convos"] for person in c["people"]}

    cards = []
    for room in island.ROOMS:
        people = state["rooms"].get(room, [])
        mine = room == my_room
        can_see = producer or mine
        border = "2.5px solid #17bebb" if mine else "1px solid rgba(128,128,128,0.35)"
        if not can_see:
            body = "<div style='opacity:0.55;font-size:0.85rem'>Can't see from here</div>"
        else:
            standing = [chip(p, pair_of) for p in people if p not in in_convo]
            talks = []
            for convo in state["convos"]:
                if convo["room"] == room:
                    a, b = convo["people"]
                    left = convo.get("lines_left", 0)
                    talks.append(
                        "<div style='margin:6px 0;padding:4px 8px;border-radius:10px;"
                        "border:1px dashed rgba(128,128,128,0.6);font-size:0.85rem'>"
                        f"1-on-1 &nbsp;{chip(a, pair_of)}⇄ {chip(b, pair_of)}"
                        f"<span style='opacity:0.6'>{left} lines left</span></div>")
            body = "".join(talks) + ("".join(standing) or
                                     ("" if talks else "<span style='opacity:0.55'>empty</span>"))
        you = " &nbsp;<span style='font-size:0.75rem;opacity:0.7'>(you're here)</span>" if mine else ""
        cards.append(
            f"<div style='border:{border};border-radius:14px;padding:10px 12px;min-height:96px'>"
            f"<div style='font-weight:700;margin-bottom:6px'>{ROOM_ICONS[room]} {room}{you}</div>"
            f"{body}</div>")

    st.markdown(
        f"**Island Hour, {island.clock_text(state)}** "
        "<span style='opacity:0.6;font-size:0.85rem'>· same color = partners</span>",
        unsafe_allow_html=True)
    st.markdown(
        "<div style='display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:8px'>"
        + "".join(cards) + "</div>", unsafe_allow_html=True)

    shown = [m for m in st.session_state.moves
             if m["round"] == state["round"] and (producer or m["visible"])]
    with st.expander(f"What people did ({len(shown)})", expanded=bool(shown)):
        if not shown:
            st.caption("Nobody has moved yet." if producer else "Nothing you could see yet.")
        for move in reversed(shown[-15:]):
            st.markdown(f"`{move['time']}` {move['text']}")


def add_to_feed(kind, text):
    st.session_state.feed.append((kind, text))


def run_until_input(answer):
    """Step the engine until it needs the player, finishes, or gets stuck."""
    state = st.session_state.state
    services = st.session_state.services
    try:
        for _ in range(MAX_STEPS_PER_CLICK):
            phase = state["phase"]
            if phase != st.session_state.last_phase:
                st.session_state.last_phase = phase
                if phase in PHASE_TITLES:
                    round_text = f" (round {state['round']})" if state.get("round") else ""
                    add_to_feed("phase", PHASE_TITLES[phase] + round_text)

            before = snapshot(state)
            game.step(state, services, answer)
            record_moves(before, state)
            answer = NO_INPUT
            for event in state["events"]:
                add_to_feed("line", event)

            if state["phase"] == "finished" or state["blocked_reason"] or state["waiting_for"]:
                break
        else:
            st.session_state.error = "The engine ran too many steps without needing you. Probably a loop bug."
    except island.MissingAgreement as error:
        state["blocked_reason"] = str(error)
    except Exception:
        st.session_state.error = traceback.format_exc()

    if state["phase"] == "finished" and not st.session_state.saved:
        game.save_progress(state, services)
        st.session_state.saved = True


def submit(answer):
    with st.spinner("The island is talking..."):
        run_until_input(answer)
    st.rerun()


# ---------- feed ----------

def show_feed():
    box = st.container(height=520)
    for kind, text in st.session_state.feed:
        if kind == "phase":
            box.markdown(f"#### {text}")
            continue
        for line in str(text).split("\n"):
            speaker, sep, words = line.partition(": ")
            if sep and len(speaker) <= 24 and "Pair" not in speaker:
                box.markdown(f"**{speaker}:** {words}")
            else:
                box.markdown(line)


# ---------- inputs, one per thing the engine can wait for ----------

def text_turn(key, prompt, button):
    with st.form(key, clear_on_submit=True):
        text = st.text_area(prompt, height=80)
        if st.form_submit_button(button, type="primary"):
            if human.is_valid_speech(text):
                submit(text.strip())
            st.warning("Say something! You can't skip your turn.")


def name_turn():
    with st.form("name"):
        name = st.text_input("What's your name on the show?", max_chars=human.MAX_NAME_LENGTH)
        if st.form_submit_button("Join the island", type="primary"):
            if human.is_valid_player_name(name):
                human.set_player_name(name)
                submit(name.strip())
            st.warning("Pick a different name: letters only, up to 15 characters, "
                       "and not another contestant's name.")


def island_turn():
    view = island.agent_view(st.session_state.state, HUMAN_NAME)
    for line in human.island_situation(view):
        st.markdown(line.strip("- "))

    menu = human.island_menu(view)
    speak = [action for _, action in menu if action["kind"] == "speak"]
    others = [(label, action) for label, action in menu if action["kind"] != "speak"]

    if speak:
        with st.form("fire_pit", clear_on_submit=True):
            text = st.text_input("Say something to everyone at the Fire Pit")
            if st.form_submit_button("Say it out loud"):
                if human.is_valid_speech(text):
                    submit({"kind": "speak", "text": text.strip()})
                st.warning("Type what you want to say first.")

    columns = st.columns(2)
    for number, (label, action) in enumerate(others):
        if columns[number % 2].button(label, key=f"act{number}", width="stretch"):
            submit(action)


def vote_turn():
    state = st.session_state.state
    options = game.eligible_pairs(state, HUMAN_NAME)  # skips your pair and immune pairs
    labels = {p: f"Pair {p}: {human.format_pair(state['pairs'][p])}" for p in options}
    choice = st.radio("Who should go home?", options, format_func=labels.get)
    if st.button("Cast my vote", type="primary"):
        submit([choice] if human.RANKED_VOTES else choice)


def jury_turn():
    state = st.session_state.state
    labels = {p: f"Pair {p}: {human.format_pair(state['pairs'][p])}" for p in (0, 1)}
    choice = st.radio("Which pair should WIN?", (0, 1), format_func=labels.get)
    if st.button("Cast my jury vote", type="primary"):
        submit(choice)


TEXT_TURNS = {
    "intro": ("Introduce yourself to the island", "Introduce myself"),
    "speak": ("Your turn to talk", "Say it"),
    "confess": ("Your private confessional (only the camera hears this)", "Confess"),
    "pitch": ("Your finalist pair's pitch to the jury", "Make my pitch"),
    "island_line": ("Your line in this 1-on-1", "Say it"),
}


def show_turn():
    state = st.session_state.state
    if st.session_state.error:
        st.error("Something crashed. Copy this for the group chat:")
        st.code(st.session_state.error)
        return
    if state["blocked_reason"]:
        st.warning(f"Paused: {state['blocked_reason']}")
        return
    if state["phase"] == "finished":
        st.success("Game over! Open the producer view to see who everyone really was.")
        return

    kind = state["waiting_for"]
    st.subheader("Your turn")
    if kind == "name":
        name_turn()
    elif kind == "island_action":
        island_turn()
    elif kind == "vote":
        vote_turn()
    elif kind == "jury_vote":
        jury_turn()
    elif kind in TEXT_TURNS:
        prompt, button = TEXT_TURNS[kind]
        text_turn(kind, prompt, button)
    else:
        st.info(f"The engine is waiting for '{kind}', which this page can't answer yet.")


# ---------- producer view (hidden info, for testing) ----------

def label(role):
    """Show name plus the hidden role, e.g. 'Selena (Villain)'."""
    names = st.session_state.services["names"]
    shown = game.show(role, names)
    return shown if role == HUMAN_NAME else f"{shown} ({role})"


def show_producer_view():
    state = st.session_state.state
    st.subheader("Producer view")
    st.caption("Hidden from the player. For testing only.")

    if state.get("rooms"):
        st.markdown(f"**Rooms** ({island.clock_text(state)})")
        for room in island.ROOMS:
            people = state["rooms"].get(room, [])
            st.markdown(f"- {room}: " + (", ".join(label(p) for p in people) or "empty"))

    if state.get("convos"):
        st.markdown("**1-on-1s happening now**")
        for convo in state["convos"]:
            with st.expander(f"{convo['room']}: " + " & ".join(label(p) for p in convo["people"])):
                for line in convo["lines"] or ["(no lines yet)"]:
                    st.markdown(line)

    if state.get("opinions"):
        st.markdown("**Relationship scores** (row = how they feel about each column, -5 to +5)")
        table = pd.DataFrame({
            label(observer): {label(target): score for target, score in row.items()}
            for observer, row in state["opinions"].items()
        }).T
        st.dataframe(table, width="stretch")

        history = state.get("opinion_history", [])
        if history and history[-1].get("changes"):
            with st.expander(f"Score changes in round {history[-1]['round']}"):
                for change in history[-1]["changes"]:
                    st.markdown(
                        f"{label(change['observer'])} -> {label(change['target'])}: "
                        f"{change['before']:+d} to {change['after']:+d} ({change['reason'].replace('_', ' ')})"
                    )

    if state.get("pairs"):
        st.markdown("**Pairs**")
        for number, (a, b) in enumerate(state["pairs"]):
            st.markdown(f"- Pair {number}: {label(a)} & {label(b)}")

    total = llm.token_totals()["TOTAL"]
    estimate = " (estimated)" if llm.FAKE_AI else ""
    st.markdown(f"**Tokens so far{estimate}:** {total['total']:,} in {total['calls']} calls")


# ---------- page ----------

with st.sidebar:
    st.title("Agent Island")
    mode = st.selectbox("Mode", ["quick", "standard"], format_func=str.title)
    visibility = st.selectbox(
        "Who hears private 1-on-1s?", ["participants", "room"],
        format_func={"participants": "Only the two people talking",
                     "room": "Everyone in the same room (eavesdropping)"}.get,
    )
    fake = st.checkbox("Fake AI (no tokens)", value=llm.FAKE_AI)
    if st.button("New game", type="primary", width="stretch"):
        start_game(mode, visibility, fake)
        st.rerun()
    producer = st.toggle("Producer view", value=False)
    show_map = st.toggle("Island map", value=True)

if "state" not in st.session_state:
    st.title("Agent Island")
    st.write("Pick a mode in the sidebar and press **New game**.")
    st.stop()

if producer:
    feed_column, turn_column, producer_column = st.columns([5, 4, 4])
else:
    feed_column, turn_column = st.columns([3, 2])

with feed_column:
    state_now = st.session_state.state
    if show_map and state_now.get("phase") == "island_hour" and state_now.get("rooms"):
        show_island_map(state_now, producer)
    st.subheader("What you hear")
    show_feed()
with turn_column:
    show_turn()
if producer:
    with producer_column:
        show_producer_view()