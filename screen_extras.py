"""screen_extras.py - the rest of Turanya's screen queue, ready to plug into app.py.

Kept out of app.py so it could be built while app.py was being edited. Each feature
has a plain function that builds the words (tested in test_screen_extras.py) and a
small render_* function that puts it on screen. Words come from Julia's show_words.py.

Wiring (all in app.py, one call each):
  turn notices      record_moves(): text = screen_extras.notice_line(notice, names)
                    show_island_side(): screen_extras.render_last_call(state)
  your-turn banner  show_island_side(), top: screen_extras.render_turn_banner(state)
  waiting quips     feed_body(), while lines are pending: screen_extras.render_waiting_quip(...)
  relationship      show_island_side(), under the turn card: screen_extras.render_hints(state, names)
  hints
  collapsible feed  in place of show_feed() during Island Time:
                    screen_extras.render_collapsible_feed(feed_html(260))
  producer view     end of show_producer_view(): screen_extras.render_producer_extras(state, label)
  fun fact          name_turn(), inside the form: fact = screen_extras.fun_fact_input()
                    and after a valid name: screen_extras.save_fun_fact(state, fact)

Nothing here is ever sent to a contestant: it only reads state for the player's screen.
"""

import csv
import html
from pathlib import Path

import show_words

HUMAN = "You"

# Inline styles (so app.py's CSS doesn't need to change); colors match the pixel theme.
INK, RUST, GOLD, PAPER, LINE, NOTE = "#392511", "#a5512c", "#f1c26a", "#fbf4e1", "#2a1a0c", "#7d6446"


def _esc(text):
    return html.escape(str(text))


def _name(person, names):
    return "You" if person == HUMAN else names.get(person, person)


# ---------- 1. turn notices in Julia's words ----------

def _pronoun(person, names=None):
    if person == HUMAN:
        return "you"
    try:  # by the name on screen: a name keeps its pronoun whichever personality it was dealt
        from agents import NAME_PRONOUNS
        return NAME_PRONOUNS.get((names or {}).get(person, person), "they")
    except ImportError:
        return "they"


def notice_line(notice, names, human=None):
    """One of Bella's action notices, in Julia's TURN_NOTICES wording:
    move -> "Selena's turn: she walks to the Beach."  (yours: "You walk to the Beach.")
    When the player is the other person: "he pulls you aside", or with human="Julia" (a replay's
    third-person panel) "he pulls Julia aside", never "pulls You aside"."""
    words = show_words.TURN_NOTICES
    kind = notice["kind"]
    people = notice["people"]
    room = notice["room"]
    who = _name(people[0], names)
    other = ""
    if len(people) > 1:
        other = (human or "you") if people[1] == HUMAN else _name(people[1], names)
    mine = people[0] == HUMAN

    if kind == "move":
        return f"You walk to the {room}." if mine else words["their_move"].format(
            who=who, pronoun=_pronoun(people[0], names), room=room)
    if kind == "start":
        return f"You pull {other} aside at the {room}." if mine else words["their_start"].format(
            who=who, pronoun=_pronoun(people[0], names), other=other, room=room)
    if kind == "invite":
        return f"You invite {other} to a private chat at the {room}." if mine else words["their_invite"].format(
            who=who, pronoun=_pronoun(people[0], names), other=other, room=room)
    if kind == "decline":
        return f"You turn down the private chat with {other}." if mine else words["decline"].format(who=who, other=other)
    if kind == "leave":
        return f"You end the chat with {other}." if mine else words["walkout"].format(who=who, other=other)
    if kind == "finished":
        return words["chat_done"].format(who=who, other=other, room=room)
    if kind == "time_up":
        return f"Time's up for {who} and {other} at the {room}."
    return f"{who} at the {room}."


def last_call_now(state):
    """True during the last hour of Island Time (a normal hour, announced as last call)."""
    beats = state.get("settings", {}).get("beats") or 1
    return state.get("phase") == "island_hour" and show_words.is_last_call(min(state.get("clock", 0), beats - 1), beats)


def render_last_call(state):
    import streamlit as st
    if last_call_now(state):  # one compact line above the map, so the map keeps its room
        st.markdown(f"<div style='background:{GOLD};color:{INK};border:3px solid {LINE};box-shadow:3px 3px 0 #142a25;"
                    f"padding:3px 10px;margin:0 0 8px;font-family:\"Pixelify Sans\",sans-serif;font-size:.9rem'>"
                    f"{_esc(show_words.LAST_CALL_BANNER)}</div>", unsafe_allow_html=True)


# ---------- 2. "Your turn!" banner ----------

def turn_banner_text(state):
    """What the banner says right now, or "" when it isn't the player's move."""
    if state.get("waiting_for") != "island_action":
        return ""
    from island import agent_view
    import human
    lines = human.island_situation(agent_view(state, HUMAN))
    return lines[1] if len(lines) > 1 else "Your turn!"


def _banner(text, background, color=INK):
    return (f"<div style='background:{background};color:{color};border:3px solid {LINE};"
            f"box-shadow:4px 4px 0 #142a25;padding:8px 12px;margin:0 0 12px;"
            f"font-family:\"Pixelify Sans\",sans-serif;font-size:1.05rem'>{_esc(text)}</div>")


def render_turn_banner(state):
    import streamlit as st
    text = turn_banner_text(state)
    if text:
        st.markdown(_banner(text, RUST, "#fbf1dc"), unsafe_allow_html=True)


# ---------- 3. Caesar's waiting quips ----------

def waiting_quip(seed):
    """One of Caesar's quips. seed (e.g. the number of feed lines shown) picks it,
    so it stays the same between redraws and changes as the show moves on."""
    quips = show_words.WAITING_QUIPS
    return quips[seed % len(quips)] if quips else ""


def render_waiting_quip(seed):
    import streamlit as st
    quip = waiting_quip(seed // 4)  # a new quip every few lines, not every line
    if quip:
        st.markdown(f"<div style='font-size:.8rem;color:{NOTE};font-style:italic;margin:6px 0 2px'>"
                    f"Caesar: {_esc(quip)}</div>", unsafe_allow_html=True)


# ---------- 4. relationship hints during play ----------

def relationship_hints(state, names, limit=2):
    """Vague hints about how the people near you feel about you (never the number).
    Only for people in your room or your current chat, as Julia's note asks: sparingly."""
    if HUMAN not in state.get("players", []):
        return []
    rooms = state.get("rooms") or {}
    my_room = next((r for r, people in rooms.items() if HUMAN in people), None)
    nearby = [p for p in rooms.get(my_room, []) if p != HUMAN]
    chat = next((c for c in state.get("convos", []) if HUMAN in c.get("people", [])), None)
    # the people you're talking with come first (your private chat's partner, the Fire Pit's
    # speakers), as long as they're still here with you
    talking = [p for p in chat["people"] if p != HUMAN and p in nearby] if chat else []
    # THE ISLAND'S READ: their own line about you, right after your last chat with them this round
    # (most recent first), in place of the general hint
    reads = {}
    for row in state.get("island_reads") or []:
        if row.get("round") == state.get("round"):
            reads[row["observer"]] = row["text"]
    fresh = [row["observer"] for row in reversed(state.get("island_reads") or [])
             if row.get("round") == state.get("round")]
    order = talking + [p for p in dict.fromkeys(fresh) if p in nearby and p not in talking]
    order += [p for p in nearby if p not in order]
    hints = []
    for person in order:
        if person in reads:
            hint = show_words.READ_LINE.format(who=_name(person, names), read=reads[person])
        else:
            score = state.get("opinions", {}).get(person, {}).get(HUMAN)
            hint = show_words.relationship_hint(_name(person, names), score)
        if hint:
            hints.append(hint)
        if len(hints) >= limit:
            break
    return hints


def render_hints(state, names):
    import streamlit as st
    hints = relationship_hints(state, names)
    if hints:
        items = "".join(f"<li style='margin-bottom:4px'>{_esc(h)}</li>" for h in hints)
        st.markdown(f"<div style='background:{PAPER};border:2px solid {LINE};padding:8px 12px;margin-top:10px'>"
                    f"<div style='font-size:.72rem;letter-spacing:1.5px;text-transform:uppercase;color:{NOTE}'>"
                    f"The Island's Read</div><ul style='margin:4px 0 0;padding-left:18px;font-size:.85rem;"
                    f"color:{INK}'>{items}</ul></div>", unsafe_allow_html=True)


# ---------- 5. the full feed, collapsible ----------

def render_collapsible_feed(feed_html, title="Full feed", expanded=False):
    """Wrap app.py's feed_html(...) in a collapsible section, so the current
    conversation can sit front and center during Island Time."""
    import streamlit as st
    with st.container(key="panel_full_feed"):  # cream panel, like the rest of the page
        with st.expander(title, expanded=expanded):
            st.markdown(feed_html, unsafe_allow_html=True)


# ---------- 6. producer view extras ----------

def opinion_words_table(state, label):
    """Everyone about everyone in words ("likes", "neutral"...), "—" for no score.
    label(role) -> the name to show. Returns {row: {column: word}} for a DataFrame."""
    opinions = state.get("opinions", {})
    people = list(opinions)
    targets = people + [HUMAN] if HUMAN not in people else people
    return {label(p): {label(t): ("—" if t == p else show_words.relationship_word(opinions[p].get(t)))
                       for t in targets}
            for p in people}


def cut_off_rows(path=None):
    """Calls that hit the token cap this session or before, from llm.py's token log."""
    if path is None:
        import llm
        path = llm.TOKEN_LOG
    path = Path(path)
    if not path.exists():
        return []
    with open(path, newline="") as file:
        return [{"Time": row["time"], "Call": row["kind"], "Reply tokens": row["completion_tokens"]}
                for row in csv.DictReader(file) if row.get("result") == "cut"]


def render_producer_extras(state, label):
    import pandas as pd
    import streamlit as st
    table = opinion_words_table(state, label)
    if table:
        st.markdown("**Relationships in words** (row = how they feel about each column)")
        st.dataframe(pd.DataFrame(table).T.fillna("—"), width="stretch")
    rows = cut_off_rows()
    st.markdown(f"**Cut-off replies:** {len(rows)}" + ("" if rows else " (none)"))
    if rows:
        st.caption("Replies that hit their length limit. llm.py retried them or kept only whole sentences.")
        st.dataframe(pd.DataFrame(rows[-20:]), hide_index=True, width="stretch")


# ---------- 7. fun fact on the casting card ----------

FUN_FACT_MAX = 120


def clean_fun_fact(text):
    """One short line, or "" (the fun fact is optional)."""
    text = " ".join(str(text or "").split())
    return text[:FUN_FACT_MAX].rstrip()


def save_fun_fact(state, text):
    """Saved for Caesar's interview. agents.interview_bio() doesn't read it yet:
    Julia's P2 item hooks it into the interview question."""
    fact = clean_fun_fact(text)
    if fact:
        state["player_fun_fact"] = fact
    return fact


FUN_FACT_PUBLIC = "This is public: Caesar may read it out in your interview, so everyone will hear it."


def fun_fact_input():
    """Call inside the name form. Returns what was typed."""
    import streamlit as st
    return st.text_input("One fun fact about you", max_chars=FUN_FACT_MAX,
                         placeholder=show_words.INPUT_PLACEHOLDERS.get("fun_fact", ""),
                         help=FUN_FACT_PUBLIC)