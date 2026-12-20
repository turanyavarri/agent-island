"""app.py - play Agent Island in the browser, in a cozy pixel-art style.

Run it:   python -m streamlit run app.py
Fake AI:  tick "Fake AI" in the sidebar (no tokens), or set FAKE_AI=1 in .env.

The page drives Bella's engine the same way the terminal does: call
game.step() until the engine says what it's waiting for (state["waiting_for"]),
show the matching input, then send the player's answer back into step().

Words the player reads (tips, phase lines, How to Play) live in show_words.py.
Base colors live in .streamlit/config.toml; the pixel look is CSS below.
"""

import html
import os
import json
import traceback
import threading
from pathlib import Path

import pandas as pd
import streamlit as st

import agents
import evaluate
import game
import host
import human
import island
import llm
import screen_extras
import casting_board
import scenes
import island_engine
import pixel_avatars
import replay
import show_words
from game import HUMAN_NAME, NO_INPUT


st.set_page_config(page_title="Agent Island", page_icon="🏝️", layout="wide", initial_sidebar_state="collapsed")
st.session_state["_typing_slot"] = None  # made again by this run's screen (typing_slot); never a stale one

MAX_STEPS_PER_CLICK = 3000  # safety net so a bug can't spin forever

FINAL_PHASES = {"final_pitches", "jury_deliberation", "jury_vote", "final_result", "final_guesses", "finished"}

PHASE_TITLES = {
    "partner_chat": "Partner strategy",
    "vote_huddle": "Pre-vote partner check-in",
    "notebook": "Your notebook",
    "jury_deliberation": "Jury deliberation",
    "final_guesses": "Final private guesses",
    "opening": "Opening",
    "intro": "Meet the cast",
    "pairing": "Pairs",
    "island_hour": "Island Time",
    "talk": "Group talk",
    "confessionals": "Confessionals",
    "vote": "Vote",
    "elimination": "Elimination",
    "final_pitches": "Final pitches",
    "jury_vote": "Jury vote",
    "final_result": "Final result",
}

# The progress tabs across the top, and which engine phases light each one up
PHASE_TABS = [
    ("Intros", {"name", "opening", "intro"}),
    ("Pairs", {"pairing", "round_twist", "prediction"}),  # Caesar's secret prediction comes with the twist
    ("Partners", {"partner_chat"}),
    ("Island Time", {"island_hour", "talk", "last_call"}),  # last call is the final hour of Island Time
    ("Notebook", {"notebook"}),
    ("Confessional", {"confessionals"}),
    ("Vote", {"vote_huddle", "vote"}),  # the pre-vote check-in is part of the vote
    ("Elimination", {"elimination", "round_end"}),
    ("Final", {"final_pitches", "jury_deliberation", "jury_vote", "final_result", "final_guesses", "finished"}),
]

ROOM_STYLE = {  # room -> (css key, background)
    "Fire Pit": ("firepit", "#f6cfa6"),
    "Beach": ("beach", "#f3e0a8"),
    "Hot Tub": ("hottub", "#d5e6ea"),
    "Kitchen": ("kitchen", "#ead3b4"),  # recordings from before the Hot Tub
    "Hammocks": ("hammocks", "#d8e6c3"),
}
AVATAR_COLORS = ["#8e4686", "#9c4244", "#25825b", "#495e8d", "#af451b", "#756021", "#3d7d7a", "#6b4f9e"]
YOU_COLOR = "#447baa"


# ---------- the pixel look ----------

def inject_css():
    rooms_css = "\n".join(
        f'.st-key-room_{key}, .st-key-room_{key}_mine {{ background: {color}; }}'
        for key, color in ROOM_STYLE.values()
    )
    st.markdown(f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Pixelify+Sans:wght@500;700&family=Silkscreen:wght@400;700&family=Space+Mono:wght@400;700&display=swap');

:root {{
  --teal: #25463f; --teal-deep: #142a25; --cream: #f8ebcb; --paper: #fbf4e1;
  --ink: #392511; --line: #2a1a0c; --rust: #a5512c; --rust-dark: #7e3a1d;
  --gold: #f1c26a; --cocoa: #3b2414;
}}

.stApp {{ background: var(--teal); }}
[data-testid="stHeader"] {{ background: transparent; }}
/* Streamlit's own top bar is see-through and lies over the game's top buttons: let clicks pass
   through it, except on its own menu */
[data-testid="stHeader"], [data-testid="stToolbar"] {{ pointer-events: none; }}
[data-testid="stHeader"] button, [data-testid="stHeader"] a, [data-testid="stToolbar"] button,
[data-testid="stToolbar"] a, [data-testid="stHeader"] [data-testid="stMainMenu"] {{ pointer-events: auto; }}
.block-container {{ padding-top: 1rem; padding-bottom: .5rem; max-width: 1360px; }}

.stApp p, .stApp li, .stApp label, .stApp input, .stApp textarea,
.stApp [data-testid="stMarkdownContainer"] {{ font-family: 'Space Mono', monospace; }}
.stApp h1, .stApp h2, .stApp h3, .stApp h4, .pix {{
  font-family: 'Pixelify Sans', sans-serif !important; color: var(--ink); letter-spacing: .3px;
}}

/* cream panels with a hard pixel shadow */
[class*="st-key-panel"] {{
  background: var(--cream); border: 3px solid var(--line); border-radius: 0;
  box-shadow: 6px 6px 0 var(--teal-deep); padding: 14px 16px 16px;
}}
[class*="st-key-dark"] {{
  background: var(--cocoa); border: 3px solid var(--line); border-radius: 0;
  box-shadow: 6px 6px 0 var(--teal-deep); padding: 14px 16px;
}}
[class*="st-key-dark"] p, [class*="st-key-dark"] li, [class*="st-key-dark"] label {{ color: #f3e3c3; }}
[class*="st-key-dark"] textarea {{ background: #2a170c !important; color: #f3e3c3 !important; border-color: var(--gold) !important; }}

/* rooms */
[class*="st-key-room_"] {{ border: 2px solid var(--line); border-radius: 0; padding: 10px 12px 12px; min-height: 170px; }}
[class*="st-key-room_"][class*="_mine"] {{ border: 3px solid var(--rust); box-shadow: 0 0 0 2px #f1c26a inset; }}
{rooms_css}

/* buttons */
[data-testid="stMain"] button[data-testid^="stBaseButton"], [data-testid="stSidebar"] button[data-testid^="stBaseButton"], [role="dialog"] button[data-testid^="stBaseButton"] {{
  font-family: 'Pixelify Sans', sans-serif; font-size: 1rem; border-radius: 0;
  border: 2.5px solid var(--line); box-shadow: 3px 3px 0 var(--line);
  transition: transform .05s, box-shadow .05s;
}}
[data-testid="stMain"] button[data-testid^="stBaseButton"]:hover, [data-testid="stSidebar"] button[data-testid^="stBaseButton"]:hover, [role="dialog"] button[data-testid^="stBaseButton"]:hover {{ transform: translate(1px, 1px); box-shadow: 2px 2px 0 var(--line); }}
[data-testid="stMain"] button[data-testid^="stBaseButton"]:active, [data-testid="stSidebar"] button[data-testid^="stBaseButton"]:active, [role="dialog"] button[data-testid^="stBaseButton"]:active {{ transform: translate(3px, 3px); box-shadow: none; }}
[data-testid="stMain"] button[data-testid="stBaseButton-primary"], [data-testid="stSidebar"] button[data-testid="stBaseButton-primary"],
[data-testid="stMain"] button[data-testid="stBaseButton-primaryFormSubmit"] {{ background: var(--rust); color: #fbf1dc; }}
[data-testid="stMain"] button[data-testid="stBaseButton-secondary"], [data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"],
[data-testid="stMain"] button[data-testid="stBaseButton-secondaryFormSubmit"], [role="dialog"] button[data-testid="stBaseButton-secondary"] {{ background: var(--paper); color: var(--ink); }}
[class*="st-key-room_"] button[data-testid^="stBaseButton"] {{ font-size: .9rem; min-height: 2.1rem; padding: 2px 10px; }}
[data-testid="stMain"] [class*="st-key-dark"] button[data-testid^="stBaseButton"] {{ background: var(--gold); color: var(--ink); }}
[class*="st-key-dark"] button p {{ color: var(--ink) !important; }}
[class*="st-key-dark"] textarea::placeholder {{ color: #a48a66 !important; opacity: 1; }}
[class*="st-key-room_"] button[data-testid^="stBaseButton"] p {{ white-space: normal; overflow: visible; text-overflow: clip;
  font-size: .82rem; line-height: 1.15; }}

/* text boxes */
.stApp textarea, .stApp input {{ border-radius: 0 !important; }}
.stApp [data-baseweb="textarea"], .stApp [data-baseweb="input"] {{
  border: 2px solid var(--line) !important; border-radius: 0 !important; background: var(--paper);
}}
.stApp [data-testid="stForm"] {{ border: none; padding: 0; }}

/* sidebar */
[data-testid="stSidebar"] {{ background: var(--cream); border-right: 3px solid var(--line); }}

/* header */
.ai-head {{ display: flex; flex-wrap: wrap; align-items: center; gap: 10px 18px; margin-bottom: 6px; }}
.ai-title {{ font-family: 'Silkscreen', monospace; font-weight: 700; font-size: 1.7rem; color: #f6e8c6; white-space: nowrap;
  text-shadow: 3px 3px 0 var(--teal-deep); line-height: 1; }}
.ai-sub {{ font-family: 'Space Mono', monospace; color: #e8dcbc; font-size: .9rem; }}
.ai-tabs {{ display: flex; flex-wrap: wrap; gap: 6px; margin-left: auto; }}
.ai-strip {{ margin: 0 0 6px; }}
[class*="st-key-panel_mode_"] {{ min-height: 250px; }}
.st-key-change_mode button {{ background: transparent !important; border: none !important; box-shadow: none !important;
  color: #f8ebcb !important; padding: 0 !important; }}
.ai-event-card {{ background: var(--paper); border: 2.5px solid var(--line); box-shadow: 3px 3px 0 var(--line);
  padding: 10px 14px; margin: 6px 0 12px; }}
.ai-event-card.out {{ border-color: #8c2f1f; background: #f7dccf; }}
.ai-event-card.safe {{ background: #dcebd6; }}
.ai-event-card.win {{ background: var(--gold); }}
.ai-tally {{ display: grid; grid-template-columns: minmax(120px, 1.4fr) 2fr auto; gap: 10px; align-items: center;
  font-size: .82rem; margin: 6px 0; }}
.ai-tally-bar {{ height: 12px; border: 2px solid var(--line); background: #fbf4e1; }}
.ai-tally-bar span {{ display: block; height: 100%; background: var(--rust); }}
/* Streamlit's own "Press Enter" sits on top of the text; ours goes under the box (enter_hint) */
[data-testid="InputInstructions"] {{ display: none; }}
.ai-enter-hint {{ font-size: .72rem; opacity: .75; text-align: right; margin: -6px 2px 8px; }}
.ai-htp p {{ margin: 0 0 10px; line-height: 1.5; }}
.ai-htp p:last-child {{ margin-bottom: 0; }}
.ai-htp-head {{ font-family: 'Pixelify Sans', sans-serif; color: var(--rust); font-size: 1.05rem; margin: 14px 0 4px; }}
.ai-htp-steps {{ list-style: none; padding: 0; margin: 6px 0 12px; }}
.ai-htp-steps li {{ display: flex; align-items: baseline; gap: 10px; margin: 0 0 8px; flex-wrap: wrap; }}
.ai-htp-steps li span {{ color: #6b5233; font-size: .85rem; }}
.ai-htp-num {{ display: inline-block; min-width: 24px; text-align: center; background: var(--gold); border: 2px solid var(--line);
  font-family: 'Silkscreen', monospace; font-size: .8rem; padding: 1px 4px; }}
.st-key-panel_welcome {{ padding: 26px 30px !important; }}
.ai-locked {{ display: flex; justify-content: space-between; gap: 12px; padding: 9px 14px; margin: 0 0 8px;
  border: 2px dashed #b9a17a; color: #8a7556; font-family: 'Pixelify Sans', sans-serif; }}
.ai-locked span {{ font-family: 'Space Mono', monospace; font-size: .75rem; }}
.ai-rule {{ font-size: .9rem; line-height: 1.5; margin: 0 0 8px; padding-left: 12px; border-left: 3px solid var(--gold); }}  /* "Press Enter to apply" covered the text */
.ai-cost {{ font-family: 'Space Mono', monospace; font-size: .72rem; color: #6b5233; margin: -4px 0 8px; }}
.ai-cost b {{ background: #f6d9a8; border: 1px solid var(--line); padding: 0 5px; margin-right: 2px; font-weight: 700; }}
.ai-cost.free b {{ background: #dcebd6; }}
[class*="st-key-dark"] .ai-cost {{ color: #e8dcbc; }}
.ai-crown {{ font-size: 2rem; color: var(--gold); line-height: 1; text-shadow: 2px 2px 0 #1b2f2a; }}
.ai-interview {{ padding: 2px 2px 4px; }}
.ai-iv-head {{ display: flex; align-items: center; gap: 12px; margin: 6px 0 10px; }}
.ai-iv-head .ai-nm {{ display: none; }}
.ai-iv-door {{ border-left: 4px solid var(--gold); padding: 2px 10px 2px 14px; transform-origin: left; }}
.ai-iv-door.open {{ animation: ai-door .45s ease-out; }}
@keyframes ai-door {{ from {{ transform: perspective(600px) rotateY(-70deg); opacity: 0; }} to {{ transform: none; opacity: 1; }} }}
.ai-iv-line {{ margin: 0 0 10px; font-size: .9rem; line-height: 1.45; color: var(--ink); }}
.ai-iv-line.new {{ animation: ai-in .35s ease-out; }}
.ai-iv-line b {{ display: block; font-family: 'Pixelify Sans', sans-serif; font-size: .95rem; }}
.ai-iv-line.host b {{ color: var(--rust); }}
.ai-iv-line.host span {{ font-style: italic; }}
@keyframes ai-in {{ from {{ opacity: 0; transform: translateY(6px); }} to {{ opacity: 1; transform: none; }} }}
.ai-saved {{ display: inline-flex; flex-direction: column; background: var(--gold); border: 2px solid var(--line);
  box-shadow: 3px 3px 0 var(--line); padding: 6px 12px; margin: 4px 0 10px; font-family: 'Pixelify Sans', sans-serif;
}}
.ai-saved.new {{ animation: ai-fly 1.6s ease-in-out; }}
.ai-saved span {{ font-family: 'Space Mono', monospace; font-size: .72rem; color: #6b5233; }}
@keyframes ai-fly {{ 0% {{ opacity: 0; transform: translateY(14px) scale(.9); }} 25% {{ opacity: 1; transform: none; }}
  60% {{ transform: translate(10px, -6px) rotate(-2deg); }} 100% {{ transform: none; }} }}
.ai-iv-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(74px, 1fr)); gap: 6px; margin-top: 12px;
  border-top: 2px dashed #cdb68a; padding-top: 10px; }}
.ai-grid-cell {{ display: flex; flex-direction: column; align-items: center; gap: 2px; padding: 4px 2px; border: 2px solid transparent; }}
.ai-grid-cell span {{ font-family: 'Space Mono', monospace; font-size: .64rem; color: #7d6446; }}
.ai-grid-cell.now {{ border-color: var(--rust); background: #fbe6c8; }}
.ai-grid-cell.next .ai-tile {{ filter: grayscale(.7); opacity: .55; }}
.ai-done-row {{ display: flex; align-items: center; flex-wrap: wrap; gap: 6px; margin-top: 10px; border-top: 2px dashed #cdb68a; padding-top: 8px; }}
.ai-done .ai-av {{ transform: scale(.8); opacity: .75; }}
.ai-pairs {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 10px; }}
.ai-pair {{ background: var(--paper); border: 2px solid var(--line); box-shadow: 3px 3px 0 var(--line); padding: 8px 10px; }}
.ai-pair.new {{ animation: ai-in .4s ease-out; }}
.ai-pair.mine {{ border: 3px solid var(--rust); box-shadow: 0 0 0 2px #f1c26a inset, 3px 3px 0 var(--line); }}
.ai-pair-line {{ font-size: .82rem; line-height: 1.4; margin-top: 6px; color: var(--ink); }}
.ai-pair-line b {{ color: var(--rust); font-family: 'Pixelify Sans', sans-serif; }}
.ai-phase {{ font-family: 'Pixelify Sans', sans-serif; color: var(--gold); font-size: 1rem; }}
.st-key-topbar button p {{ font-size: .82rem; }}
/* Button labels: never cut off with "…", and wrap between whole words, never inside a word.
   Streamlit's default is one line with an ellipsis; a narrow column then hid half the label. */
.stApp button[data-testid^="stBaseButton"] {{ height: auto; min-height: 2.4rem; }}
.stApp button[data-testid^="stBaseButton"] div,
.stApp button[data-testid^="stBaseButton"] p {{ white-space: normal !important; overflow: visible !important;
  text-overflow: clip !important; word-break: normal !important; overflow-wrap: normal !important;
  hyphens: none !important; line-height: 1.2; text-align: center; }}
.st-key-topbar button {{ padding: 4px 6px; }}
.st-key-panel_caesar_card {{ margin-top: 18px; }}
.ai-reason {{ background: #fff8e8; border: 2px solid var(--line); padding: 8px 12px; margin: 0 0 10px; }}
.ai-reason-call {{ font-weight: 700; margin: 2px 0 6px; line-height: 1.35; }}
.ai-reason-why {{ line-height: 1.45; }}
.ai-card-speech {{ font-family: 'Pixelify Sans', sans-serif; font-size: 1.25rem; color: var(--ink); margin: 8px 0 12px; line-height: 1.35; }}
.ai-card-job {{ font-family: 'Space Mono', monospace; font-size: .92rem; background: var(--gold); border: 2px solid var(--line);
  padding: 8px 12px; margin-bottom: 12px; }}
.ai-tab {{ font-family: 'Pixelify Sans', sans-serif; font-size: .85rem; padding: 4px 10px; border: 2px solid #f6e8c6; }}
.ai-tab.done {{ background: #f6e8c6; color: var(--ink); }}
.ai-tab.now {{ background: var(--rust); color: #fbf1dc; border-color: var(--line); box-shadow: 2px 2px 0 var(--line); }}
.ai-tab.next {{ color: #cfd9cf; border-style: dashed; border-color: #8fa89c; }}
.ai-now {{ background: var(--gold); color: var(--ink); border: 3px solid var(--line); box-shadow: 4px 4px 0 var(--teal-deep);
  padding: 8px 14px; margin: 10px 0 18px; font-family: 'Space Mono', monospace; font-size: .92rem; }}
.ai-now b {{ font-family: 'Pixelify Sans', sans-serif; font-size: 1rem; margin-right: 6px; }}

/* small bits */
.ai-kicker {{ font-family: 'Pixelify Sans', sans-serif; font-size: .78rem; letter-spacing: 1.5px;
  text-transform: uppercase; color: #8a6a43; margin-bottom: 2px; }}
[class*="st-key-dark"] .ai-kicker {{ color: var(--gold); }}
.ai-h {{ font-family: 'Pixelify Sans', sans-serif; font-weight: 700; font-size: 1.35rem; color: var(--ink); margin: 0 0 6px; }}
[class*="st-key-dark"] .ai-h {{ color: var(--gold); }}
.ai-tip {{ font-size: .82rem; color: #5e4428; margin: 4px 0 6px; }}
[class*="st-key-dark"] .ai-tip {{ color: #d9c39b; }}
.ai-room-head {{ display: flex; align-items: center; justify-content: space-between; gap: 6px 14px; flex-wrap: wrap; margin-bottom: 8px; }}
.ai-room-name {{ font-family: 'Pixelify Sans', sans-serif; font-weight: 700; font-size: 1.1rem; color: var(--ink); }}
.ai-here {{ font-family: 'Pixelify Sans', sans-serif; font-size: .7rem; background: var(--rust); color: #fbf1dc;
  padding: 2px 6px; border: 2px solid var(--line); }}
.ai-people {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 8px; min-height: 52px; }}
.ai-av {{ text-align: center; width: 56px; }}
.ai-tile {{ width: 42px; height: 42px; margin: 0 auto; border: 2px solid var(--line); color: #fbf1dc;
  display: flex; align-items: center; justify-content: center; font-family: 'Pixelify Sans', sans-serif;
  font-size: 1.05rem; box-shadow: 2px 2px 0 rgba(42,26,12,.45); overflow: hidden; }}
.ai-tile .ai-face {{ width: 100%; height: 100%; display: block; image-rendering: pixelated; }}
.ai-look-preview {{ display: flex; flex-direction: column; align-items: center; gap: 6px; }}
.ai-look-preview .ai-tile {{ width: 112px; height: 112px; border-width: 3px; box-shadow: 4px 4px 0 var(--line); }}
.ai-skin-strip {{ display: flex; height: 14px; border: 2px solid var(--line); margin: 2px 0 -4px; }}
.ai-skin-strip span {{ flex: 1; }}
.ai-tile.me {{ outline: 2px solid var(--gold); outline-offset: 1px; }}
/* your partner: a small dark-teal star badge on the corner of the face (yours has the gold box); the name stays centred */
.ai-partner-mark {{ position: relative; width: fit-content; margin: 0 auto; }}
.ai-star {{ position: absolute; top: -6px; right: -6px; width: 13px; height: 13px; z-index: 2; display: flex;
  align-items: center; justify-content: center; background: var(--teal); color: var(--gold); border: 1px solid #fbf1dc;
  box-shadow: 0 0 0 1px var(--line); font: 11px/1 'DejaVu Sans', 'Segoe UI Symbol', sans-serif; pointer-events: none; }}
/* on the map the star sits on the face's corner (in a crowded card, just inside it), clear of names and the room title */
.ai-people .ai-star {{ top: 0; right: -4px; width: 11px; height: 11px; font-size: 10px; }}
.ai-people.crowd .ai-star {{ top: 0; right: 0; width: 10px; height: 10px; font-size: 9px; }}
/* Island Time: the Fire Pit's seats on the map, the Round Rules board, the Your Turn box, the speaking order */
.ai-seats {{ font-family: 'Space Mono', monospace; font-size: .6rem; color: #5a3d1c; background: var(--paper);
  border: 1px solid #c9ad7b; padding: 0 3px; margin: 0 auto 0 4px; white-space: nowrap; }}
.ai-seats.full {{ background: #f3d2c4; border-color: var(--rust); color: var(--rust-dark); font-weight: 700; }}
.ai-room-head .ai-seats + .ai-here {{ margin-left: 0; }}
.ai-rules-title {{ font-family: 'Pixelify Sans', sans-serif; font-size: .9rem; letter-spacing: .08em; text-transform: uppercase;
  color: var(--rust-dark); margin: 0 0 1px; }}
.ai-rules-sub {{ font-size: .62rem; text-transform: uppercase; letter-spacing: .06em; color: #8a6d45; margin: 5px 0 2px; }}
.ai-allowbars {{ display: grid; grid-template-columns: 1fr 1fr; gap: 2px 10px; margin: 2px 0 1px; }}
.ai-allowbar {{ display: flex; align-items: center; gap: 5px; font-size: .72rem; color: var(--ink); white-space: nowrap; }}
.ai-allowbar-label {{ flex: 0 0 auto; }}
.ai-segs {{ display: inline-flex; gap: 3px; flex: 1 1 auto; }}
.ai-seg {{ display: inline-block; flex: 0 0 18px; height: 9px; background: var(--teal); border: 1.5px solid var(--line); }}
.ai-seg.spent {{ background: transparent; border-style: dashed; border-color: #b39a70; }}
.ai-allowbar-count {{ font-family: 'Space Mono', monospace; font-weight: 700; font-size: .7rem; }}
.ai-rules-step {{ font-size: .72rem; color: #5a3d1c; line-height: 1.3; margin-top: 4px; }}
.ai-rules-cols {{ display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 0 14px; margin-top: 4px; }}
.ai-rules-col b {{ display: block; font-family: 'Pixelify Sans', sans-serif; font-size: .88rem; color: var(--ink); }}
.ai-rules-intro {{ font-size: .74rem; color: #5a3d1c; margin: 0 0 2px; }}
.ai-rrow {{ display: flex; justify-content: space-between; gap: 0 3px; font-size: .72rem; color: var(--ink);
  border-top: 1px dotted #c9ad7b; padding: 1px 0; line-height: 1.3; white-space: nowrap; }}
.ai-rrow em {{ font-style: normal; color: #6b4a22; font-size: .68rem; margin-left: auto; }}
.st-key-panel_allowance .ai-rules-foot {{ margin-top: 4px; font-size: .7rem; color: #6b4a22; }}
.ai-rules-head {{ display: flex; align-items: baseline; justify-content: space-between; gap: 8px; flex-wrap: wrap; }}
.ai-rules-head .ai-legend {{ margin: 0; }}
.ai-rules-step b {{ color: var(--ink); font-family: 'Pixelify Sans', sans-serif; font-size: .8rem; margin-right: 3px; }}
.ai-hour-note {{ font-size: .76rem; color: var(--ink); background: #fdf3dc; border: 1.5px dashed #c9ad7b; padding: 4px 8px; margin: 4px 0 2px; }}
.ai-turnbox-title {{ font-family: 'Pixelify Sans', sans-serif; font-size: .95rem; color: var(--rust-dark); margin: 2px 0 4px; }}
.ai-turnbox-head {{ font-size: .72rem; color: #7a5d35; margin: 2px 0 2px; line-height: 1.25; }}
.ai-turnbox-head .ai-group {{ font-family: 'Pixelify Sans', sans-serif; font-size: .82rem; color: var(--ink); letter-spacing: .02em; }}
[data-testid="stMarkdownContainer"]:has(> .ai-turnbox-head), [data-testid="stMarkdownContainer"]:has(> .ai-turnbox-title) {{ margin-bottom: 0 !important; }}
[data-testid="stElementContainer"]:has(.ai-rows3) {{ display: none; }}
/* short laptop screens (768 px and below): the turn box and the whole map stay in view */
@media (max-height: 780px) {{
  .st-key-stage_island .st-key-panel_room:has(.st-key-acts_here) .ai-scene.ai-scene {{ min-height: 76px !important; max-height: 88px !important; }}
  .st-key-stage_island .st-key-panel_room:has(.st-key-acts_here) .ai-scene-person .ai-bub-tile {{ width: 28px !important; height: 28px !important; flex-basis: 28px !important; }}
  .st-key-stage_island .st-key-panel_room:not(:has(.st-key-acts_here)) .ai-scene.ai-scene {{ min-height: 96px !important; max-height: 124px !important; }}
  .st-key-stage_island .st-key-panel_room .ai-scroll {{ max-height: calc((100vh - var(--ai-chrome)) * .17) !important; }}
  .st-key-stage_island .st-key-panel_room:has(.st-key-acts_here) .ai-scroll {{ max-height: calc((100vh - var(--ai-chrome)) * .11) !important; }}
  /* a compact room picture: smaller faces, so the "Your partner" tag above a head stays inside it */
  .st-key-stage_island .st-key-panel_room .ai-scene-person .ai-bub-tile {{ width: 32px !important; height: 32px !important; flex-basis: 32px !important; }}
  .st-key-stage_island .st-key-panel_room .ai-scene-person:has(.ai-partner-mark) .ai-scene-tag {{ bottom: calc(100% + 4px) !important; }}
  /* three rows of choices (invited, in a crowd): the room's picture steps aside; the map shows who's here */
  .st-key-stage_island .st-key-panel_room:has(.ai-rows3) .ai-scene.ai-scene {{ display: none !important; }}
  .st-key-acts_here button p {{ font-size: .88rem !important; }}
  /* a card with a "talking" line: slightly smaller faces so the line fits under them */
  .st-key-stage_island .st-key-panel_island .ai-people:not(.crowd):has(+ .ai-whisper) .ai-tile {{ width: 28px !important; height: 28px !important; }}
  .st-key-stage_island .st-key-panel_island .ai-people.crowd:has(+ .ai-whisper) .ai-tile {{ width: 16px !important; height: 16px !important; }}
  .st-key-stage_island .st-key-panel_island [class*="st-key-room_"][class*="st-key-room_"] {{ min-height: 92px !important; }}
  .st-key-stage_island .st-key-panel_island [data-testid="stElementContainer"]:has(.ai-nav-here) {{ display: none; }}
  .st-key-stage_island .st-key-panel_island .ai-people.crowd .ai-tile {{ width: 19px !important; height: 19px !important; }}
  .st-key-stage_island .st-key-panel_island .ai-people.crowd > div {{ font-size: .54rem !important; line-height: 1 !important; }}
  .st-key-stage_island .st-key-panel_island .ai-people.crowd .ai-nm {{ margin-top: 1px; }}
}}
.st-key-acts_here [data-testid="stColumn"] [data-testid="stVerticalBlock"] {{ gap: .25rem; }}
.st-key-acts_here [data-testid="stColumn"] button {{ min-height: 2rem !important; padding-top: 2px !important; padding-bottom: 2px !important; }}
.st-key-acts_here {{ border-top: 2px solid #d9bf8f; padding-top: 4px; gap: .3rem !important; }}
.st-key-acts_here [data-testid="stHorizontalBlock"] {{ gap: .5rem !important; }}
.ai-order {{ display: flex; flex-wrap: wrap; align-items: center; gap: 4px 6px; margin: 4px 0 2px; }}
.ai-order-label {{ font-family: 'Pixelify Sans', sans-serif; font-size: .72rem; color: var(--rust-dark); margin-right: 2px; }}
.ai-order-chip {{ display: inline-flex; align-items: center; gap: 4px; font-size: .7rem; padding: 1px 6px 1px 2px;
  border: 1.5px solid #d9bf8f; background: var(--paper); }}
.ai-order-chip .ai-tile {{ width: 18px !important; height: 18px !important; box-shadow: none; }}
.ai-order-chip em {{ font-style: normal; font-size: .6rem; color: #8a6d45; }}
.ai-order-chip.speaking {{ border-color: var(--rust); background: #fbe3c8; }}
.ai-order-chip.speaking em {{ color: var(--rust-dark); font-weight: 700; }}
.ai-order-chip.done {{ opacity: .6; }}
/* the phase strip is a progress line, not a row of buttons (nothing there is clickable) */
.ai-tab {{ border: none !important; box-shadow: none !important; background: none !important; padding: 2px 2px !important; }}
.ai-tab + .ai-tab::before {{ content: "›"; margin: 0 6px 0 2px; color: #8fa89c; }}
.ai-tab.done {{ color: #f6e8c6 !important; }}
.ai-tab.now {{ color: var(--gold) !important; text-decoration: underline; text-underline-offset: 3px; }}
.ai-tab.next {{ color: #9db3a7 !important; }}
.ai-scale {{ display: flex; justify-content: space-between; font-size: .64rem; color: #8a6d45; margin: -6px 2px 4px; }}
.ai-key-partner {{ display: inline-flex; align-items: center; justify-content: center; width: 14px; height: 14px;
  background: var(--teal); color: var(--gold); border: 1px solid #fbf1dc; box-shadow: 0 0 0 1px var(--line);
  font: 10px/1 'DejaVu Sans', 'Segoe UI Symbol', sans-serif; vertical-align: -2px; }}
.ai-nm {{ font-size: .7rem; margin-top: 3px; color: var(--ink); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
.ai-empty {{ font-size: .82rem; color: #7d6446; }}
.ai-whisper {{ display: flex; gap: 8px; align-items: center; font-size: .78rem; color: var(--ink); margin: 2px 0 8px; }}
.ai-bubble {{ background: var(--paper); border: 2px solid var(--line); border-radius: 8px; padding: 2px 7px;
  font-family: 'Pixelify Sans', sans-serif; font-size: .8rem; line-height: 1; }}

.ai-typing {{ display: flex; gap: 8px; align-items: center; font-size: .8rem; color: #7d6446; margin: 2px 0 4px; }}

/* evaluation tiles */
.ai-stat {{ background: var(--paper); border: 2px solid var(--line); padding: 10px 12px; margin-bottom: 12px; min-height: 118px; }}
.ai-stat-num {{ font-family: 'Silkscreen', monospace; font-weight: 700; font-size: 1.9rem; color: var(--rust); line-height: 1.1; }}
.ai-stat-label {{ font-family: 'Pixelify Sans', sans-serif; font-weight: 700; color: var(--ink); margin: 2px 0; }}

/* the reveal */
[class*="st-key-box_"] {{ background: var(--paper); border: 2px solid var(--line); padding: 10px 12px 14px;
  height: auto !important; overflow: visible; }}
[class*="st-key-box_"] [data-testid="stMarkdownContainer"] {{ overflow: visible; }}
.ai-reveal-title {{ font-family: 'Silkscreen', monospace; font-weight: 700; font-size: 2.2rem; color: var(--rust); line-height: 1.1; }}
.ai-bar-row {{ display: grid; grid-template-columns: 110px 1fr 150px; gap: 12px; align-items: center; margin: 0 0 10px; }}
.ai-bar-name {{ font-family: 'Pixelify Sans', sans-serif; font-weight: 700; color: var(--ink); }}
.ai-bar {{ position: relative; height: 18px; background: var(--paper); border: 2px solid var(--line); }}
.ai-bar-mid {{ position: absolute; left: 50%; top: -4px; bottom: -4px; width: 2px; background: var(--line); }}
.ai-bar-fill {{ position: absolute; top: 0; bottom: 0; }}
.ai-bar-word {{ font-size: .82rem; color: var(--ink); }}
.stTabs [role="tablist"] {{ background: var(--cream); border: 3px solid var(--line); padding: 4px 10px 0;
  box-shadow: 4px 4px 0 var(--teal-deep); gap: 6px; }}
.stTabs [role="tab"] p {{ font-family: 'Pixelify Sans', sans-serif; font-size: 1rem; color: var(--ink); }}
.stTabs [role="tab"][aria-selected="true"] p {{ color: var(--rust); font-weight: 700; }}

/* Reveal navigation only: make the eight sections look like clickable tabs. */
.st-key-reveal_navigation .ai-reveal-nav {{ background: var(--cream); border: 2px solid var(--line);
  padding: 10px 12px; color: var(--ink); }}
.st-key-reveal_navigation .stTabs [role="tablist"] {{ gap: 6px; padding: 8px; }}
.st-key-reveal_navigation .stTabs [role="tab"] {{ flex-shrink: 0; white-space: nowrap;
  border: 1px solid var(--line); background: var(--paper); padding: 8px 12px; min-height: 42px; }}
.st-key-reveal_navigation .stTabs [role="tab"][aria-selected="true"] {{ background: var(--rust);
  border-color: var(--line); }}
.st-key-reveal_navigation .stTabs [role="tab"][aria-selected="true"] p {{ color: var(--paper); }}
.st-key-reveal_navigation .stTabs [role="tab"]:hover:not([aria-selected="true"]) {{ background: #ead8b3; }}
.st-key-reveal_navigation .stTabs [role="tab"]:focus-visible {{ outline: 2px solid var(--rust); outline-offset: -3px; }}

/* Caesar's How to Play cards */
.ai-caesar {{ display: flex; gap: 14px; align-items: flex-start; }}
.ai-caesar > .ai-tile {{ flex: 0 0 auto; }}
.ai-caesar > div:last-child {{ flex: 1 1 auto; min-width: 0; }}
.ai-caesar-tile {{ width: 64px; height: 64px; flex: 0 0 64px; font-size: 1.6rem; background: var(--rust);
  box-shadow: 3px 3px 0 var(--line); }}
.ai-speech {{ background: var(--paper); border: 2.5px solid var(--line); padding: 12px 14px; font-size: .95rem;
  line-height: 1.55; color: var(--ink); min-height: 96px; box-shadow: 3px 3px 0 rgba(42,26,12,.35); }}

[data-testid="stAppDeployButton"], [data-testid="InputInstructions"] {{ display: none; }}

/* feed + chat (column-reverse keeps the newest line in view) */
.ai-scroll {{ display: flex; flex-direction: column-reverse; overflow-y: auto; }}
/* short conversations start at the top; long ones still open at the newest line (column-reverse) */
.ai-scroll > div {{ margin-bottom: auto; }}
.ai-feed-line {{ font-size: .86rem; margin: 0 0 6px; color: var(--ink); line-height: 1.45; }}
.ai-feed-line b {{ font-family: 'Pixelify Sans', sans-serif; font-size: .95rem; }}
.ai-feed-line.host b {{ color: var(--rust); }}
.ai-feed-phase {{ font-family: 'Pixelify Sans', sans-serif; font-size: .8rem; letter-spacing: 1.5px; text-transform: uppercase;
  color: #fbf1dc; background: var(--teal); display: inline-block; padding: 2px 8px; margin: 8px 0 8px; }}
.ai-chat {{ background: var(--paper); border: 2px solid #d9bf8f; padding: 10px; min-height: 160px; max-height: 300px; }}
.ai-msg {{ max-width: 82%; border: 2px solid var(--line); padding: 6px 9px; margin: 0 0 8px; font-size: .85rem;
  background: #fffaf0; color: var(--ink); }}
.ai-msg.mine {{ margin-left: auto; background: var(--gold); }}
.ai-chat-head {{ display: flex; gap: 10px; align-items: center; margin-bottom: 10px; }}
/* ---------- the game window ----------
   One rectangle: a compact header, the phase tabs, one stage strip, then the stage, whose columns
   scroll on their own so the page itself doesn't have to. On short or narrow screens it falls back
   to a normal scrolling page (stacked), rather than squeezing text. */
:root {{ --ai-chrome: 234px; }}
.st-key-stage_replay {{ --ai-chrome: 270px; }}
.ai-replay-line {{ white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.st-key-panel_replay_head {{ padding: 4px 12px 6px !important; height: 78px; box-sizing: border-box; margin: 4px 0 10px; }}
.st-key-panel_replay_head [data-testid="stVerticalBlock"] {{ gap: .15rem; }}
.st-key-panel_replay_head button {{ min-height: 2.2rem; padding: 2px 8px; }}
.st-key-panel_replay_head button p {{ white-space: nowrap; font-size: .88rem; }}
.st-key-stage_reveal {{ --ai-chrome: 244px; }}
.ai-phase {{ font-size: .84rem; }}
/* where you are sits on its own line under the title, so it's never cut short */
.st-key-topbar .ai-head {{ flex-direction: column; align-items: flex-start; gap: 0; margin-bottom: 0; }}
.st-key-topbar .ai-phase {{ white-space: normal; font-size: .86rem; line-height: 1.25; }}
.ai-sim {{ background: #f6d9a8; color: var(--ink); border: 1.5px solid var(--line); padding: 0 5px; font-size: .72rem; margin-left: 4px; }}
.ai-now {{ display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; padding: 6px 12px; margin: 4px 0 10px;
  font-size: .84rem; }}
.ai-now b {{ font-size: 1rem; margin-right: 2px; }}
.ai-strip-icon {{ font-size: 1.15rem; line-height: 1; }}
.ai-strip-job {{ flex: 1 1 260px; }}
.ai-now .ai-pips {{ margin: 0 0 0 auto; }}
/* your standing on the right of the strip: Hours, Moves left, Invitations left */
.ai-status {{ display: grid; grid-template-columns: auto auto auto; gap: 1px 6px; align-items: center; margin-left: auto;
  flex: 0 0 auto; font-size: .72rem; color: var(--ink); white-space: nowrap; }}
.ai-status-row {{ display: contents; }}
.ai-status-label {{ font-family: 'Pixelify Sans', sans-serif; font-size: .72rem; color: #3d5a32; text-align: right; }}
.ai-status .ai-segs {{ gap: 2px; }}
.ai-status .ai-seg {{ flex: 0 0 14px; width: 14px; height: 8px; border-width: 1.5px; }}
.ai-status .ai-seg.done {{ background: #3d7f78; }}
.ai-status .ai-seg.now {{ background: var(--rust); }}
.ai-status .ai-seg.todo {{ background: var(--paper); }}
.ai-status-count {{ font-family: 'Space Mono', monospace; font-weight: 700; font-size: .72rem; }}
/* Island Time's turn tracker, inside the strip: who acts this hour, in the engine's order */
.ai-now.ai-tracking {{ flex-wrap: nowrap; align-items: center; }}
.ai-now.ai-tracking > b {{ white-space: nowrap; }}
.ai-now .ai-pips, .ai-now .ai-pips em {{ white-space: nowrap; flex-wrap: nowrap; }}
.ai-tracker {{ overflow: hidden; }}
.ai-turn-status {{ white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.ai-tracker {{ display: flex; flex-direction: column; gap: 2px; flex: 1 1 auto; min-width: 0; }}
.ai-turns {{ display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }}
.ai-turn-label {{ font-family: 'Pixelify Sans', sans-serif; font-size: .68rem; letter-spacing: 1px; text-transform: uppercase; color: #3d5a32; }}
.ai-turn {{ display: inline-flex; align-items: center; gap: 4px; padding: 1px 6px 1px 2px; border: 2px solid transparent;
  background: rgba(255,250,240,.55); font-size: .74rem; }}
.ai-turn .ai-bub-tile {{ width: 22px; height: 22px; flex-basis: 22px; border-width: 1.5px; }}
.ai-turn-name {{ font-family: 'Pixelify Sans', sans-serif; color: var(--ink); }}
.ai-turn-state {{ font-size: .66rem; color: #3d5a32; }}
.ai-turn.done {{ opacity: .55; }}
.ai-turn.now {{ background: #ffe9a8; border-color: var(--rust); box-shadow: 0 0 0 2px #f1c26a; }}
.ai-turn.now .ai-turn-state {{ color: var(--rust); font-weight: 700; }}
.ai-turn.me .ai-turn-name {{ text-decoration: underline; text-decoration-thickness: 2px; }}
.ai-turn.me.now {{ background: var(--rust); }}
.ai-turn.me.now .ai-turn-name, .ai-turn.me.now .ai-turn-state {{ color: #fff6e6; }}
.ai-turn-status {{ font-size: .8rem; color: var(--ink); font-weight: 700; }}
.ai-now.ai-stage-hour {{ background: #cfe3c4; }}
.ai-now.ai-stage-last_hour, .ai-now.ai-stage-vote {{ background: #f2b48f; }}
@media (min-width: 920px) and (min-height: 600px) {{
  /* ONE GAME WINDOW. The page is ~95% of the browser wide; the strip under the phase tabs always has the
     same height; and every phase's stage fills exactly what's left of the window. Each column is as
     tall as the stage, and the last panel in a column stretches to its bottom, so the columns end
     together whatever is in them. Content scrolls inside its panel; the page itself doesn't. */
  .block-container {{ max-width: min(95vw, 1820px) !important; padding-left: 2vw !important; padding-right: 2vw !important; }}
  .ai-now {{ height: 78px; box-sizing: border-box; overflow: hidden; }}
  [class*="st-key-stage"] {{ height: calc(100vh - var(--ai-chrome)) !important; flex: 0 0 auto !important; }}
  [class*="st-key-stage"] > [data-testid="stLayoutWrapper"]:has(> [data-testid="stHorizontalBlock"]) {{
    flex: 1 1 0 !important; min-height: 0 !important; height: 100%; }}
  [class*="st-key-stage"] > div > [data-testid="stHorizontalBlock"] {{ height: 100%; min-height: 0; align-items: stretch !important; }}
  [class*="st-key-stage"] > div > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{
    height: 100%; max-height: none; overflow-y: auto; overflow-x: hidden; padding: 0 6px 6px 2px;
    display: flex; flex-direction: column;
    scrollbar-width: thin; scrollbar-color: #c9b083 transparent; }}
  [class*="st-key-stage"] > div > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] > [data-testid="stVerticalBlock"] {{
    flex: 1 0 auto; }}
  [class*="st-key-stage"] > div > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] > [data-testid="stVerticalBlock"]
    > [data-testid="stLayoutWrapper"]:last-child {{ flex: 1 0 auto; display: flex; flex-direction: column; }}
  [class*="st-key-stage"] > div > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] > [data-testid="stVerticalBlock"]
    > [data-testid="stLayoutWrapper"]:last-child > [data-testid="stVerticalBlock"] {{ flex: 1 0 auto; }}
  /* a stage with a single column (the verdict) fills the same rectangle */
  [class*="st-key-stage"] > [data-testid="stLayoutWrapper"]:last-child {{ flex: 1 0 auto; display: flex; flex-direction: column; }}
  [class*="st-key-stage"] > [data-testid="stLayoutWrapper"]:last-child > [data-testid="stVerticalBlock"] {{ flex: 1 0 auto; }}
  .st-key-stage .st-key-panel_feed .ai-scroll {{ max-height: calc(100vh - var(--ai-chrome) - 190px) !important; }}
  .st-key-stage_island .st-key-panel_feed .ai-scroll {{ max-height: calc(100vh - var(--ai-chrome) - 290px) !important;
    min-height: 120px; }}
}}
@media (max-width: 919px) {{
  /* phones: your room (and what you can do there) first, then the map */
  .st-key-panel_allowance .ai-room-head {{ flex-wrap: wrap !important; }}
}}
{scenes.SCENE_CSS}
.st-key-panel_room {{ padding: 10px 14px 12px !important; }}
.st-key-panel_room .ai-scroll {{ max-height: calc(100vh - var(--ai-chrome) - 380px) !important; min-height: 70px; }}
.st-key-panel_allowance {{ padding: 8px 12px 18px !important; }}
.st-key-panel_allowance .ai-legend {{ line-height: 1.3; }}
.st-key-panel_allowance .ai-room-head {{ flex-wrap: wrap; gap: 4px 8px; margin-bottom: 4px; }}
.st-key-panel_allowance .ai-pill {{ font-size: .8rem; white-space: nowrap; }}
.st-key-panel_allowance .ai-allow {{ font-size: .68rem; white-space: nowrap; }}
:is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island [class*="st-key-room_"] {{ height: 132px !important; min-height: 132px !important;
  padding: 5px 8px 6px !important; display: flex; flex-direction: column; justify-content: space-between; }}
:is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island [class*="st-key-room_"] .ai-people {{ flex-wrap: wrap; overflow: visible;
  padding-bottom: 2px; scrollbar-width: thin; align-content: flex-start; }}
:is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island [class*="st-key-room_"] .ai-people {{ gap: 2px !important; }}
:is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island [class*="st-key-room_"] .ai-people > div {{ flex: 0 0 auto; white-space: nowrap; line-height: 1.2;
  font-size: .62rem; min-width: 0; text-align: center; }}
:is(.st-key-stage_island, .st-key-stage_replay) [class*="st-key-room_"] .ai-people:has(.ai-tile) {{ display: grid !important;
  grid-template-columns: repeat(3, minmax(0, 1fr)); justify-items: center; row-gap: 2px; }}
:is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island .ai-whisper ~ .ai-whisper {{ display: none; }}
:is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island .ai-whisper {{ font-size: .66rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
:is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island .ai-room-head {{ margin-bottom: 2px; flex-wrap: nowrap; }}
:is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island .ai-people {{ gap: 4px; margin-bottom: 2px; }}
:is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island .ai-tile {{ width: clamp(22px, 3vh, 36px) !important; height: clamp(22px, 3vh, 36px) !important; }}
:is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island .ai-people > div {{ font-size: .66rem; }}
:is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island button {{ min-height: 1.7rem !important; padding: 0 6px !important; }}
:is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island button p {{ font-size: .8rem !important; }}
:is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island .ai-room-name {{ font-size: .92rem; white-space: nowrap; }}
.st-key-stage_island .st-key-dark_whispers {{ padding: 6px 12px 10px !important; }}
.st-key-stage_island .ai-whispers {{ max-height: 3.2em; }}
@media (min-width: 920px) and (min-height: 600px) {{
  .st-key-stage .st-key-panel_feed:has(.ai-scene) .ai-scroll {{ max-height: calc((100vh - var(--ai-chrome)) * .66 - 200px) !important; min-height: 90px; }}
}}
.ai-host-line {{ font-size: .78rem; font-style: italic; color: var(--rust-dark); margin: -2px 0 6px; }}
.ai-flag {{ display: inline-block; font-family: 'Pixelify Sans', sans-serif; font-size: .74rem; padding: 0 6px;
  border: 1.5px solid var(--line); background: #dcebd6; color: var(--ink); }}
.ai-flag.official {{ background: #f2b48f; }}
/* conversation layout: chat + helping hand, the reply box under both */
[data-testid="stForm"] [data-testid="stLayoutWrapper"]:has(> .st-key-panel_reply), .st-key-panel_reply {{ order: 2; }}
.st-key-panel_coaching::after {{ content: "Scroll for more ↓"; position: sticky; bottom: -16px; margin: 0 -16px -16px;
  padding: 14px 0 4px; text-align: center; font-size: .72rem; color: #5a3d1c; align-self: stretch; display: block;
  background: linear-gradient(rgba(248,235,203,0), var(--cream) 60%); pointer-events: none; }}
.st-key-panel_coaching button {{ min-height: 0 !important; padding: 3px 8px !important; justify-content: flex-start !important; }}
.st-key-panel_coaching button p {{ font-size: .78rem !important; text-align: left !important; }}
@media (min-width: 920px) and (min-height: 600px) {{
  .st-key-convo_stage .st-key-panel_convo, .st-key-convo_stage .st-key-panel_coaching {{
    height: calc(100vh - var(--ai-chrome) - 124px) !important; flex: 0 0 auto !important; overflow-y: auto; scrollbar-width: thin; }}
  .st-key-convo_stage .st-key-panel_convo .ai-convo {{ height: calc(100vh - var(--ai-chrome) - 350px); max-height: none !important; }}
}}
.st-key-panel_reply {{ background: var(--cream); border: 3px solid var(--line); box-shadow: 6px 6px 0 var(--teal-deep);
  padding: 8px 10px !important; margin-top: 4px; }}
.st-key-panel_reply textarea {{ min-height: 52px !important; }}
.st-key-panel_coaching button p {{ white-space: normal !important; text-align: left; font-size: .86rem; }}
/* Island Time: one panel of actions, compact equal rooms, a short activity list */
.ai-allow {{ font-family: 'Space Mono', monospace; font-size: .74rem; color: #5a3d1c; background: var(--paper);
  border: 1.5px solid var(--line); padding: 1px 7px; }}
.ai-why {{ font-size: .7rem; color: #5a3d1c; margin: -4px 0 0; text-align: center; }}
.ai-legend {{ font-size: .72rem; color: #5a3d1c; margin: 2px 0 0; line-height: 1.35; }}
.st-key-panel_actions [data-testid="stHorizontalBlock"] {{ gap: .6rem; }}
.st-key-panel_actions [data-testid="stVerticalBlock"] {{ gap: .5rem; }}
[data-testid="stMain"] [data-testid="stPopover"] > div > button, [data-testid="stMain"] [data-testid="stPopoverButton"] {{
  font-family: 'Pixelify Sans', sans-serif; border-radius: 0; border: 2.5px solid var(--line);
  box-shadow: 3px 3px 0 var(--line); background: #fff8e8; }}
[data-testid="stMain"] button:disabled, [data-testid="stMain"] button[disabled] {{
  border-style: dashed !important; box-shadow: none !important; opacity: .6; background: transparent !important;
  color: var(--ink) !important; }}
[data-testid="stMain"] button:disabled p {{ color: var(--ink) !important; }}
.ai-hand-line {{ font-size: .72rem; color: #6b4a26; margin: 2px 0 6px; border-top: 1.5px dashed #d9bf8f; padding-top: 4px; }}
.ai-feed-sub {{ font-size: .76rem; color: #6b4a26; margin: -4px 0 6px; }}
.st-key-panel_actions .ai-cost {{ margin: 2px 0 4px; font-size: .66rem; }}
.st-key-panel_actions [data-testid="stPopover"] button p, .st-key-panel_actions button p {{ white-space: nowrap; }}
.st-key-panel_island {{ padding: 10px 12px 12px !important; }}
.st-key-panel_island [data-testid="stHorizontalBlock"] {{ gap: .6rem; }}
.st-key-panel_island [data-testid="stColumn"] > div {{ height: 100%; }}
.st-key-panel_island [class*="st-key-room_"] {{ height: 100%; min-height: 94px !important; padding: 6px 10px 8px !important; }}
.st-key-panel_island .ai-room-name {{ font-size: 1rem; }}
.st-key-panel_island .ai-tile {{ width: 30px !important; height: 30px !important; }}
.st-key-panel_island .ai-here {{ font-size: .62rem; padding: 1px 5px; }}
.st-key-panel_actions {{ padding: 10px 14px 18px !important; }}
.st-key-dark_whispers {{ padding: 8px 14px 14px !important; }}
.st-key-dark_whispers [data-testid="stMarkdownContainer"] {{ margin-bottom: 0; }}
.ai-whispers {{ padding-left: 18px; margin: 0; font-size: .78rem; max-height: 4.6em; overflow-y: auto; }}
/* compact rooms on the island map */
[class*="st-key-room_"] {{ min-height: 0 !important; padding: 8px 10px 10px !important; }}
[class*="st-key-room_"] .ai-people {{ min-height: 0; margin-bottom: 4px; gap: 6px; }}
[class*="st-key-room_"] .ai-tile {{ width: 34px; height: 34px; }}
[class*="st-key-room_"] .ai-room-head {{ margin-bottom: 4px; }}

.ai-pill {{ display: inline-block; font-family: 'Pixelify Sans', sans-serif; font-size: .9rem; padding: 2px 10px;
  border: 2px solid var(--line); box-shadow: 2px 2px 0 var(--line); vertical-align: middle; }}
.ai-pill.mine {{ background: var(--rust); color: #fff6e6; animation: ai-pulse 1.6s ease-in-out 2; }}
.ai-pill.others {{ background: #cfe3c4; color: var(--ink); }}
.ai-pill.reply {{ background: #f6e2cf; color: var(--ink); }}
.ai-pill.done {{ background: #efe3c6; color: var(--ink); }}
.ai-chat-head .ai-pill {{ font-size: .78rem; margin-left: 8px; }}
@keyframes ai-pulse {{ 50% {{ transform: scale(1.06); }} }}
@media (prefers-reduced-motion: reduce) {{ .ai-pill.mine {{ animation: none; }} }}
.st-key-stage .st-key-panel_turn [data-testid="stForm"] [data-testid="stElementContainer"]:has([data-testid="stBaseButton-primaryFormSubmit"]),
.st-key-stage .st-key-panel_turn [data-testid="stForm"] [data-testid="stLayoutWrapper"]:has(> [data-testid="stHorizontalBlock"] [data-testid="stBaseButton-primaryFormSubmit"]):last-child {{
  position: sticky; bottom: 0; z-index: 3; background: var(--cream); padding-top: 4px; }}
.st-key-panel_turn [data-testid="stButtonGroup"], .st-key-panel_turn [data-testid="stButtonGroup"] > div {{ flex-wrap: wrap !important; }}
@media (min-width: 920px) and (min-height: 600px) {{
}}
:is(.st-key-stage_island, .st-key-stage_replay) [class*="st-key-room_"] > [data-testid="stElementContainer"]:last-child:not(:first-child) {{ margin-top: auto; }}
.ai-q {{ display: flex; align-items: center; justify-content: center; font-family: 'Silkscreen', monospace; font-size: 1.4rem;
  color: var(--ink); }}
[data-testid="stMarkdownContainer"]:has(> .ai-nav-here) {{ margin-bottom: 0 !important; }}
.ai-nav-here {{ text-align: center; font-family: 'Pixelify Sans', sans-serif; font-size: .8rem; color: #fff6e6;
  background: var(--rust); border: 2px solid var(--line); padding: 2px 0; }}
@media (min-width: 920px) and (min-height: 600px) {{
  /* Island Time: the room (or chat) on the left and map + status on the right end at the same line */
  /* a crowded room scrolls its faces inside the card instead of growing the card */
  :is(.st-key-stage_island, .st-key-stage_replay) [class*="st-key-room_"] {{ overflow: hidden; }}
  .st-key-panel_room .ai-scroll {{ max-height: calc((100vh - var(--ai-chrome)) * .2) !important; }}
  .st-key-panel_room > [data-testid="stLayoutWrapper"]:has(> .st-key-acts_here),
  .st-key-panel_chat > [data-testid="stLayoutWrapper"]:has(> .st-key-chat_bottom) {{ margin-top: auto; }}
  /* live map: who's talking is listed under "Around the island", so cards keep their room for faces */
  .st-key-stage_island [class*="st-key-room_"] .ai-whisper {{ display: none !important; }}
}}
@media (min-width: 920px) and (min-height: 600px) {{
  /* FILL, DON'T PAD: on each screen the main picture (or chat log) takes whatever height its panel has
     left, so the window is full of the scene instead of empty space. Each wrapper between the panel and
     the picture becomes a stretchy column so the extra height can reach it. */
  :is(.st-key-panel_room, .st-key-panel_scene, .st-key-stage .st-key-panel_feed, .st-key-panel_chat, .st-key-panel_convo, .st-key-reveal_head)
    > [data-testid="stElementContainer"]:has(:is(.ai-scene, .ai-chat, .ai-convo, .ai-finale)),
  :is(.st-key-panel_room, .st-key-panel_scene, .st-key-stage .st-key-panel_feed, .st-key-panel_chat, .st-key-panel_convo, .st-key-reveal_head)
    > [data-testid="stElementContainer"]:has(:is(.ai-scene, .ai-chat, .ai-convo, .ai-finale)) :is([data-testid="stMarkdown"], [data-testid="stMarkdown"] > div, [data-testid="stMarkdownContainer"]) {{
    display: flex !important; flex-direction: column; flex: 1 1 auto; min-height: 0; }}
  :is(.st-key-panel_room, .st-key-panel_scene, .st-key-stage .st-key-panel_feed) .ai-scene {{
    flex: 1 1 auto; height: auto !important; min-height: 150px; }}
  :is(.st-key-panel_chat .ai-chat, .st-key-panel_convo .ai-convo) {{ flex: 1 1 auto; height: auto !important; max-height: none !important; min-height: 90px; }}
  .st-key-convo_stage .st-key-panel_convo {{ display: flex; flex-direction: column; }}
  /* the verdict: the stage and its result cards take the window; the buttons sit under them */
  .st-key-stage_verdict [data-testid="stColumn"] > [data-testid="stVerticalBlock"] > [data-testid="stLayoutWrapper"]:has(> .st-key-reveal_head) {{
    flex: 1 1 auto; display: flex; flex-direction: column; }}
  .st-key-stage_verdict .st-key-reveal_head {{ flex: 1 1 auto; }}
  .st-key-stage_verdict [data-testid="stColumn"] > [data-testid="stVerticalBlock"] > [data-testid="stLayoutWrapper"]:last-child {{ flex: 0 0 auto !important; }}
  .st-key-reveal_head .ai-finale {{ flex: 1 1 auto; display: flex; flex-direction: column; justify-content: center; }}
  .st-key-reveal_head .ai-winners .ai-tile {{ width: clamp(42px, 7vh, 72px); height: clamp(42px, 7vh, 72px); }}
  .st-key-reveal_head .ai-host-tile .ai-bub-tile {{ width: clamp(42px, 7vh, 72px); height: clamp(42px, 7vh, 72px); flex-basis: auto; }}
  /* Island Time map: it takes the column's spare height; the status panel under it just fits its text;
     the two rows of rooms share the map equally, so the four cards stay the same size */
  :is(.st-key-stage_island, .st-key-stage_replay) [data-testid="stColumn"] > [data-testid="stVerticalBlock"] > [data-testid="stLayoutWrapper"]:has(> .st-key-panel_island) {{
    flex: 1 1 auto !important; display: flex; flex-direction: column; }}
  :is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island {{ flex: 1 1 auto; }}
  :is(.st-key-stage_island, .st-key-stage_replay) [data-testid="stColumn"]:has(.st-key-panel_island) > [data-testid="stVerticalBlock"] > [data-testid="stLayoutWrapper"]:last-child:not(:has(> .st-key-panel_island)) {{
    flex: 0 0 auto !important; }}
  :is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island > [data-testid="stLayoutWrapper"] {{
    flex: 1 1 0; min-height: 0; display: flex; flex-direction: column; }}
  :is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] {{
    flex: 1 1 auto; align-items: stretch; }}
  :is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island [data-testid="stColumn"] {{ display: flex; flex-direction: column; }}
  :is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island [data-testid="stColumn"] > [data-testid="stVerticalBlock"],
  :is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island [data-testid="stColumn"] > [data-testid="stVerticalBlock"] > [data-testid="stLayoutWrapper"] {{
    flex: 1 1 auto; display: flex; flex-direction: column; min-height: 0; }}
  :is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island [class*="st-key-room_"] {{
    flex: 1 1 auto; height: auto !important; min-height: 130px !important; overflow: hidden; }}
  :is(.st-key-stage_island, .st-key-stage_replay) [class*="st-key-room_"] > [data-testid="stElementContainer"]:first-child {{
    flex: 1 1 auto; min-height: 0; }}
  /* up to 3 people: big faces, three to a row; 4 or more: four to a row and a bit smaller, so even all
     eight contestants in one room show at once, names and all, without scrolling */
  :is(.st-key-stage_island, .st-key-stage_replay) [class*="st-key-room_"] .ai-people.crowd {{
    grid-template-columns: repeat(4, minmax(0, 1fr)) !important; }}
  :is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island .ai-people.crowd .ai-tile {{
    width: clamp(22px, 2.9vh, 36px) !important; height: clamp(22px, 2.9vh, 36px) !important; margin: 0 auto 1px !important; }}
  :is(.st-key-stage_island, .st-key-stage_replay) [class*="st-key-room_"] .ai-people.crowd > div {{ font-size: .62rem !important; line-height: 1.05; }}
  :is(.st-key-stage_island, .st-key-stage_replay) [class*="st-key-room_"] .ai-people.crowd {{ row-gap: 1px !important; margin-bottom: 0 !important; }}
  /* bigger faces on the map, growing with the window */
  :is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island .ai-tile {{ width: clamp(30px, 5vh, 56px) !important; height: clamp(30px, 5vh, 56px) !important; }}
  :is(.st-key-stage_island, .st-key-stage_replay) [class*="st-key-room_"] .ai-people > div {{ font-size: .72rem !important; }}
  /* the reveal's list spreads down its column */
  .st-key-panel_reveal_nav {{ justify-content: space-between; }}
  .st-key-panel_reveal_nav button {{ min-height: 2.3rem !important; }}
}}
@media (min-width: 920px) and (min-height: 600px) {{
  /* the notebook fills its panel: questions spread out, Save and Skip on the bottom line */
  .st-key-panel_turn:has(> [data-testid="stLayoutWrapper"] > .st-key-notebook_box) > [data-testid="stLayoutWrapper"]:has(> .st-key-notebook_box),
  .st-key-notebook_box, .st-key-notebook_box > [data-testid="stLayoutWrapper"]:has([data-testid="stForm"]),
  .st-key-notebook_box [data-testid="stForm"], .st-key-notebook_box [data-testid="stForm"] > [data-testid="stVerticalBlock"] {{
    flex: 1 1 auto; display: flex; flex-direction: column; }}
  .st-key-notebook_box [data-testid="stForm"] > [data-testid="stVerticalBlock"] {{ justify-content: space-between; }}
  /* questions above, Save and Skip below: on a short screen the questions scroll and the buttons sit under them */
  .st-key-panel_turn:has(.st-key-notebook_box), .st-key-notebook_box, .st-key-notebook_box [data-testid="stLayoutWrapper"]:has([data-testid="stForm"]),
  .st-key-notebook_box [data-testid="stForm"], .st-key-notebook_box [data-testid="stForm"] > [data-testid="stVerticalBlock"] {{ min-height: 0; }}
  .st-key-notebook_box [data-testid="stLayoutWrapper"]:has(> .st-key-notebook_questions) {{ flex: 1 1 0; min-height: 0; display: flex; flex-direction: column; }}
  .st-key-notebook_questions {{ flex: 1 1 0; min-height: 0; overflow-y: auto; justify-content: space-between; padding-bottom: 10px; }}
  /* the room's typing spot: a soft box where the "…" bubble appears */
  .st-key-acts_here button {{ min-height: 2.8rem !important; }}
  .st-key-acts_here button p {{ white-space: nowrap !important; overflow: hidden; text-overflow: ellipsis; line-height: 1.15; }}
  .ai-typing-spot {{ height: 40px; border: 2px dashed #d9bf8f; background: rgba(217,191,143,.18); margin: 2px 0 6px;
    display: flex; align-items: center; padding: 0 10px; font-size: .72rem; color: #8a6d45; }}
}}
/* a clear keyboard focus ring everywhere */
[data-testid="stMain"] button:focus-visible, [role="dialog"] button:focus-visible, [data-testid="stMain"] summary:focus-visible {{
  outline: 3px solid var(--gold) !important; outline-offset: 2px; }}
/* scroll areas show a scrollbar, so nothing looks silently cut off */
[class*="st-key-stage"] [data-testid="stColumn"], .st-key-panel_coaching, .st-key-panel_convo, .ai-scroll,
[class*="st-key-panel_tab_"], .st-key-panel_wish_board {{ scrollbar-width: auto !important; scrollbar-color: #b08a55 #efe3c6 !important; }}
/* the ballot: pair cards */
[class*="st-key-ballot_"] {{ background: var(--paper); border: 2px solid #d9bf8f; padding: 10px 10px 16px; color: var(--ink); }}
[class*="st-key-ballot_chosen"] {{ border: 3px solid var(--rust); background: #fbe7d3; box-shadow: 3px 3px 0 var(--line); }}
[class*="st-key-ballot_closed"] {{ border-style: dashed; background: #efe3c6; }}
[class*="st-key-ballot_closed"] .ai-ballot-faces {{ filter: grayscale(.6); opacity: .7; }}
.ai-ballot-head {{ display: flex; justify-content: space-between; align-items: center; }}
.ai-ballot-faces {{ display: flex; gap: 8px; margin: 8px 0 4px; }}
.ai-ballot-faces .ai-bub-tile {{ width: 44px; height: 44px; flex-basis: 44px; }}
.ai-ballot-names {{ font-family: 'Pixelify Sans', sans-serif; font-size: 1.05rem; color: var(--ink); }}
.ai-ballot-note {{ font-size: .74rem; color: #5a3d1c; margin-top: 4px; }}
[class*="st-key-dark"] .ai-ballot-names {{ color: var(--ink); }}
/* partner wish: choose on the casting cards */
[class*="st-key-wish_card_"] {{ background: var(--paper); border: 2px solid #d9bf8f; padding: 10px; margin-bottom: 4px; }}
[class*="st-key-wish_card_"][class*="_chosen"] {{ border: 3px solid var(--rust); background: #fbe7d3; box-shadow: 3px 3px 0 var(--line); }}
.ai-wish-head {{ display: flex; gap: 8px; align-items: center; }}
.ai-wish-head .ai-check {{ margin-left: auto; background: var(--rust); color: #fff; border: 2px solid var(--line);
  width: 24px; height: 24px; display: inline-flex; align-items: center; justify-content: center; font-weight: 700; }}
.ai-wish-pair {{ display: flex; align-items: center; justify-content: center; gap: 10px; margin: 10px 0 6px; }}
.ai-wish-pair .ai-bub-tile {{ width: 52px; height: 52px; flex-basis: 52px; }}
.ai-wish-pair span {{ color: #d0465c; font-size: 1.4rem; }}
.st-key-panel_wish_board [data-testid="stExpander"] summary {{ padding: 4px 10px; }}
.st-key-panel_wish_board [data-testid="stExpander"] {{ margin: 0; }}
.ai-wish-quote {{ font-size: .78rem; line-height: 1.4; margin: 6px 0 4px; color: var(--ink); }}  /* Caesar's whole line, never cut */
/* smaller "View interview" and "Choose", so the whole read fits on each card */
.st-key-panel_wish_board [data-testid="stExpander"] summary {{ padding: 2px 8px !important; min-height: 0 !important; }}
.st-key-panel_wish_board [data-testid="stExpander"] summary p {{ font-size: .78rem !important; }}
[class*="st-key-wish_card_"] button[data-testid^="stBaseButton"] {{ min-height: 1.8rem !important; padding: 1px 8px !important; }}
[class*="st-key-wish_card_"] button[data-testid^="stBaseButton"] p {{ font-size: .85rem !important; }}
[class*="st-key-wish_card_"] [data-testid="stVerticalBlock"] {{ gap: .35rem; }}
.ai-wish-read {{ font-size: .75rem; color: #5a3d1c; margin-bottom: 4px; }}
.ai-met {{ display: flex; gap: 8px; align-items: flex-start; margin: 0 0 8px; font-size: .84rem; }}
.ai-met-list {{ display: flex; flex-direction: column; gap: 4px; }}
.ai-met {{ padding: 6px 8px; border: 2px solid transparent; }}
.ai-met.met {{ background: var(--paper); border-color: #d9bf8f; }}
.ai-met.now {{ background: #fbe7d3; border-color: var(--rust); }}
.ai-met.next {{ opacity: .55; }}
.ai-met.next .ai-bub-tile {{ filter: grayscale(.8); }}
.ai-met .ai-bub-tile {{ width: 40px; height: 40px; flex-basis: 40px; }}
.ai-met-line {{ font-size: .76rem; color: #5a3d1c; line-height: 1.35; }}  /* Caesar's whole first impression, never cut */
/* speech bubbles: faces on the left, yours on the right */
.ai-bub-pro {{ font-weight: 400; opacity: .7; font-size: .9em; }}
.ai-bub-row {{ display: flex; gap: 8px; align-items: flex-end; margin: 0 0 8px; }}
.ai-bub-row.mine, .ai-bub-row.right {{ flex-direction: row-reverse; }}
.ai-bub-row.new, .ai-bub-row.typing {{ animation: ai-in .3s ease-out; }}
.ai-bub-tile {{ width: 30px; height: 30px; flex: 0 0 30px; margin: 0; border-width: 2px; }}
.ai-bub-tile.host {{ background: var(--rust); }}
.ai-bub-tile.blank {{ background: #d9bf8f; }}
.ai-bub {{ position: relative; max-width: 80%; background: #fffaf0; border: 2px solid var(--line); padding: 5px 10px 6px;
  box-shadow: 2px 2px 0 rgba(42,26,12,.25); }}
.ai-bub::before {{ content: ""; position: absolute; left: -7px; bottom: 6px; width: 10px; height: 10px; background: inherit;
  border-left: 2px solid var(--line); border-bottom: 2px solid var(--line); transform: rotate(45deg); }}
.ai-bub-row.mine .ai-bub {{ background: var(--gold); }}
.ai-bub-row.right:not(.mine) .ai-bub {{ background: #eaf3e2; }}
.ai-bub-row.mine .ai-bub::before, .ai-bub-row.right .ai-bub::before {{ left: auto; right: -7px; border-left: none; border-bottom: none;
  border-right: 2px solid var(--line); border-top: 2px solid var(--line); }}
.ai-bub-row.host .ai-bub {{ background: #f6e2cf; border-color: var(--rust); }}
.ai-bub-row.host .ai-bub::before {{ border-color: var(--rust); }}
.ai-bub-name {{ font-family: 'Pixelify Sans', sans-serif; font-size: .78rem; color: #6b4a22; }}
.ai-bub-row.host .ai-bub-name {{ color: var(--rust); }}
.ai-bub-row.mine .ai-bub-name, .ai-bub-row.right .ai-bub-name {{ text-align: right; }}
.ai-bub-text {{ font-size: .86rem; line-height: 1.42; color: var(--ink); }}
.ai-bub-row.host .ai-bub-text {{ font-style: italic; }}
.ai-bub-note {{ font-size: .7rem; opacity: .75; margin-top: 3px; }}
.ai-sys {{ text-align: center; margin: 2px 0 8px; }}
.ai-sys span {{ display: inline-block; font-size: .74rem; color: #6b4a22; background: #efe0bd; padding: 2px 10px;
  border-radius: 10px; }}
.ai-dots {{ display: flex; gap: 4px; padding: 6px 2px; }}
.ai-sys .ai-dots {{ display: inline-flex; padding: 0 0 0 4px; vertical-align: middle; }}
.ai-sys .ai-dots i {{ width: 5px; height: 5px; }}
.ai-dots i {{ width: 7px; height: 7px; background: #6b4a22; border-radius: 50%; animation: ai-dot 1s infinite ease-in-out; }}
.ai-dots i:nth-child(2) {{ animation-delay: .15s; }}
.ai-dots i:nth-child(3) {{ animation-delay: .3s; }}
@keyframes ai-dot {{ 0%, 80%, 100% {{ opacity: .25; transform: translateY(0); }} 40% {{ opacity: 1; transform: translateY(-3px); }} }}
@media (prefers-reduced-motion: reduce) {{ .ai-dots i, .ai-bub-row.new, .ai-bub-row.typing {{ animation: none; }} }}
.ai-whispers li {{ font-size: .82rem; margin-bottom: 6px; }}
.ai-note {{ font-size: .75rem; opacity: .9; }}

.ai-chip {{ display: inline-block; background: var(--gold); border: 2px solid var(--line); padding: 2px 8px; margin: 4px 6px 0 0;
  font-family: 'Pixelify Sans', sans-serif; font-size: .85rem; }}
.ai-castcard {{ display: flex; gap: 18px; align-items: flex-start; flex-wrap: wrap; background: var(--paper);
  border: 2.5px solid var(--line); box-shadow: 3px 3px 0 var(--line); padding: 14px; }}
/* what's happening on this screen */
.ai-stage {{ display: flex; gap: 12px; align-items: center; background: var(--gold); border: 2.5px solid var(--line);
  box-shadow: 3px 3px 0 var(--line); padding: 8px 12px; margin: 2px 0 12px; animation: ai-in .35s ease-out; }}
.ai-stage-icon {{ font-size: 1.6rem; line-height: 1; }}
.ai-stage-title {{ font-family: 'Pixelify Sans', sans-serif; font-weight: 700; font-size: 1.05rem; color: var(--ink); }}
.ai-stage-line {{ font-size: .8rem; color: #4d3518; line-height: 1.35; }}
.ai-stage-vote, .ai-stage-last_hour {{ background: #f2b48f; }}
.ai-stage-verdict, .ai-stage-pitches {{ background: #f7d98c; }}
.ai-stage-hour {{ background: #cfe3c4; }}
.st-key-wrap_card {{ background: #1f4a43; border: 3px solid var(--line); box-shadow: 6px 6px 0 var(--teal-deep);
  padding: 0 0 14px; max-width: 720px; margin: 0 auto; }}
.st-key-wrap_card [data-testid="stHorizontalBlock"] {{ padding: 0 18px; }}
.ai-wrap-text {{ text-align: center; padding: 16px 20px 6px; }}
.ai-wrap-title {{ font-family: 'Silkscreen', monospace; font-weight: 700; font-size: 2.2rem; color: #f7ead2;
  text-shadow: 3px 3px 0 #142a25; margin: 6px 0; }}
.ai-wrap-credit {{ text-align: center; font-size: .75rem; color: #cfd9cf; margin-top: 6px; }}
.st-key-wrap_card button[data-testid="stBaseButton-primary"] {{ background: var(--gold) !important; color: var(--ink) !important; }}
.st-key-wrap_card button[data-testid="stBaseButton-primary"] p {{ color: var(--ink) !important; }}
.ai-pips {{ display: flex; gap: 4px; align-items: center; margin-top: 4px; }}
.ai-pips span {{ width: 14px; height: 8px; border: 2px solid var(--line); background: var(--paper); }}
.ai-pips span.done {{ background: #3d7f78; }}
.ai-pips span.now {{ background: var(--rust); }}
.ai-pips em {{ font-style: normal; font-size: .72rem; margin-left: 6px; color: #4d3518; }}
.ai-guesses {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 10px; margin-top: 10px; }}
.ai-guess {{ border: 2.5px solid var(--line); box-shadow: 3px 3px 0 var(--line); padding: 10px 12px; background: var(--paper); }}
.ai-guess.hit {{ background: #f2c9b3; border-color: #8c2f1f; }}
.ai-guess.miss {{ background: #dcebd6; }}
.ai-guess.void {{ background: #ece3cf; border-style: dashed; }}
.ai-guess-head {{ display: flex; gap: 10px; align-items: center; }}
.ai-guess-head .ai-nm {{ display: none; }}
.ai-guess-verdict {{ font-family: 'Pixelify Sans', sans-serif; font-size: .78rem; letter-spacing: 1px; text-transform: uppercase; }}
.ai-guess-why {{ font-size: .82rem; line-height: 1.4; margin-top: 6px; }}
.ai-secret-intro {{ background: #1f4a43; color: #f7ead2; border: 3px solid var(--line); padding: 14px 16px; margin-bottom: 10px; }}
.ai-secret-intro b {{ font-family: 'Silkscreen', monospace; font-size: 1.3rem; color: var(--gold); display: block; margin-bottom: 4px; }}

/* the reveal's celebration */
.ai-finale {{ position: relative; overflow: hidden; background: #1f4a43; border: 3px solid var(--line);
  box-shadow: 6px 6px 0 var(--teal-deep); padding: 22px 24px 18px; color: #f7ead2; }}
.ai-finale-kicker {{ font-family: 'Pixelify Sans', sans-serif; color: var(--gold); letter-spacing: 2px; font-size: .8rem;
  text-transform: uppercase; }}
.ai-finale-title {{ font-family: 'Silkscreen', monospace; font-weight: 700; font-size: 2.6rem; line-height: 1.05;
  color: #f7ead2; text-shadow: 4px 4px 0 #142a25; margin: 6px 0; animation: ai-pop .6s ease-out; }}
.ai-finale-line {{ font-size: .95rem; color: #e8dcbc; }}
.ai-finale .ai-nm {{ color: #f7ead2; }}
@keyframes ai-pop {{ 0% {{ transform: scale(.6); opacity: 0; }} 70% {{ transform: scale(1.06); opacity: 1; }} 100% {{ transform: none; }} }}
.ai-finale-bg {{ position: absolute; inset: 0; opacity: .38; pointer-events: none; }}
.ai-finale-bg svg {{ position: absolute; inset: 0; width: 100%; height: 100%; }}
.ai-finale-bg::after {{ content: ""; position: absolute; inset: 0; background: linear-gradient(rgba(20,42,37,.55), rgba(20,42,37,.8)); }}
.ai-host-tile .ai-bub-tile {{ width: 42px; height: 42px; flex-basis: 42px; }}
.ai-winners-tag.host {{ background: #f6e2cf; }}
.ai-finale.won {{ border-color: var(--gold); box-shadow: 0 0 0 3px var(--gold), 6px 6px 0 var(--teal-deep); }}
.ai-winners-row {{ display: flex; justify-content: center; gap: 22px; flex-wrap: wrap; margin: 12px 0 2px; }}
.ai-winners {{ display: flex; align-items: center; gap: 10px; text-align: left; }}
.ai-winners .ai-people {{ margin: 0; }}
.ai-winners-names {{ font-family: 'Pixelify Sans', sans-serif; font-size: 1.15rem; color: #f7ead2; }}
.ai-winners-tag {{ display: inline-block; font-family: 'Pixelify Sans', sans-serif; font-size: .72rem; letter-spacing: 1px;
  text-transform: uppercase; background: var(--gold); color: var(--ink); border: 2px solid var(--line); padding: 1px 6px; }}
.ai-finale.compact {{ padding: 10px 16px; margin-bottom: 12px; }}
.ai-finale.compact .ai-finale-row {{ display: flex; align-items: center; gap: 14px; flex-wrap: wrap; }}
.ai-finale.compact .ai-finale-title {{ font-size: 1.7rem; animation: none; }}
.ai-finale.compact .ai-finale-line {{ font-size: .82rem; }}
.ai-finale-cup {{ font-size: 2rem; }}
.ai-finale-side {{ display: flex; gap: 16px; flex-wrap: wrap; }}
.ai-finale.compact .ai-tile {{ width: 38px; height: 38px; }}
.ai-source {{ font-size: .72rem; color: #6b4a26; border-left: 3px solid var(--gold); padding-left: 8px; margin: 4px 0 10px; }}
.st-key-panel_reveal_nav button {{ justify-content: flex-start !important; min-height: 0 !important; padding: 2px 10px !important; }}
.st-key-panel_reveal_nav {{ padding: 10px 12px !important; }}
.st-key-panel_reveal_nav button p {{ font-size: .84rem !important; text-align: left; }}
.st-key-panel_reveal_nav [data-testid="stVerticalBlock"] {{ gap: .35rem; }}
@media (min-width: 920px) and (min-height: 600px) {{
  .st-key-stage_reveal [class*="st-key-panel_tab_"] {{ max-height: calc(100vh - var(--ai-chrome) - 66px); overflow-y: auto; scrollbar-width: thin; }}
}}
.ai-results {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-top: 14px; position: relative; z-index: 1; }}
.ai-result {{ border: 2.5px solid var(--line); box-shadow: 3px 3px 0 #142a25; padding: 10px 12px; background: #f7ead2; color: var(--ink); }}
.ai-result.won {{ background: var(--gold); }}
.ai-result.lost {{ background: #e9cdbb; }}
.ai-result-kicker {{ font-family: 'Pixelify Sans', sans-serif; font-size: .75rem; letter-spacing: 1.5px; text-transform: uppercase; color: #6b4a22; }}
.ai-result-big {{ font-family: 'Silkscreen', monospace; font-weight: 700; font-size: 1.25rem; margin: 2px 0; }}
.ai-result-line {{ font-size: .8rem; line-height: 1.35; }}
.ai-confetti {{ position: absolute; inset: 0; pointer-events: none; z-index: 0; }}
.ai-confetti i {{ position: absolute; top: -12px; width: 8px; height: 8px; animation: ai-fall linear 2 both; opacity: .9; }}
@media (prefers-reduced-motion: reduce) {{ .ai-confetti, .ai-finale-title, .ai-stage {{ animation: none !important; }} .ai-confetti {{ display: none; }} }}
@keyframes ai-fall {{ 0% {{ transform: translateY(0) rotate(0); }} 100% {{ transform: translateY(420px) rotate(360deg); }} }}
@media (max-width: 760px) {{ .ai-results {{ grid-template-columns: 1fr; }} .ai-finale-title {{ font-size: 1.9rem; }} }}
.ai-pron {{ font-family: 'Space Mono', monospace; font-size: .72rem; font-weight: 400; color: #8a6d45; }}
.ai-partner-tag {{ font-family: 'Space Mono', monospace; font-size: .72rem; font-weight: 700; color: var(--teal); white-space: nowrap; margin-left: 4px; }}
/* Your turn: Caesar's helping hand (in place of the "who's here" line) and THE ISLAND'S READ */
.ai-help-line {{ font-size: .72rem; color: #5e4428; line-height: 1.28; background: #fbf1dc; border: 1.5px dashed #c9ad7b;
  padding: 2px 8px; margin: 2px 0 5px; }}
.ai-help-badge {{ display: inline-flex; align-items: center; gap: 4px; font-size: .66rem; font-weight: 700; letter-spacing: .06em;
  text-transform: uppercase; color: #a64f2c; margin-right: 4px; vertical-align: 1px; }}
.ai-read {{ background: #fdf3dc; border: 1.5px solid #c9ad7b; border-left: 4px solid var(--teal); padding: 2px 8px;
  margin: 5px 0 0; font-size: .72rem; color: var(--ink); line-height: 1.28; }}
.ai-read-title {{ font-family: 'Pixelify Sans', sans-serif; font-size: .74rem; letter-spacing: .08em; text-transform: uppercase;
  color: var(--teal); margin-right: 6px; }}
.ai-read-hint + .ai-read-hint::before {{ content: "·"; margin: 0 6px; color: #8a6d45; }}
.st-key-panel_chat .ai-read {{ margin: 4px 0 6px; }}
[data-testid="stMain"] .st-key-here_head button[data-testid^="stBaseButton"] {{ border: none !important; box-shadow: none !important;
  background: transparent !important; min-height: 0 !important; height: auto !important; padding: 0 2px !important; }}
.st-key-here_head button p {{ font-size: .74rem !important; text-decoration: underline; color: var(--rust-dark); }}
.st-key-here_head {{ gap: 6px !important; margin: 0; }}
.st-key-here_head button p {{ line-height: 1.1 !important; }}
/* the room's "This hour here" list: the round header is already in the top bar */
.st-key-panel_room div:has(> .ai-feed-phase) {{ display: none; }}
/* on your turn the room's list takes only what it holds, leaving the space to the Your Turn box */
.st-key-panel_room:has(.st-key-acts_here) .ai-scroll {{ min-height: 0 !important; }}
/* a long conversation (and the Fire Pit's earlier talk above it) scrolls inside its box: the message box,
   Send, Pass and End chat always stay in view */
@media (min-width: 920px) and (min-height: 600px) {{
  .st-key-stage_island .st-key-panel_chat .ai-chat {{ max-height: calc(100vh - var(--ai-chrome) - 230px) !important; }}
  .st-key-stage_island .st-key-panel_chat:has(textarea) .ai-chat {{ max-height: calc(100vh - var(--ai-chrome) - 360px) !important; }}
  .st-key-stage_island .st-key-panel_chat:has(.ai-read) .ai-chat {{ max-height: calc(100vh - var(--ai-chrome) - 258px) !important; }}
  .st-key-stage_island .st-key-panel_chat:has(.ai-read):has(textarea) .ai-chat {{ max-height: calc(100vh - var(--ai-chrome) - 388px) !important; }}
}}
/* MAP FIT: every face, name, star, seat count, YOU tag and "talking" line stays inside its card,
   even with all eight contestants in one room */
@media (min-width: 920px) and (min-height: 600px) {{
  /* a row of rooms grows with its fullest card; the other row gives up the space */
  :is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island > [data-testid="stLayoutWrapper"] {{ flex: 1 1 auto !important; min-height: auto !important; }}
  /* ...and a card never squeezes its faces: its content keeps its height, empty cards give way */
  :is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island [class*="st-key-room_"] > [data-testid="stElementContainer"]:first-child {{ min-height: auto !important; flex-shrink: 0 !important; }}
  @media (max-height: 780px) {{
    .st-key-stage_island .st-key-panel_island [class*="st-key-room_"][class*="st-key-room_"] {{ min-height: 72px !important; padding: 4px 8px 4px !important; }}
    .st-key-stage_island .st-key-panel_island .ai-people:not(.crowd) .ai-tile {{ width: 32px !important; height: 32px !important; }}
    .st-key-stage_island .st-key-panel_island .ai-people.crowd .ai-tile {{ width: 18px !important; height: 18px !important; }}
  }}
  /* the header wraps its tags under the room name rather than cutting them off */
  :is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island .ai-room-head {{ flex-wrap: wrap !important; row-gap: 2px !important; column-gap: 4px !important; }}
  @media (max-height: 800px) {{ .st-key-panel_allowance .ai-rules-step {{ font-size: .7rem; line-height: 1.25; margin-top: 2px; }} }}
  :is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island .ai-room-head .ai-here {{ margin-left: auto; }}
  /* crowded rooms: each face keeps to its own column, names a size smaller so all six letters fit */
  :is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island .ai-people.crowd > div {{
    width: 100% !important; min-width: 0 !important; font-size: .56rem !important; }}
  :is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island .ai-people.crowd .ai-nm {{ font-size: .56rem !important; }}
  /* the room header stays on one line: smaller tags, tighter gaps */
  :is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island .ai-room-head .ai-seats {{ font-size: .56rem !important; padding: 0 3px !important; }}
  :is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island .ai-room-head .ai-here {{ font-size: .56rem !important; padding: 1px 4px !important; }}
  :is(.st-key-stage_island, .st-key-stage_replay) .st-key-panel_island .ai-room-name {{ font-size: .88rem !important; }}
  /* who's talking: one short line in the card */
  .st-key-stage_island .st-key-panel_island [class*="st-key-room_"] .ai-whisper {{ display: flex !important;
    font-size: .62rem !important; margin: 1px 0 0 !important; gap: 4px; white-space: nowrap; }}
  .st-key-stage_island .st-key-panel_island [class*="st-key-room_"] .ai-whisper .ai-bubble {{ font-size: .55rem; padding: 0 4px; }}
}}
</style>
""", unsafe_allow_html=True)


# ---------- game setup + engine loop ----------

# The first sentence of six roles as the AIs were given it before the role wording became gender-neutral
# (December 2026). Games recorded before then (no "role_wording" in the record) show these in the reveal,
# so a replay quotes the role each AI was actually given.
ROLE_OPENERS_BEFORE_NEUTRAL = {
    "Charmer": "You are an effortlessly sociable, goofy, easygoing guy who wants to be everyone's buddy",
    "Villain": "You are a magnetic, polished queen bee who treats social influence as both an art and a source of pleasure",
    "Loyalist": "You are a passionate, dependable and fiercely loyal man who believes that standing by your people is a matter of honor",
    "Observer": "You are a quietly rebellious, effortlessly charismatic guy with a dry wit and a stubborn independent streak",
    "Chaos Agent": ("You are a bubbly, girly, theatrical agent of chaos with infectious energy, mischievous intelligence "
                    "and an outrageous sense of humor"),
    "Strategist": "You are an intense, competitive Type A overachiever with eldest-sister energy",
}
ROLE_WORDING = 2  # saved in every new game; records without it were played with the wording above


def start_game(mode, fake, demo_first=False):
    """Use the same confirmed configuration and adapter set as the terminal.
    demo_first: the class demo's "interview me first", saved on this game only (not process-wide)."""
    gate = st.session_state.get("engine_gate")
    if gate is not None and gate.locked():
        return
    # llm.FAKE_AI is one setting for the whole server: the public preview always forces it on, so no
    # visitor can switch a shared server to paid replies. Mixing live and simulated games on one local
    # server is not isolated (see README, "Deploying the preview").
    llm.FAKE_AI = bool(fake) or preview_mode()
    options = game.startup_config(mode)
    services = game.load_services()
    game.deal_cast(services)  # a new random cast each game: no knowing who's who from last time
    state = game.new_game(**options)
    state["role_wording"] = 2  # = ROLE_WORDING: the reveal quotes the role text this game's AIs were given
    if demo_first:
        state["demo_interview_first"] = True
    st.session_state.update(
        state=state, services=services, feed=[], feed_meta={}, last_phase=None,
        error=None, saved=False, mode=mode, moves=[], notice_cursor=0, shown=0, show_reveal=False, seen_tips=set(),
        phase_at={}, cards_done=set(), last_call_headers=set(), engine_delivery={"revision": 0, "done": True}, seen_notice_ids=set(), seen_notice_lines=[], pace="Click Next",
    )
    run_until_input(NO_INPUT)


def add_to_feed(kind, text):
    st.session_state.feed.append((kind, text))


def engine_stopped(state):
    return bool(state["phase"] == "finished" or state["blocked_reason"] or state["waiting_for"])


def drain_engine_events(state):
    """Recover a committed step after a rerun without calling the model again."""
    revision = state.get("step_revision", 0)
    delivery = st.session_state.setdefault("engine_delivery", {"revision": 0, "done": True})
    if revision == 0 or (delivery["revision"] == revision and delivery.get("done")):
        return 0
    record_moves(state)
    # Retrieve session objects before mutations: Streamlit may interrupt at these accesses.
    # The local list/dict mutations below contain no Streamlit yield points.
    feed = st.session_state.feed
    phase_at = st.session_state.phase_at
    headers = st.session_state.last_call_headers
    meta = st.session_state.setdefault("feed_meta", {})  # (before any change: a rerun can only stop us here)
    before = len(feed)
    if delivery["revision"] != revision:
        delivery.update(revision=revision, done=False)
    if state["phase"] == "finished" and ("finished", revision) not in headers:
        phase_at[len(feed)] = "finished"
        feed.append(("phase", "The reveal"))
        headers.add(("finished", revision))
    last_call_key = (state.get("round"), "last_call")
    if screen_extras.last_call_now(state) and last_call_key not in headers:
        phase_at[len(feed)] = "last_call"
        feed.append(("phase", "Last call"))
        headers.add(last_call_key)
    start = len(feed)
    feed.extend(("line", event) for event in state["events"])
    # each line's description (island.tag_event), filed by its place in the feed: written once per
    # engine step, so a rerun files the same keys again instead of adding copies
    for row in state.get("event_meta") or []:
        if 0 <= row.get("at", -1) < len(state["events"]):
            meta[start + row["at"]] = {k: v for k, v in row.items() if k != "at"}
    delivery["done"] = True
    return len(feed) - before


def step_once(answer):
    """One engine step. Its public lines go into the feed.
    Returns how many new things the player can see (feed lines, or moves they can see)."""
    state = st.session_state.state
    recovered = drain_engine_events(state)
    if recovered:
        return recovered
    phase = state["phase"]
    if phase != st.session_state.last_phase:
        st.session_state.last_phase = phase
        if phase in PHASE_TITLES:
            round_text = f" · round {state['round']}" if state.get("round") else ""
            st.session_state.setdefault("phase_at", {})[len(st.session_state.feed)] = phase  # for Caesar's card
            add_to_feed("phase", PHASE_TITLES[phase] + round_text)
            if show_words.PHASE_WORDS_KEY.get(phase):
                return 1  # Pause at a card even when this phase produces no dialogue.

    moves_before = sum(1 for m in st.session_state.moves if m.get("visible"))
    with game.game_cast(st.session_state.services):  # this game's cast in the prompts, nobody else's
        game.step(state, st.session_state.services, answer)
    added = drain_engine_events(state)
    moves_after = sum(1 for m in st.session_state.moves if m.get("visible"))
    return added + (moves_after - moves_before)


def run_engine(answer, one_line):
    # A shared gate for Next, Skip, timers and full reruns in this browser session.
    gate = st.session_state.setdefault("engine_gate", threading.Lock())
    if not gate.acquire(blocking=False):
        return
    try:
        _run_engine(answer, one_line)
    finally:
        gate.release()


def _run_engine(answer, one_line):
    """Step the engine until it needs the player, finishes, or gets stuck.
    one_line=True also stops as soon as one new thing is visible (the Click Next pace):
    the player reads that line while the next one is being written."""
    state = st.session_state.state
    try:
        for _ in range(MAX_STEPS_PER_CLICK):
            added = step_once(answer)
            answer = NO_INPUT
            if engine_stopped(state) or (one_line and added):
                break
        else:
            st.session_state.error = "The engine ran too many steps without needing you. Probably a loop bug."
    except game.StepBusy:
        return
    except island.MissingAgreement as error:
        state["blocked_reason"] = str(error)
    except llm.SetupError as error:
        st.session_state.error = "SETUP: " + str(error)
    except Exception:
        st.session_state.error = traceback.format_exc()

    if state["phase"] == "finished" and not st.session_state.saved:
        with game.game_cast(st.session_state.services):  # the saved file records this game's own cast
            game.save_progress(state, st.session_state.services)
        st.session_state.saved = True


def run_until_input(answer):
    """The old way: run the whole game until the player is needed ("All at once")."""
    run_engine(answer, one_line=False)


def advance_one_line(answer=NO_INPUT):
    """Run the engine only until exactly one new line exists (never further)."""
    run_engine(answer, one_line=True)


def engine_can_go():
    state = st.session_state.get("state")
    return bool(state) and not st.session_state.get("error") and not engine_stopped(state) and not (st.session_state.get("engine_gate") and st.session_state.engine_gate.locked())


def loading_text():
    what, quip = show_words.loading_for(st.session_state.state["phase"])
    return f"{what}... {quip}"


WAITING_TEXT = "The next line is on its way… Please wait."  # not "Caesar": a contestant may be next


def wait_for_engine():
    """If another copy of the page is still running a step (Streamlit starts a new copy when
    you click during a slow AI call), show one waiting message, wait for that step to finish,
    then redraw. Without the wait, this copy would draw "thinking" with no Next button, the
    other copy is stopped before it can redraw, and the screen would stay stuck."""
    gate = st.session_state.get("engine_gate")
    if gate is None or not gate.locked():
        return False
    st.info(WAITING_TEXT)
    if gate.acquire(timeout=180):  # only to wait: released straight away
        gate.release()
    st.rerun()
    return True


def submit(answer):
    if card_pending():
        return
    wait_for_engine()
    if show_typing(replying_now(), answer if isinstance(answer, str) else
                   (answer.get("text") if isinstance(answer, dict) else None)):
        advance_one_line(answer)
    else:
        with st.spinner(WAITING_TEXT):
            advance_one_line(answer)
    reveal_next()
    st.rerun()


# ---------- who moved where (notices) ----------



def name_of(person):
    return game.show(person, st.session_state.services["names"])


def record_moves(state):
    """Use the engine's notice records rather than guessing from snapshots."""
    import casting_board  # here too: some tests lift this function out of app.py on its own
    notices = state.get("action_notices", [])
    cursor = st.session_state.get("notice_cursor", 0)
    known = {m.get("notice_id") for m in st.session_state.moves}
    for number, notice in enumerate(notices[cursor:], cursor):
        if number in known:
            continue
        st.session_state.moves.append({
            "notice_id": number,
            "time": human.island_clock({"clock": notice["clock"], "settings": state["settings"]}),
            "text": screen_extras.notice_line(notice, st.session_state.services["names"]),
            "visible": casting_board.human_can_see(state, notice), "round": notice["round"],  # one rule for feed and board
        })
    st.session_state.notice_cursor = len(notices)


# ---------- small html helpers ----------

def esc(text):
    return html.escape(str(text))


def avatar_color(person):
    if person == HUMAN_NAME:
        return YOU_COLOR
    players = st.session_state.state.get("cast") or st.session_state.state.get("interview_order") or st.session_state.state["players"]
    index = players.index(person) if person in players else 0
    return AVATAR_COLORS[index % len(AVATAR_COLORS)]


def avatar(person, partner=False):
    """A face and a name. partner=True: a small star badge on the face (the name stays as it is)."""
    name = name_of(person)
    me = " me" if person == HUMAN_NAME else ""
    shown = "You" if person == HUMAN_NAME and not st.session_state.get("replay_mode") else name
    drawn = None
    try:  # the pixel face: your own look, or the contestant's drawing; a face must never break a screen
        import pixel_avatars  # here too: some tests lift this function out of app.py on its own
        if person == HUMAN_NAME:
            drawn = pixel_avatars.player_svg(st.session_state.state.get("player_look"))
        else:
            drawn = pixel_avatars.contestant_svg(person, name)
    except Exception:
        drawn = None
    face = (f"<div class='ai-tile{me}' style='background:{avatar_color(person)}'>"
            f"{drawn or esc(name[:1].upper())}</div>")
    if partner:
        face = scenes.mark_partner(face)
    return f"<div class='ai-av'>{face}<div class='ai-nm'>{esc(shown)}</div></div>"


# ---------- dialogue as speech bubbles ----------
# Every line comes out of a bubble beside the speaker's face: theirs on the left, yours on the right,
# Caesar in his own colours. Narration ("Island: Zayn walks to the Beach") is a small centred note.

SYSTEM_SPEAKERS = ("Island", "Island Time", "Game", "ELIMINATED", "The jury's vote")


def bubble_face(person):
    """A small face for a bubble: Caesar, the player, or a contestant (a role key or None)."""
    try:
        import pixel_avatars
        if person == "Caesar":
            return f"<div class='ai-tile ai-bub-tile host'>{pixel_avatars.caesar_svg()}</div>"
        if person == HUMAN_NAME:
            return (f"<div class='ai-tile ai-bub-tile me' style='background:{YOU_COLOR}'>"
                    f"{pixel_avatars.player_svg(st.session_state.state.get('player_look'))}</div>")
        if person:
            return (f"<div class='ai-tile ai-bub-tile' style='background:{avatar_color(person)}'>"
                    f"{pixel_avatars.contestant_svg(person, name_of(person))}</div>")
    except Exception:  # a face must never break a screen
        pass
    return "<div class='ai-tile ai-bub-tile blank'></div>"


def speaker_key(shown_name):
    """"Caesar", the human's role key, a contestant's role key, or None, for a name on screen."""
    shown_name = str(shown_name).strip()
    if shown_name == "Caesar":
        return "Caesar"
    names = st.session_state.services["names"]
    if shown_name == names.get(HUMAN_NAME):
        return HUMAN_NAME
    return role_of_name(shown_name)


def bubble_row(speaker, words, new=False, note="", dim=False, right=False):
    """One line as a speech bubble. speaker: the name as shown ("Caesar", "Selena", your name).
    right: put it on the right (an interview: Caesar on one side, the contestant on the other)."""
    who = speaker_key(speaker)
    kind = (" host" if who == "Caesar" else " mine" if who == HUMAN_NAME else "") + (" right" if right else "")
    label = speaker if who != HUMAN_NAME or st.session_state.get("replay_mode") else "You"
    extra = (" new" if new else "") + (" ai-replay-unheard" if dim else "")
    return (f"<div class='ai-bub-row{kind}{extra}'>{bubble_face(who)}<div class='ai-bub'>"
            f"<div class='ai-bub-name'>{esc(label)}{bubble_pronouns(who, speaker)}</div>"
            f"<div class='ai-bub-text'>{esc(words)}</div>{note}</div></div>")


def bubble_pronouns(who, speaker):
    """A contestant's pronouns, small, after their name in a bubble (not Caesar's)."""
    if who in (None, "Caesar"):
        return ""
    try:
        label = card_pronouns(name_of(who))
    except Exception:
        return ""
    return f" <span class='ai-bub-pro'>({esc(label)})</span>" if label else ""


def system_row(text):
    return f"<div class='ai-sys'><span>{esc(text)}</span></div>"


def line_html(line, new=False, note="", dim=False, right_speaker=None):
    """Any feed line: a bubble for speech, a small centred note for narration.
    right_speaker: a name whose lines go on the right (the contestant being interviewed)."""
    speaker, sep, words = str(line).partition(": ")
    speaker = speaker.strip()
    if sep and len(speaker) <= 24 and "Pair" not in speaker and speaker not in SYSTEM_SPEAKERS:
        return bubble_row(speaker, words, new=new, note=note, dim=dim,
                          right=bool(right_speaker) and speaker == right_speaker)
    return system_row(line)


def typing_html(person=None):
    """The "…" bubble shown while the next line is being written (person: who's replying, if known)."""
    if person == "Island":  # the island's own narration: a small centred note, no face
        return "<div class='ai-sys typing'><span>Island <span class='ai-dots'><i></i><i></i><i></i></span></span></div>"
    kind = " host" if person == "Caesar" else ""
    return (f"<div class='ai-bub-row typing{kind}'>{bubble_face(person)}<div class='ai-bub'>"
            "<div class='ai-dots'><i></i><i></i><i></i></div></div></div>")


def typing_slot(spot=False):
    """Make the spot for the "…" bubble, right under the lines just drawn. It's kept in this
    browser session only (never shared between visitors) and reset at the top of every run.
    spot: show a soft empty box there until someone is typing (the room view)."""
    st.session_state["_typing_slot"] = st.empty()
    if spot:
        st.session_state["_typing_slot"].markdown("<div class='ai-typing-spot'>Replies appear here as people talk</div>", unsafe_allow_html=True)
    return st.session_state["_typing_slot"]


def show_typing(person=None, my_line=None):
    """Before a slow AI call: show your own line straight away (if you just sent one), then the "…"
    bubble of whoever replies. False if this screen has no spot for it."""
    slot = st.session_state.get("_typing_slot")
    if slot is None:
        return False
    mine = bubble_row(name_of(HUMAN_NAME), my_line) if isinstance(my_line, str) and my_line.strip() else ""
    slot.markdown(mine + typing_html(person), unsafe_allow_html=True)
    return True


def replying_now():
    """Who will speak next, when the game knows: the other person in your chat, if you're in one."""
    state = st.session_state.state
    for convo in state.get("convos") or []:  # Island Time: whoever's turn it is to speak in your conversation
        if HUMAN_NAME in (convo.get("people") or []) and convo.get("status") == "active":
            who = island.speaking_order(convo)["current"]
            return who if who and who != HUMAN_NAME else None
    phase = shown_phase()
    if phase in ("island_hour", "last_call", "talk"):
        return "Island"  # turns, moves and other people's chats: the island moves on, nobody is "typing" to you
    if phase not in ("partner_chat", "vote_huddle"):
        return None
    convo = my_partner_chat()  # (the partner chat is kept after it ends, so only during its own phase)
    if convo and HUMAN_NAME in (convo.get("people") or []):
        others = [p for p in convo["people"] if p != HUMAN_NAME]
        if len(others) == 1:
            return others[0]
    return None


REPLAY_STAGE_LINES = {  # where a live game's line speaks to the player, a replay describes the human instead
    "picks": "Meet the human player: their look, casting picks and fun fact.",
    "casting": "Caesar meets every contestant. Who would make a good partner?",
}


def stage_banner_html(kind, line=None, hour=None, hours=None):
    """One bright strip saying what this screen is (show_words.STAGE_BANNERS). hour/hours (0-based,
    Island Time only) add a row of pips: which hour of the afternoon this is."""
    icon, title, default = show_words.STAGE_BANNERS.get(kind, ("", "", ""))
    if not title:
        return ""
    line = line or default
    pips = ""
    if hour is not None and hours:
        pips = ("<div class='ai-pips'>" + "".join(
            f"<span class='{'now' if i == hour else 'done' if i < hour else ''}'></span>" for i in range(hours))
            + f"<em>Hour {hour + 1} of {hours}</em></div>")
    return (f"<div class='ai-stage ai-stage-{esc(kind)}'><span class='ai-stage-icon'>{icon}</span>"
            f"<div><div class='ai-stage-title'>{esc(title)}</div><div class='ai-stage-line'>{esc(line)}</div>{pips}</div></div>")


LIVE_STAGE = {"intro": "casting", "opening": "casting", "pairing": "pairing", "round_twist": "start",
              "partner_chat": "strategy", "island_hour": "hour", "talk": "hour", "last_call": "last_hour",
              "notebook": "notebook", "vote_huddle": "checkin", "vote": "checkin", "elimination": "vote",
              "round_end": "vote", "final_pitches": "pitches", "jury_deliberation": "jury", "jury_vote": "jury",
              "final_result": "verdict", "final_guesses": "verdict", "finished": "verdict"}


def tip_line(kind):
    return f"<div class='ai-tip'>{esc(show_words.INPUT_TIPS[kind]['tip'])}</div>"


def card_heading(kicker, title, tip_kind=None):
    tip = tip_line(tip_kind) if tip_kind else ""
    st.markdown(f"<div class='ai-kicker'>{esc(kicker)}</div><div class='ai-h'>{esc(title)}</div>{tip}",
                unsafe_allow_html=True)


# ---------- header ----------

def show_header():
    """The top bar: never changes. Title + where we are on the left, four buttons on the right."""
    state = st.session_state.get("state")
    bits = []
    if state:
        bits.append(stage_title())
        # Island Time's hour is in the strip's pips; where you are and what you have left are on the
        # map and in Your actions, so the top bar stays one short line
            # where you are and what you have left are on the map and in Your actions, not up here
        partner = next((b if a == HUMAN_NAME else a for a, b in state.get("pairs", [])
                        if HUMAN_NAME in (a, b)), None)
        if partner:
            bits.append(f"Partner: {name_of(partner)}")

    with st.container(key="topbar"):
        welcome = not state and not st.session_state.get("chosen_mode")  # the banner has its own big title
        widths = [7.1, 0.9] if welcome else ([3.6, 0.8, 0.8, 1.0, 0.8, 1.1] if state else [7.1, 0.9])
        title, *buttons = st.columns(widths, vertical_alignment="center")
        if not welcome:
            title.markdown(
                f"<div class='ai-head'><span class='ai-title'>AGENT ISLAND</span>"
                f"<span class='ai-phase'>{esc(' · '.join(bits))}"
                + ("<span class='ai-sim' title='Simulated replies: no AI wrote these lines'>Simulated replies</span>"
                   if state and st.session_state.get("game_fake") else "")
                + "</span></div>", unsafe_allow_html=True)
        if buttons[0].button("Rules", key="top_rules", width="stretch"):
            open_rules()
        if state:
            if buttons[1].button("Cast", key="top_caesar", width="stretch", help="The casting board: everyone you've met"):
                casting_board_dialog()
            if buttons[2].button("Notebook", key="top_mine", width="stretch", help="Your private notebook"):
                my_notebook_dialog()
            if buttons[3].button("Feed", key="top_feed", width="stretch", help="Everything you've seen and heard so far"):
                full_feed_dialog()
            if buttons[4].button("New game", key="top_new", width="stretch",
                                 disabled=bool(st.session_state.get("engine_gate") and st.session_state.engine_gate.locked())):
                new_game_dialog()

    if state:  # the phase strip
        phase = shown_phase() if state["waiting_for"] != "name" else "name"
        current = next((i for i, (_, phases) in enumerate(PHASE_TABS) if phase in phases), -1)
        tabs = ""
        for i, (label, _) in enumerate(PHASE_TABS):
            status = "now" if i == current else ("done" if i < current else "next")
            arrow = "▶ " if status == "now" else ""
            tabs += f"<span class='ai-tab {status}'>{arrow}{esc(label)}</span>"
        st.markdown(f"<div class='ai-tabs ai-strip'>{tabs}</div>", unsafe_allow_html=True)


# ---------- the top bar's side panels ----------

@st.dialog("Leave this game?")
def new_game_dialog():
    st.markdown("This game ends here and can't be picked up again. Start a new one?")
    stay, leave = st.columns(2)
    if stay.button("Keep playing", key="new_game_cancel", width="stretch"):
        st.rerun()
    if leave.button("Start a new game", key="new_game_confirm", type="primary", width="stretch"):
        del st.session_state["state"]  # back to the welcome screen: pick Quick or Standard again
        st.session_state.chosen_mode = None
        st.rerun()


def board_shown():
    return revealed_lines() + list(st.session_state.get("seen_notice_lines", []))


@st.dialog("Casting board", width="large")
def casting_board_dialog():
    show_casting_board(board_shown())


def card_pronouns(name):
    """"she/her" for a name on the board: the contestants' fixed ones, the player's own pick."""
    state, names = st.session_state.state, st.session_state.services["names"]
    if name and name == names.get(HUMAN_NAME):
        return agents.pronoun_label(state.get("player_pronouns"))
    return agents.pronoun_label(agents.NAME_PRONOUNS.get(name))


def show_casting_board(shown):
    """The board's cards. shown: the lines on screen so far, or casting_board.EVERYTHING (a replay)."""
    cards = casting_board.casting_board(st.session_state.state, st.session_state.services["names"], shown)
    if not cards:
        st.info("The cast will appear as their interviews reach the screen.")
    columns = st.columns(2)
    for index, card in enumerate(cards):
        with columns[index % 2], st.container(border=True):
            pronoun = card_pronouns(card.get("name"))
            who = speaker_key(card["name"]) if card.get("name") else None
            st.markdown(f"<div class='ai-wish-head'>{bubble_face(who) if who else ''}<div><b>{esc(card.get('name') or 'Coming up')}</b>"
                        + (f" <span class='ai-note'>· {esc(pronoun)}</span>" if card.get("name") and pronoun else "")
                        + "</div></div>", unsafe_allow_html=True)
            started = bool(st.session_state.state.get("round"))  # before Island Time, "Still in" says nothing
            if started or card["status_text"] != "Still in":
                st.caption(card["status_text"])
            if card.get("partner"):
                st.write("Partner: " + card["partner"])
            if card.get("read"):
                st.write(card["read"])
            if card.get("latest") and (started or card["latest"] != "No recent sightings"):
                st.caption(card["latest"])
            profile = card.get("profile")
            if profile:
                with st.expander("🚪 Open profile"):
                    for line in profile.get("interview", []):
                        st.write(line)
                    for label, field in (("What Caesar noticed", "observation"), ("Possible storyline", "storyline")):
                        if (profile.get("caesar") or {}).get(field):
                            st.write(label + ": " + profile["caesar"][field])
                    st.markdown("**Recent conversations**")
                    for line in profile.get("with_you", []):
                        st.write(line)
                    for activity in profile.get("activity", []):
                        st.caption(f"Round {activity['round']}")
                        for event in activity.get("items", []):
                            st.write(event.get("text", str(event)) if isinstance(event, dict) else event)


@st.dialog("Caesar's notebook", width="large")
def caesar_notebook_dialog():
    show_caesar_notebook(boxed=False)


@st.dialog("My notebook")
def my_notebook_dialog():
    show_player_notebook()


def show_player_notebook(empty="Nothing yet. You'll fill it in after each Island Time."):
    entries = st.session_state.state.get("player_notebook", [])
    if not entries:
        st.caption(empty)
    for entry in entries:
        st.markdown(f"**Round {entry['round']}**")
        if entry["skipped"]:
            st.caption("Skipped")
            continue
        for key, value in entry["answers"].items():
            if key == "prediction" and type(value) is int:
                value = " & ".join(name_of(p) for p in entry["pairs"][value])
            elif isinstance(value, str):
                value = st.session_state.services["names"].get(value, value)
            st.write(key.replace("_", " ").title() + ": " + str(value if value is not None else "—"))


@st.dialog("Full feed", width="large")
def full_feed_dialog():
    st.caption("Your own record of the game: everything you've seen and heard so far, by round, phase and "
               "hour. What was said out loud, your own private chats, who you saw on the move and, once you're "
               "on the jury, what you watched unseen. Nothing you weren't there for.")
    sections = feed_sections()
    if not sections:
        st.markdown("<div class='ai-empty'>Nothing yet.</div>", unsafe_allow_html=True)
        return
    labels = [title for title, _ in sections]
    pick = st.selectbox("Jump to", list(range(len(sections))), index=len(sections) - 1,
                        format_func=lambda i: f"{i + 1}. {labels[i]}", key="feed_jump")
    title, start = sections[pick]
    end = sections[pick + 1][1] if pick + 1 < len(sections) else st.session_state.shown
    events = seen_events(start)[:max(0, end - (start or 0))]
    hours = feed_hours(events)
    hour = None
    if len(hours) > 1:  # Island Time: one hour at a time, or all of them
        options = [None] + hours
        hour = st.pills("Hour", options, default=None, key=f"feed_hour_{pick}", label_visibility="collapsed",
                        format_func=lambda h: "All hours" if h is None else feed_hour_label(h))
    st.markdown(REPLAY_CSS + f"<div class='ai-scroll ai-feed-record' style='max-height:520px'><div>"
                f"{feed_record_html(events, hour)}</div></div>", unsafe_allow_html=True)


def feed_hours(events):
    """The Island Time hours (clock numbers) these events happened in, in order: only hours that
    really have something in them (no made-up noon)."""
    return sorted({meta["clock"] for _, kind, _, meta in events
                   if meta and meta.get("kind") in ("line", "notice", "clock") and meta.get("clock") is not None})


def feed_hour_label(clock):
    return human.island_clock({"clock": clock, "settings": st.session_state.state.get("settings") or {}})


def feed_convo_label(meta):
    """The heading over one conversation in the Feed, like the replay's: where it was and who heard it."""
    scope, room = meta.get("scope"), meta.get("room")
    others = [name_of(p) for p in meta.get("people") or [] if p != HUMAN_NAME]
    icon = ROOM_ICON.get(room, "")
    if scope == "public":
        return f"🔥 Fire Pit · public conversation"
    if scope == "private":
        return f"🔒 Private chat with {' & '.join(others)} · {icon} {room}"
    if scope == "watched":
        place = f"{icon} {room}" if room else {"partner": "strategy chat", "vote_huddle": "check-in"}.get(meta.get("convo_kind"), "")
        return f"👁 You watched, unseen · {' & '.join(name_of(p) for p in meta.get('people') or [])} · {place}"
    if scope == "partner":
        return f"🔒 Strategy chat with your partner {' & '.join(others)}"
    if scope == "vote_huddle":
        return f"🔒 Check-in with your partner {' & '.join(others)}"
    if scope == "jury":
        return "⚖️ Jury room"
    return ""


def feed_record_html(events, hour=None):
    """The Feed's body: what the player saw, in order, in the replay's style. Each conversation gets a
    heading (where, public or private, who), each Island Time hour a time heading, comings and goings
    are small notes, and Caesar and the game keep their cards. hour: one Island Time hour, or all."""
    rows, convo, current = [], None, 0
    citations = notebook_tags()
    island_lines = {line.strip() for line in (st.session_state.state.get("island_citations") or {})}
    for _, kind, text, meta in events:
        if meta and meta.get("clock") is not None and meta.get("kind") in ("line", "notice", "clock"):
            current = meta["clock"]
        if hour is not None and current != hour:
            continue
        if kind == "phase" and text == "Last call":  # an announcement inside Island Time, not a new part
            rows.append("<div class='ai-replay-banner'>🔔 Last call: the final hour of Island Time</div>")
            convo = None
            continue
        if kind == "phase":
            rows.append(f"<div class='ai-replay-scene'>{esc(str(text).title() if str(text).isupper() else text)}</div>")
            convo = None
            continue
        if meta and meta.get("kind") == "clock":
            rows.append(f"<div class='ai-replay-scene' style='font-size:.85rem;margin-top:12px'>🕐 {esc(feed_hour_label(meta['clock']))}</div>")
            convo = None
            continue
        if meta and meta.get("kind") == "notice":
            rows.append(f"<div class='ai-replay-notice'>{esc(text.removeprefix('Island: '))}</div>")
            convo = None
            continue
        key = (meta.get("convo"), meta.get("scope")) if meta and meta.get("kind") == "line" and meta.get("scope") else None
        if key and key != convo:
            label = feed_convo_label(meta)
            if label:
                rows.append(f"<div class='ai-replay-label'>{esc(label)}</div>")
        convo = key
        rows.append(special_event_html(text) or "".join(line_html(line, note=caesar_note(line, citations, island_lines))
                                                        for line in str(text).split("\n") if line.strip()))
    return "".join(rows) or "<div class='ai-empty'>Nothing in this part yet.</div>"


def seen_events(start=0):
    """What the player has been shown, in order, from feed index start: [(index, kind, text, meta)].
    meta is the event's own description (island.tag_event: id, kind, round, clock, room, scope...)
    or None for lines that carry none (phase headers, the show's narration). Shown only: never a
    line the player hasn't clicked through to yet."""
    feed, meta = st.session_state.feed, st.session_state.get("feed_meta") or {}
    shown = min(st.session_state.shown, len(feed))
    return [(i, feed[i][0], feed[i][1], meta.get(i)) for i in range(start or 0, shown)]


def in_room(meta, room):
    """Whether an event happened in this room (a line said there, or someone arriving or leaving)."""
    return bool(meta) and room is not None and room in (meta.get("room"), meta.get("origin"))


def this_hour_here(room):
    """THIS HOUR HERE: what the player has witnessed in this room during the Island Time hour on
    screen, plus what was announced to everyone in that hour (the new hour, Caesar's last call).
    The hour on screen is that of the newest event shown, so it never runs ahead of the clicks."""
    state = st.session_state.state
    events = seen_events(current_phase_start())
    tagged = [m for _, kind, _, m in events if m and m.get("clock") is not None and m.get("round") == state.get("round")]
    hour, out, current = (tagged[-1]["clock"] if tagged else 0), [], 0  # the show's opening lines: the first hour
    for index, kind, text, meta in events:
        if kind != "line":
            continue
        if meta and meta.get("clock") is not None:
            current = meta["clock"]  # an untagged line belongs to the hour of the event before it
        if current != hour and not (meta and meta.get("clock") == hour):
            continue
        if meta is None or meta.get("kind") in ("clock", "announce") or in_room(meta, room):
            out.append((index, text, meta))
    return out


def room_history_entries(room):
    """What you've seen and heard at one room, in the order it reached your screen: its spoken lines
    and its comings and goings, each with its (round, hour). Chosen by the events' own records (where
    each one happened), never by matching words, and only from what you've already been shown."""
    return [((meta.get("round"), meta.get("clock")), text) for _, kind, text, meta in seen_events()
            if kind == "line" and meta and meta.get("kind") in ("line", "notice") and in_room(meta, room)]


@st.dialog("Room history", width="large")
def room_history_dialog(room):
    st.caption(f"What you've seen and heard at the {room}: who came and went, and what was said where you could "
               "hear it. Feed has everything else.")
    entries = room_history_entries(room)
    if not entries:
        st.markdown(f"<div class='ai-empty'>Nothing yet at the {esc(room)}.</div>", unsafe_allow_html=True)
        return
    settings = st.session_state.state.get("settings") or {}
    body, last = "", None
    for (round_number, clock), text in entries:
        if (round_number, clock) != last:
            last = (round_number, clock)
            hour = human.island_clock({"clock": clock or 0, "settings": settings}) if clock is not None else ""
            body += f"<div class='ai-kicker' style='margin:8px 0 2px'>Round {round_number} · {esc(hour)}</div>"
        body += special_event_html(text) or speech_row(text)
    # newest at the bottom, and the box opens scrolled down to it
    st.markdown(f"<div class='ai-scroll ai-room-history' style='max-height:480px'><div>{body}</div></div>",
                unsafe_allow_html=True)


HAND_ICON = ("<svg aria-hidden='true' width='12' height='12' viewBox='0 0 24 24' fill='none' stroke='currentColor' "
             "stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><path d='M18 11V6a2 2 0 0 0-4 0'/>"
             "<path d='M14 10V4a2 2 0 0 0-4 0v2'/><path d='M10 10.5V6a2 2 0 0 0-4 0v8'/>"
             "<path d='M18 8a2 2 0 1 1 4 0v6a8 8 0 0 1-8 8h-2c-2.8 0-4.5-.86-5.99-2.34l-3.6-3.6a2 2 0 0 1 2.83-2.82L7 15'/></svg>")


def helping_hand_html():
    """Your turn in Island Time: Caesar's helping hand as html ("" when there's nothing to say).
    Action advice, so it's for your turn only."""
    tip = casting_board.helping_hand(st.session_state.state, st.session_state.services["names"])
    return (f"<div class='ai-help-line'><span class='ai-help-badge'>{HAND_ICON}{esc(show_words.HELPING_HAND)}</span> "
            f"{esc(tip)}</div>") if tip else ""


def read_on_you_html(limit=2):
    """THE ISLAND'S READ as html, all through Island Time ("" when there's nothing to say):
    how the people here with you seem to feel about you, in words, at most two, never a number.
    Who you're talking with comes first. Hidden when you're alone or on the jury. From what's
    already known: no AI call, nothing hidden revealed."""
    state = st.session_state.state
    if HUMAN_NAME not in state.get("players", []):
        return ""
    hints = screen_extras.relationship_hints(state, st.session_state.services["names"], limit=limit)
    return (f"<div class='ai-read'><span class='ai-read-title'>The Island's Read</span> "
            + " ".join(f"<span class='ai-read-hint'>{esc(h)}</span>" for h in hints) + "</div>") if hints else ""


def feed_sections():
    """[(title, feed index)] for each phase seen so far ("Island Time · Round 1"), from the feed's
    own phase headers, so the full feed can jump by round and phase like a replay."""
    feed, shown = st.session_state.feed, st.session_state.shown
    sections = [(str(text).title() if str(text).isupper() else str(text), i)
                for i, (kind, text) in enumerate(feed[:shown])
                if kind == "phase" and text != "Last call"]  # last call is part of its Island Time
    if not sections and shown:
        sections = [("So far", 0)]
    elif sections and sections[0][1] > 0:
        sections.insert(0, ("Opening", 0))
    return sections


# ---------- How to Play ----------

# Julia's script lives in host.py (HOW_TO_PLAY): a list of (title, what Caesar says).
# Shown one card at a time: before the first game, and from the Rules buttons.

def how_to_play_html(words):
    """Caesar's How to Play words with their shape kept: paragraphs, CAPS headings, numbered steps."""
    parts, steps = [], []

    def flush_steps():
        if steps:
            parts.append("<ol class='ai-htp-steps'>" + "".join(steps) + "</ol>")
            steps.clear()

    for line in str(words).split("\n"):
        line = line.strip()
        if not line:
            flush_steps()
            continue
        number, dot, rest = line.partition(". ")
        if dot and number.isdigit():
            head, colon, tail = rest.partition(": ")
            tail = f"<span>{esc(tail)}</span>" if colon else ""
            head = head[:1] + head[1:].lower() if head.isupper() else head
            steps.append(f"<li><b class='ai-htp-num'>{number}</b><b>{esc(head)}</b>{tail}</li>")
            continue
        flush_steps()
        letters = [c for c in line if c.isalpha()]
        if letters and all(c.isupper() for c in letters) and len(line) < 40:
            parts.append(f"<div class='ai-htp-head'>{esc(line[:1] + line[1:].lower())}</div>")
        else:
            parts.append(f"<p>{esc(line)}</p>")
    flush_steps()
    return "".join(parts)


def chosen_mode():
    """The game being played, or the one picked on the welcome screen ("quick" until one is)."""
    return st.session_state.get("mode") if "state" in st.session_state else st.session_state.get("chosen_mode") or "quick"


# The welcome screen, step 1: pick the game. Facts from game.QUICK_PLAYERS / STANDARD_PLAYERS
# and host.how_to_play (Standard runs Island Time and the vote twice, noon to 6 pm).
MODE_CHOICES = {
    "quick": ("Quick", "6 contestants · 3 pairs",
              ["One Island Time (noon to 4 pm) and one vote", "Then the final: the jury picks the winners",
               "Best for your first game"]),
    "standard": ("Standard", "8 contestants · 4 pairs",
                 ["Two Island Times (noon to 6 pm) and two votes", "An immunity twist in round 1",
                  "Then the final: the jury picks the winners"]),
}


def preview_mode():
    """The public preview: no API key on the server (or AGENT_ISLAND_PREVIEW=1).
    New games use simulated replies, and the replays show real AI games."""
    return os.environ.get("AGENT_ISLAND_PREVIEW") == "1" or not llm.has_key()


# ---------- the welcome banner (matches the Agent Island banner: pixel sunset, palm, teal sea) ----------

HERO_CSS = """<style>
.ai-hero { position: relative; overflow: hidden; background: #1f4a43; border: 3px solid var(--line);
  box-shadow: 6px 6px 0 var(--teal-deep); margin: 0 0 14px; }
.ai-hero-art { position: absolute; inset: 0; width: 100%; height: 100%; }
.ai-hero-text { position: relative; z-index: 1; padding: 20px 28px 0; max-width: 64%; }
.ai-hero-kicker { font-family: 'Pixelify Sans', sans-serif; color: #f4c777; letter-spacing: 2px; font-size: .82rem;
  text-transform: uppercase; }
.ai-hero-title { font-family: 'Silkscreen', monospace; font-weight: 700; color: #f7ead2; font-size: 2.9rem; line-height: 1;
  margin: 6px 0 8px; text-shadow: 4px 4px 0 #142a25; white-space: nowrap; }
.ai-hero-line { font-family: 'Space Mono', monospace; color: #e8dcbc; font-size: .95rem; line-height: 1.5; }
.ai-hero-line b { color: #f4c777; font-weight: 700; }
.ai-hero-cast { position: relative; z-index: 1; display: flex; gap: 10px; align-items: flex-end; flex-wrap: wrap;
  padding: 12px 28px 12px; }
.ai-hero-face { width: 46px; height: 46px; border: 2px solid var(--line); background: #3d7f78;
  box-shadow: 2px 2px 0 rgba(20,42,37,.8); overflow: hidden; display: flex; align-items: center; justify-content: center; }
.ai-hero-face .ai-face { width: 100%; height: 100%; display: block; image-rendering: pixelated; }
.ai-hero-face.host { width: 56px; height: 56px; background: #c15a3c; }
.ai-hero-face.you { background: #f4c777; font-family: 'Silkscreen', monospace; font-size: 1.5rem; color: #1f4a43; }
.ai-hero-tag { font-family: 'Pixelify Sans', sans-serif; font-size: .72rem; color: #f7ead2; text-align: center; margin-top: 3px; }
@media (max-width: 1100px) { .ai-hero-text { max-width: 100%; } .ai-hero-art { opacity: .3; } }
@media (max-width: 760px) { .ai-hero-title { font-size: 1.9rem; white-space: normal; } .ai-hero-text { padding: 16px 18px 0; } }
</style>"""


def hero_art_svg():
    """The banner's scene, drawn in big pixels: stars, a striped setting sun, a palm, the sea."""
    px = []
    for x, y in ((62, 6), (70, 12), (88, 4), (95, 15), (55, 15), (80, 9)):  # little square stars
        px.append(f"<rect x='{x}' y='{y}' width='1' height='1' fill='#f7ead2' opacity='.8'/>")
    sun = ("<clipPath id='sun'><circle cx='80' cy='44' r='17'/></clipPath>"
           "<g clip-path='url(#sun)'><rect x='60' y='26' width='40' height='40' fill='#f4c777'/>"
           + "".join(f"<rect x='60' y='{y}' width='40' height='{h}' fill='#1f4a43'/>"
                     for y, h in ((44, 1), (48, 1.5), (52, 2), (56, 2.5)))
           + "</g>")
    sea = "".join(f"<rect x='0' y='{y}' width='100' height='{h}' fill='{c}'/>" for y, h, c in (
        (58, 2, '#3d7f78'), (61, 1, '#2f6b64'), (63, 2, '#3d7f78'), (66, 1, '#2f6b64'), (68, 3, '#3d7f78'),
        (72, 30, '#2f6b64')))
    trunk = "".join(f"<rect x='{91 - i // 3}' y='{24 + i * 2}' width='2' height='2' fill='#6b4423'/>" for i in range(18))
    fronds = ""
    for dx, rise in ((-1, -1.2), (-1, -0.4), (-0.6, -1.9), (0.6, -1.9), (1, -1.2), (1, -0.4)):  # pixel fronds that droop
        for i in range(1, 9):
            x, y = 90 + dx * i * 1.9, 21 + rise * i + 0.22 * i * i
            size = 2 if i < 7 else 1.5
            fronds += f"<rect x='{x:.1f}' y='{y:.1f}' width='{size}' height='{size}' fill='#142a25'/>"
    fronds += ("<rect x='88' y='22' width='2' height='2' fill='#c15a3c'/>"
               "<rect x='91' y='23' width='2' height='2' fill='#c15a3c'/>")
    return ("<svg class='ai-hero-art' viewBox='0 0 100 80' preserveAspectRatio='xMaxYMid slice' "
            "xmlns='http://www.w3.org/2000/svg' shape-rendering='crispEdges' aria-hidden='true'>"
            + "".join(px) + sun + sea + trunk + fronds + "</svg>")


def hero_html():
    """The welcome banner: title, the pitch, and the cast lined up on the shore."""
    faces = []
    try:
        faces.append(("host", pixel_avatars.caesar_svg(), "Caesar"))
        for name in pixel_avatars.BY_NAME:
            faces.append(("", pixel_avatars.contestant_svg(None, name), "?"))
    except Exception:  # a face must never break the welcome screen
        faces = []
    faces.append(("you", "?", "You"))
    cast = "".join(f"<div><div class='ai-hero-face {kind}'>{svg}</div><div class='ai-hero-tag'>{esc(tag)}</div></div>"
                   for kind, svg, tag in faces)
    return (HERO_CSS + "<div class='ai-hero'>" + hero_art_svg()
            + "<div class='ai-hero-text'><div class='ai-hero-kicker'>A reality show for AI agents</div>"
            "<div class='ai-hero-title'>AGENT ISLAND</div>"
            "<div class='ai-hero-line'>AI contestants with secret personalities. Caesar, a host who remembers "
            "everything. And <b>one hidden human: you</b>. Survive the votes with your partner, and don't let them "
            "figure out who's real.</div></div>"
            f"<div class='ai-hero-cast'>{cast}</div></div>")


def mode_picker():
    """Step 1 of the welcome: the banner, then three choices side by side (Quick, Standard, or watch
    a real recorded game), so the whole welcome fits on one screen. Step 2 is How to Play."""
    st.markdown(hero_html(), unsafe_allow_html=True)
    modes = replay.available()
    columns = st.columns(3 if modes else 2, gap="medium")
    for column, (mode, (name, size, points)) in zip(columns, MODE_CHOICES.items()):
        with column, st.container(key=f"panel_mode_{mode}"):
            items = "".join(f"<li>{esc(point)}</li>" for point in points)
            kicker = "Play yourself · simulated preview" if preview_mode() else "Play yourself"
            st.markdown(f"<div class='ai-kicker'>{kicker}</div><div class='ai-h' style='margin:0'>{name}</div>"
                        f"<div class='ai-note'>{size}</div>"
                        f"<ul class='ai-card-points' style='margin:8px 0 12px'>{items}</ul>", unsafe_allow_html=True)
            if st.button(f"Play {name}", key=f"pick_{mode}", type="primary", width="stretch"):
                st.session_state.chosen_mode = mode
                st.session_state.welcome_page = 0
                st.rerun()
    if modes:
        with columns[2], st.container(key="panel_mode_replay"):
            replay_picker(modes)
    if preview_mode():
        st.markdown("<div class='ai-tip' style='color:#e8dcbc;margin-top:6px'>Interactive preview: games you play here use "
                    "simulated replies, not live AI, so the dialogue is placeholder text. "
                    "The replays show what the real AI said.</div>", unsafe_allow_html=True)
    st.markdown("<div class='ai-tip' style='color:#e8dcbc;margin-top:2px'><b>The intelligence behind the island:</b> "
                "architecture, agent design, memory and the evaluation are documented "
                "<a href='https://github.com/turanyavarri/agent-island#readme' target='_blank' style='color:#f1c26a'>"
                "on GitHub</a>.</div>", unsafe_allow_html=True)
    presenter_settings()


def replay_picker(modes=None):
    """Watch a recorded real AI game, no key needed."""
    modes = modes or replay.available()
    if not modes:
        return
    st.markdown("<div class='ai-kicker'>Watch a real game</div><div class='ai-h' style='margin:0'>Replays</div>"
                "<div class='ai-note'>Real AI · no key needed</div>"
                "<div class='ai-tip' style='margin:8px 0 12px'>Full games recorded with real AI and a human player, "
                "moment by moment, ending with the reveal.</div>", unsafe_allow_html=True)
    for mode in MODE_CHOICES:
        if mode in modes:
            if st.button(f"{MODE_CHOICES[mode][0]} replay", key=f"replay_{mode}", width="stretch",
                         help=f"Watch a recorded {MODE_CHOICES[mode][0]} game, start to reveal"):
                start_replay(mode)


def presenter_settings():
    """For us, not players: collapsed under the game picker. Read when the game starts.
    Copied into plain keys because Streamlit forgets a widget's value once it's off screen."""
    st.session_state.setdefault("opt_fake", llm.FAKE_AI or preview_mode())
    st.session_state.setdefault("opt_demo", os.environ.get("AGENT_ISLAND_DEMO") == "1")
    with st.container(key="panel_presenter"), st.expander("Presenter settings"):  # panel_: cream card, readable
        if preview_mode():  # no key here, so live AI can't run: keep simulated replies on
            st.session_state.opt_fake = True
            st.toggle("Simulated replies (no AI, no tokens)", value=True, key="w_fake", disabled=True)
            st.caption("Live AI is off in this preview because no API key is set. "
                       "Run the game locally with your own key to play with real AI.")
        else:
            st.session_state.opt_fake = st.toggle(
                "Simulated replies (no AI, no tokens)", value=st.session_state.opt_fake, key="w_fake")
        st.session_state.opt_demo = st.toggle(
            "Class demo: interview me first", value=st.session_state.opt_demo, key="w_demo")
        st.caption("The producer view toggle is in the sidebar once a game starts.")


def how_to_play_card(key, on_finish, finish_label):
    """One How to Play card with Back / Next. key keeps each place's page separate.
    on_finish runs when the player presses the button on the last card."""
    cards = host.how_to_play(standard=chosen_mode() == "standard")
    page = min(st.session_state.get(key, 0), len(cards) - 1)
    scope = "fragment" if key == "rules_page" else "app"  # inside the pop-up, only redraw the pop-up
    title, words = cards[page]
    dots = "".join(
        f"<span style='display:inline-block;width:10px;height:10px;margin-right:5px;border:2px solid #2a1a0c;"
        f"background:{'#a5512c' if i == page else ('#f1c26a' if i < page else '#fbf4e1')}'></span>"
        for i in range(len(cards)))
    st.markdown(
        f"<div class='ai-kicker'>How to Play · {page + 1} of {len(cards)}</div>"
        f"<div class='ai-caesar'><div class='ai-tile ai-caesar-tile'>{pixel_avatars.caesar_svg()}</div>"
        f"<div><div class='ai-h' style='margin-bottom:4px'>{esc(title)}</div>"
        f"<div class='ai-speech ai-htp'>{how_to_play_html(words)}</div>"
        f"<div class='ai-note' style='margin-top:6px'>Caesar, your host</div></div></div>"
        f"<div style='margin:12px 0 10px'>{dots}</div>", unsafe_allow_html=True)

    back, nxt = st.columns(2)
    if page > 0 and back.button("Back", key=f"{key}_back", width="stretch"):
        st.session_state[key] = page - 1
        st.rerun(scope=scope)
    if page < len(cards) - 1:
        if nxt.button("Next", key=f"{key}_next", type="primary", width="stretch"):
            st.session_state[key] = page + 1
            st.rerun(scope=scope)
    elif nxt.button(finish_label, key=f"{key}_done", type="primary", width="stretch"):
        st.session_state[key] = 0
        on_finish()


# Which Rules topics each phase teaches (keys from show_words.RULES "unlocks").
PHASE_TEACHES = {
    "intro": {"caesar_notebook"},
    "pairing": {"caesar_notebook"},
    "partner_chat": {"partner_chat"},
    "island_hour": {"island_time", "private_chats"},
    "notebook": {"notebook"},
    "confessionals": {"confessionals"},
    "vote": {"vote"},
    "vote_results": {"vote"},
    "final_pitches": {"jury_box", "final_pitch"},
    "jury_deliberation": {"jury_box", "final_pitch"},
    "jury_vote": {"jury_box", "final_pitch"},
    "final_result": {"jury_box", "final_pitch"},
    "finished": {"reveal"},
}


def rules_seen():
    """Every topic the game has taught so far: the phases the player has reached."""
    seen = st.session_state.setdefault("seen_tips", set())
    phases = set(st.session_state.get("phase_at", {}).values())
    state = st.session_state.get("state")
    if state:
        phases.add(state["phase"])
        if HUMAN_NAME in state.get("eliminated", []):
            seen.add("jury_box")
    for phase in phases:
        seen |= PHASE_TEACHES.get(phase, set())
    return seen


@st.dialog("Rules", width="large")
def rules_dialog():
    state = st.session_state.get("state") or {}
    features = {key for key, value in state.get("features", {}).items() if value} if state else None
    if features is not None:
        features.add("notebook")
    standard = chosen_mode() == "standard"
    topics = show_words.rules_for(rules_seen(), standard=standard, features=features)
    st.caption("New topics unlock as the game teaches them.")
    for item in topics:
        if item["locked"]:
            st.markdown(f"<div class='ai-locked'>🔒 {esc(item['title'])}<span>{esc(item['lock_text'])}</span></div>",
                        unsafe_allow_html=True)
            continue
        with st.expander(item["title"], expanded=item["cards"] == "how_to_play"):
            if item["cards"] == "how_to_play":  # How to Play is the first topic: Caesar's cards
                how_to_play_card("rules_page", on_finish=lambda: None, finish_label="Got it")
                continue
            for line in item["lines"]:
                st.markdown(f"<div class='ai-rule'>{esc(line)}</div>", unsafe_allow_html=True)


def open_rules():
    st.session_state.rules_page = 0
    rules_dialog()


# ---------- feed ----------

# ---------- pacing ----------
# Lines appear one at a time. st.session_state.shown counts how many feed entries
# are visible. "Click Next" (the default): each Next shows the next written line,
# and only when none is waiting does it run the engine, until exactly one new line
# exists. No timer or skip control can advance the demo in the background.

PACE_SECONDS = {}  # No automatic playback.
PACE_OPTIONS = ["Click Next"]


def pace():
    return "Click Next"


def is_move_notice(entry):
    """"Island: Selena walks from the Fire Pit to the Kitchen." and the like: who went where."""
    kind, text = entry
    text = str(text)
    return kind == "line" and text.startswith("Island: ") and (" walks from " in text or " leaves the conversation" in text)


def reveal_next():
    """Show the next feed entry (phase headers come along with the line after them). Moves that are
    already written come together in one click: who walked where is information, not something to
    click through one person at a time. (The engine still never runs ahead for this.)"""
    feed = st.session_state.feed
    shown = st.session_state.shown
    while shown < len(feed) and feed[shown][0] == "phase":
        shown += 1
    shown = min(shown + 1, len(feed))
    while 0 < shown < len(feed) and is_move_notice(feed[shown - 1]) and is_move_notice(feed[shown]):
        shown += 1
    st.session_state.shown = shown


def caught_up():
    return st.session_state.shown >= len(st.session_state.feed)


def more_to_come():
    return not caught_up() or engine_can_go()


def next_line():
    """One Next: show a line that's already written, or write exactly one new one."""
    if card_pending():
        return
    if not caught_up():
        reveal_next()
    elif engine_can_go():
        advance_one_line()
        reveal_next()




def players_turn():
    """The input box only shows when it's really the player's turn: the engine is
    waiting for them, every line before it has been read, and Caesar's card is closed."""
    state = st.session_state.state
    gate = st.session_state.get("engine_gate")
    return bool(state["waiting_for"]) and caught_up() and not card_pending() and not (gate is not None and gate.locked())


# ---------- Caesar's card at the start of each phase ----------

def current_phase_start():
    """Feed index of the newest phase header the player has seen, or None."""
    feed = st.session_state.feed
    for index in range(min(st.session_state.shown, len(feed)) - 1, -1, -1):
        if feed[index][0] == "phase":
            return index
    return None


def shown_phase():
    """The engine phase the player is reading about (the engine may already be a line ahead)."""
    start = current_phase_start()
    phase = st.session_state.get("phase_at", {}).get(start)
    return phase or st.session_state.state["phase"]


def phase_card():
    """(feed index, show_words.phase_guide(...)) for the phase on screen, or (None, None)."""
    start = current_phase_start()
    phase = st.session_state.get("phase_at", {}).get(start)
    if start is None or phase is None:
        return None, None
    state = st.session_state.state
    voted_out = HUMAN_NAME in state.get("cast", []) and HUMAN_NAME not in state["players"]
    finalist = not voted_out and any(HUMAN_NAME in pair for pair in state.get("pairs", []))
    immunity = bool(state.get("settings", {}).get("twists")) and state.get("round") == 1  # Standard, round 1
    return start, show_words.phase_guide("island_hour" if phase == "last_call" else phase, voted_out=voted_out, finalist=finalist, immunity=immunity,
                                         last_call=(phase == "last_call"),
                                         standard=state.get("island_mode") == "standard",
                                         round_number=state.get("round") or 1, settings=state.get("settings"),
                                         immune_pair=bool(state.get("immune_pairs")))


def card_pending():
    start, guide = phase_card()
    return guide is not None and start not in st.session_state.setdefault("cards_done", set())


def show_phase_card():
    """Caesar's card when a phase opens (with Continue), then a one-line "Your job" strip."""
    start, guide = phase_card()
    if guide is None:
        line = show_words.PHASE_NOW.get(st.session_state.state["phase"])
        if line:
            _, _, rest = line.partition(": ")
            st.markdown(stage_strip_html(rest or line), unsafe_allow_html=True)
        return
    if start in st.session_state.setdefault("cards_done", set()):
        st.markdown(stage_strip_html(guide["text"]), unsafe_allow_html=True)
        return
    _, middle, _ = st.columns([1, 3, 1])
    with middle, st.container(key="panel_caesar_card"):
        st.markdown(
            f"<div class='ai-kicker'>{esc(guide['title'])}</div>"
            f"<div class='ai-card-speech'>{esc(guide['caesar'])}</div>"
            f"<div class='ai-card-job'><b>{esc(guide['label'])}:</b> {esc(guide['text'])}</div>",
            unsafe_allow_html=True)
        for point in guide.get("points", []):
            st.markdown("- " + point)
        helping_hand_line(repeats=[guide.get("text", "")] + list(guide.get("points", [])), boxed=False)
        if shown_phase() == "pairing" and st.session_state.state.get("pairs"):
            st.markdown(pairs_html(240) or "", unsafe_allow_html=True)
        if st.button("Continue", key="phase_card_continue", type="primary", width="stretch"):
            st.session_state.cards_done.add(start)
            st.rerun()


def live_stage_kind():
    """Which show_words.STAGE_BANNERS entry fits the screen right now (live game)."""
    state = st.session_state.state
    if state.get("waiting_for") == "partner_wish" and players_turn():
        return "wish"
    if state.get("waiting_for") == "name" or shown_phase() == "name":
        return "picks"
    return LIVE_STAGE.get(shown_phase(), "")


def banner_status_html(state):
    """Your standing, on the right of the Island Time strip: Hours, Moves left, Invitations left, each
    with its segments and numbers. A juror has no moves or invitations, so only the hours show."""
    settings = state["settings"]
    hours = settings["beats"]
    hour = min(state.get("clock", 0), hours - 1)
    rows = [("Hour", "".join(f"<span class='ai-seg {'now' if i == hour else 'done' if i < hour else 'todo'}'></span>"
                             for i in range(hours)), f"{hour + 1}/{hours}")]
    if HUMAN_NAME in state.get("players", []):
        for label, left, most in (("Moves left", state["moves_left"][HUMAN_NAME], settings.get("max_moves", 0)),
                                  ("Invitations left", state["convos_left"][HUMAN_NAME], settings.get("max_convos", 0))):
            rows.append((label, "".join(f"<span class='ai-seg{' spent' if i >= left else ''}'></span>" for i in range(most)),
                         f"{left}/{most}"))
    return ("<span class='ai-status'>" + "".join(
        f"<span class='ai-status-row'><span class='ai-status-label'>{esc(label)}</span><span class='ai-segs'>{segs}</span>"
        f"<span class='ai-status-count'>{count}</span></span>" for label, segs, count in rows) + "</span>")


def stage_strip_html(job):
    """The one strip under the phase tabs: the stage's heading (a bit of show) and your job right now."""
    kind = live_stage_kind()
    icon, title, line = show_words.STAGE_BANNERS.get(kind, ("", "", ""))
    if kind == "wish":  # the phase's own job line is about the announcement that comes after the wish
        job = line
    state = st.session_state.state
    pips = ""
    if kind in ("hour", "last_hour") and state.get("settings"):
        pips = banner_status_html(state)
    head = f"<span class='ai-strip-icon'>{icon}</span><b>{esc(title)}</b>" if title else ""
    tracker = turn_tracker_html() if kind in ("hour", "last_hour") else ""
    if tracker:  # Island Time: who's acting replaces the job line (the rules are in the Rules button)
        return f"<div class='ai-now ai-stage-{esc(kind)} ai-tracking'>{head}{tracker}{pips}</div>"
    return f"<div class='ai-now ai-stage-{esc(kind)}'>{head}<span class='ai-strip-job'>{esc(job or line)}</span>{pips}</div>"


def turn_tracker():
    """Who acts this hour, in order, and where the hour stands: straight from the engine's own
    schedule (state["_island"]: stage, action_order, action_index). Nothing is guessed: before the
    engine has drawn this hour's order, there's no tracker. Returns None outside Island Time.

    The order is drawn at the start of each hour; every turn in it shows up on screen within that same
    hour anyway, so showing it in advance gives away nothing the hour itself won't."""
    state = st.session_state.state
    control = state.get("_island") or {}
    if state.get("phase") not in ("island_hour", "last_call") or not control:
        return None
    order = [p for p in (control.get("action_order") or []) if p in state.get("players", [])]
    stage = control.get("stage")
    index = int(control.get("action_index") or 0)
    talking = next((c for c in state.get("convos") or [] if HUMAN_NAME in c["people"] and c.get("status") == "active"), None)
    return {"order": order, "stage": stage, "index": index, "convo": talking,
            "playing": HUMAN_NAME in state.get("players", [])}


def ordinal(number):
    return f"{number}{'th' if 10 <= number % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(number % 10, 'th')}"


def turn_status(t):
    """One plain line: which step of the hour this is, whose turn it is and what it means for you."""
    me = name_of(HUMAN_NAME)
    state = st.session_state.state
    if not t["playing"]:
        return "On the jury: pick a room to watch. Your secret mission is still on, and your final vote counts."
    stage = t["stage"]
    if stage == "answers":
        if players_turn() and state.get("waiting_for") == "island_answer":
            return "Someone invited you to a private chat. Say yes or no."
        return "Everyone has taken their turn. Invitations are being answered…"
    if stage == "lines":
        convo = t["convo"]
        if convo:
            who = island.speaking_order(convo)["current"]
            if who == HUMAN_NAME and players_turn():
                return "Your turn to speak: send a message or pass."
            return f"{name_of(who)} is speaking…" if who else "This conversation is wrapping up."
        return ("Socializing: your conversation is over for this hour." if talked_this_hour(state)
                else "Socializing: the conversations are happening. You're not in one this hour.")
    if stage != "actions":
        return "Island Time is wrapping up."
    order, index = t["order"], t["index"]
    if not order:
        return "A new hour is beginning."
    if index < len(order) and order[index] == HUMAN_NAME:
        return f"Your turn, {me}! Choose one action." if players_turn() else f"You're up, {me}."
    if HUMAN_NAME in order and order.index(HUMAN_NAME) < index:
        return "You've taken your turn. The talking starts once everyone has."
    acting = name_of(order[index]) if index < len(order) else ""
    ahead = order.index(HUMAN_NAME) - index if HUMAN_NAME in order else 0
    their = {"he/him": "his", "she/her": "her"}.get(card_pronouns(acting), "their") if acting else "their"
    return (f"{acting} is taking {their} turn. " +
            ("You're up next." if ahead == 1 else f"You're up after {ahead - 1} more." if ahead > 1 else ""))


def turn_tracker_html():
    t = turn_tracker()
    if not t:
        return ""
    order, index, stage = t["order"], t["index"], t["stage"]
    cells = ""
    if order:
        for number, person in enumerate(order):
            done = stage != "actions" or number < index
            now = stage == "actions" and number == index
            state_word = "✓" if done else "▶ Now" if now else ""
            me = " me" if person == HUMAN_NAME else ""
            cells += (f"<span class='ai-turn{' done' if done else ' now' if now else ''}{me}'>{bubble_face(person)}"
                      f"<span class='ai-turn-name'>{'You' if person == HUMAN_NAME else esc(name_of(person))}</span>"
                      f"<span class='ai-turn-state'>{state_word}</span></span>")
        position = (f"1 · Take your turn · {ordinal(min(index + 1, len(order)))} of {len(order)}" if stage == "actions"
                    else "2 · Socialize · all turns taken")
        cells = f"<span class='ai-turn-label'>{position}</span><span class='ai-turns'>{cells}</span>"
    return f"<span class='ai-tracker'>{cells}<span class='ai-turn-status'>{esc(turn_status(t))}</span></span>"


def next_speaker():
    feed = st.session_state.feed
    for kind, text in feed[st.session_state.shown:]:
        if kind == "line":
            speaker, sep, _ = str(text).partition(": ")
            if sep and len(speaker) <= 24 and "Pair" not in speaker and speaker.strip() not in ("Game", "ELIMINATED", "The jury's vote"):
                return speaker.strip()
            return None
    return None


def notebook_tags():
    """Caesar line -> "Selena's interview, Dylan's interview", for lines that cite his notebook."""
    state = st.session_state.state
    notebook = state.get("caesar_notebook") or {}
    names = {e["id"]: e.get("name", "") for e in notebook.values() if e}
    return {line.strip(): ", ".join(f"{names[i]}'s interview" for i in ids if i in names)
            for line, ids in (state.get("notebook_citations") or {}).items() if any(i in names for i in ids)}


# ---------- special lines get their own cards: immunity, vote totals, eliminated, winners ----------

def role_of_name(shown_name):
    """The role key for a name on screen (for avatars), or None."""
    names = st.session_state.services["names"]
    return next((role for role, name in names.items() if name == shown_name), None)


def faces(names_text):
    people = [role_of_name(n.strip()) for n in str(names_text).split("&")]
    return "".join(avatar(p) for p in people if p)


def totals_html(text):
    """'Vote totals:' / 'Jury totals:' + 'Pair 1 (Abel & Dylan): 2 votes' lines -> bars."""
    heading, *rows = str(text).split("\n")
    parsed = []
    for row in rows:
        label, _, count = row.rpartition(": ")
        votes = int(count.split()[0]) if count.split() and count.split()[0].isdigit() else 0
        parsed.append((label, votes, count))
    top = max([v for _, v, _ in parsed] or [1]) or 1
    jury = "jury" in heading.lower()
    bars = "".join(
        f"<div class='ai-tally'><span class='ai-tally-name'>{esc(label)}</span>"
        f"<span class='ai-tally-bar'><span style='width:{max(4, 100 * votes // top)}%'></span></span>"
        f"<b>{esc(count)}</b></div>" for label, votes, count in parsed)
    title = "The jury's votes" if jury else "The votes"
    return f"<div class='ai-event-card'><div class='ai-kicker'>{title}</div>{bars}</div>"


def special_event_html(text):
    """A card for lines that deserve one, or None for an ordinary line."""
    text = str(text)
    if text.startswith(("Vote totals:", "Jury totals:", "The jury's vote:")):
        return totals_html(text)
    for prefix, kicker, words, style in (
            ("ELIMINATED: ", "Eliminated", "Their island game is over. They join the jury.", "out"),
            ("Game: IMMUNITY: ", "Immunity", "Untouchable this round: nobody can vote them out.", "safe"),
            ("Game: WINNERS: ", "The winners", "The jury has spoken. They take the island.", "win"),
            ("Game: THE JURY'S CHOICE, LAST PAIR STANDING: ", "The winners",
             "The jury has spoken. The last pair standing takes the island.", "win")):
        if text.startswith(prefix):
            who = text[len(prefix):]
            return (f"<div class='ai-event-card {style}'><div class='ai-kicker'>{kicker}</div>"
                    f"<div class='ai-people' style='min-height:0;margin:6px 0'>{faces(who)}</div>"
                    f"<div class='ai-h' style='font-size:1.2rem;margin:0'>{esc(who)}</div>"
                    f"<div class='ai-tip' style='margin:2px 0 0'>{esc(words)}</div></div>")
    return None


def caesar_note(line, citations, island_lines):
    """The small note under a Caesar line that drew on his notebook, or on something said earlier on
    the island ("" for any other line). Used by the stage, the Feed and anywhere else lines are drawn."""
    speaker, sep, words = str(line).partition(": ")
    if not sep or speaker.strip() != "Caesar":
        return ""
    if words.strip() in citations:  # Caesar drew on his notebook for this line
        return f"<div class='ai-bub-note'>From Caesar's notebook · {esc(citations[words.strip()])}</div>"
    if words.strip() in island_lines:  # ...or on something said on the island
        return "<div class='ai-bub-note'>From earlier on the island</div>"
    return ""


def feed_html(height, start=0, end=None):
    """The lines the player has seen, from feed index start to end (the stage passes the
    current phase's header; the Full feed passes one section at a time)."""
    citations = notebook_tags()
    island_lines = {line.strip() for line in (st.session_state.state.get("island_citations") or {})}
    rows = []
    for kind, text in st.session_state.feed[start or 0:min(end or st.session_state.shown, st.session_state.shown)]:
        if kind == "phase":
            rows.append(f"<div><span class='ai-feed-phase'>{esc(text)}</span></div>")
            continue
        card = special_event_html(text)
        if card:
            rows.append(card)
            continue
        for line in str(text).split("\n"):
            if line.strip():
                rows.append(line_html(line, note=caesar_note(line, citations, island_lines)))
    # No "Something's happening" here: in Click Next nothing is being written until the player clicks,
    # so it read as "wait" next to a live Next button. The one waiting message sits by the navigation.
    body = "".join(rows) or "<div class='ai-empty'>Nothing has been said yet.</div>"
    return f"<div class='ai-scroll' style='max-height:{height}px'><div>{body}</div></div>"


# ---------- special stages: interviews and pairs ----------

def revealed_lines(start=0):
    """Public lines the player has seen, from feed index start."""
    return [text for kind, text in st.session_state.feed[start or 0:st.session_state.shown] if kind == "line"]


def typing_row():
    return ""  # A single waiting message lives beside the disabled navigation.


def speech_row(line, new=False):
    """new=True animates the line in (only the newest one, so redraws don't replay it)."""
    return line_html(line, new=new)


def interview_html():
    """Screen 3: one contestant at a time, like a door opening. Their self-intro, Caesar's
    question, their answer, his reaction, then "Saved to Caesar's casting board".
    Returns None when the lines on screen don't match the interview log (plain feed then)."""
    state = st.session_state.state
    order = state.get("interview_order") or []
    logs = state.get("interview_log") or {}
    seen = revealed_lines(current_phase_start())
    if not seen or not order:
        return None
    import casting_board
    on_stage = casting_board.interview_on_stage(order, logs, seen)
    if on_stage is None:
        return None
    current, count = on_stage
    number = order.index(current)
    log = logs[current]
    shown = log[:count]
    entry = (state.get("caesar_notebook") or {}).get(current)
    saved = ""
    if entry and count == len(log):
        fly = " new" if seen[-1] == log[-1] else ""  # it flies in once, when it's saved
        saved = (f"<div class='ai-saved{fly}'>📓 Saved to Caesar's casting board"
                 "<span>Open Casting board in the top bar to read his notes</span></div>")
    grid = ""
    for index, person in enumerate(order):  # the interview grid: everyone, in interview order
        status = "done" if index < number else "now" if index == number else "next"
        mark = {"done": "✓ Met", "now": "▶ Now", "next": "Up next" if index == number + 1 else ""}[status]
        grid += f"<div class='ai-grid-cell {status}'>{avatar(person)}<span>{mark}</span></div>"
    done_row = f"<div class='ai-iv-grid'>{grid}</div>"
    who = "Your interview" if current == HUMAN_NAME else f"Meet {name_of(current)}"
    pronouns = card_pronouns(name_of(current))
    return (f"<div class='ai-interview'>"
            f"<div class='ai-iv-head'><span class='ai-h' style='margin:0'>{esc(who)}</span>"
            f"<span class='ai-note' style='margin:0'>{esc(pronouns)} · interview {number + 1} of {len(order)}</span></div>"
            f"<div class='ai-iv-door{' open' if len(shown) == 1 else ''}'>"
            f"{''.join(line_html(line, new=line == seen[-1], right_speaker=name_of(current)) for line in shown)}</div>"
            f"{saved}{typing_row()}{done_row}</div>")


def pairs_html(height):
    """Screen 4: "Here are your pairs", one card per pair with Caesar's line for it."""
    state = st.session_state.state
    pairs = state.get("pairs") or []
    seen = revealed_lines(current_phase_start())
    if not pairs or not seen:
        return None
    names = st.session_state.services["names"]
    pairs_line = game.format_pairs(pairs, names)
    lines = state.get("pairing_lines") or []
    announcement = seen[0]
    top, cards = "", ""
    if not lines:  # random pairs: Caesar's announcement, then plain cards once the pairs are read out
        top = speech_row(announcement)
    if lines or pairs_line in seen:
        fresh = " new" if seen[-1] in (announcement, pairs_line) else ""
        for number, pair in enumerate(pairs):
            mine = " mine" if HUMAN_NAME in pair else ""
            badge = "<span class='ai-here'>YOUR PAIR</span>" if mine else ""
            line = (f"<div class='ai-pair-line'><b>Caesar:</b> {esc(lines[number])}</div>"
                    if number < len(lines) else "")
            cards += (f"<div class='ai-pair{mine}{fresh}'><div class='ai-room-head'><span class='ai-room-name'>Pair {number + 1}</span>"
                      f"{badge}</div><div class='ai-people'>{''.join(avatar(p) for p in pair)}</div>{line}</div>")
        cards = (f"<div class='ai-kicker' style='margin:4px 0 8px'>Here are your pairs</div>"
                 f"<div class='ai-pairs'>{cards}</div>")
        if lines and state.get("pairing_send_off"):
            cards += f"<div class='ai-pair-line' style='margin-top:10px'><b>Caesar:</b> {esc(state['pairing_send_off'])}</div>"
    rest = "".join(special_event_html(l) or speech_row(l) for l in seen[1:] if l != pairs_line)  # immunity and after
    return f"<div>{top}{cards}{rest}</div>"  # no scroll box: every pair stays in view


def my_partner_chat():
    """The partner chat the player is in (or just finished this round), or None."""
    state = st.session_state.state
    current = (state.get("_pair_chat") or {}).get("current")
    if current and HUMAN_NAME in current.get("people", []) and current.get("kind") == "partner":
        return current
    return next((c for c in reversed(state.get("pair_chats", []))
                 if c.get("kind") == "partner" and HUMAN_NAME in c["people"] and c.get("round") == state["round"]), None)


def partner_chat_html(height):
    """Screen 7: the partner chat front and center (Caesar's coaching sits beside it)."""
    convo = my_partner_chat()
    if not convo:
        return None
    other = next(p for p in convo["people"] if p != HUMAN_NAME)
    # Every line of this phase in the order it was heard: the chat, and anything said out loud around
    # it (Caesar sending everyone off to Island Time). Showing only the chat made the Next that
    # revealed Caesar's line look like a click that did nothing.
    bubbles = [line_html(line) for line in revealed_lines(current_phase_start())]
    body = "".join(bubbles) or "<div class='ai-empty'>Nobody has said anything yet.</div>"
    left = max(0, 4 - len(convo["lines"]))
    return (f"<div class='ai-chat-head'>{avatar(other)}<div><div class='ai-h' style='margin:0;font-size:1.15rem'>"
            f"Partner chat with {esc(name_of(other))}</div><div class='ai-tip' style='margin:0'>"
            f"Just the two of you · free, it doesn't use a private chat · {left} line{'' if left == 1 else 's'} left</div></div></div>"
            f"<div class='ai-scroll ai-chat' style='max-height:{height}px'><div>{body}{typing_row()}</div></div>")


def jury_html(height):
    """The jury deliberates in rooms, laid out like Island Time: one room per jury pair,
    then (Standard) the spokespeople's debate. Only lines the player has seen show."""
    state = st.session_state.state
    control = state.get("_pair_chat") or {}
    finished = [c for c in state.get("pair_chats", []) if c.get("kind") in ("jury_pair", "jury_debate")]
    current = control.get("current")
    rooms = [(c, "done") for c in finished]
    if current and current.get("kind") in ("jury_pair", "jury_debate"):
        rooms.append((current, "now"))
    if control.get("stage") == "jury_pair":
        rooms += [({"people": list(pair), "lines": [], "kind": "jury_pair"}, "next")
                  for pair in control.get("queue", [])[control.get("index", 0) + (1 if current else 0):]]
    if not rooms:
        return None
    seen = set(revealed_lines())
    speakers = {row["person"] for row in state.get("jury_spokespeople", [])}
    cards, used, number = "", set(), 0
    for convo, status in rooms:
        lines = [l for l in convo["lines"] if l in seen]
        used |= set(lines)
        if convo["kind"] == "jury_debate":
            title = "The spokespeople debate"
        else:
            number += 1
            title = f"Jury room {number}"
        badge = {"now": "<span class='ai-here'>TALKING NOW</span>", "done": "<span class='ai-note'>Done</span>",
                 "next": "<span class='ai-note'>Waiting</span>"}[status]
        people = "".join(avatar(p) + ("<div class='ai-note' style='text-align:center'>speaks</div>"
                                      if p in speakers and convo["kind"] == "jury_pair" else "")
                         for p in convo["people"])
        said = "".join(f"<div class='ai-pair-line'><b>{esc(l.partition(': ')[0])}:</b> {esc(l.partition(': ')[2])}</div>"
                       for l in lines)
        you = " mine" if HUMAN_NAME in convo["people"] else ""
        cards += (f"<div class='ai-pair{you}'><div class='ai-room-head'><span class='ai-room-name'>{title}</span>{badge}</div>"
                  f"<div class='ai-people'>{people}</div>{said}</div>")
    others = [l for l in revealed_lines(current_phase_start()) if l not in used]
    rest = "".join(special_event_html(l) or speech_row(l) for l in others)
    return (f"<div class='ai-scroll' style='max-height:{height + 160}px'><div>"
            f"<div class='ai-kicker' style='margin-bottom:8px'>The jury talks it over</div>"
            f"<div class='ai-pairs'>{cards}</div>{rest}{typing_row()}</div></div>")


def stage_html(height):
    phase = shown_phase()
    special = (interview_html() if phase == "intro" else pairs_html(height) if phase == "pairing"
               else partner_chat_html(height) if phase == "partner_chat"
               else jury_html(height) if phase == "jury_deliberation" else None)
    return special or feed_html(height, current_phase_start())


def next_label():
    """Say what Next will do, when the screen knows: meet the next contestant, carry on with
    Island Time, or just the next line."""
    phase = shown_phase()
    if phase == "pairing" and caught_up():
        return "Continue"
    if phase in ("island_hour", "last_call"):
        state = st.session_state.state
        talking = any(c.get("status") == "active" and HUMAN_NAME in c["people"] for c in state.get("convos") or [])
        return "Continue conversation ▸" if talking else "Continue Island Time ▸"
    if phase == "intro":
        state = st.session_state.state
        order, logs = state.get("interview_order") or [], state.get("interview_log") or {}
        seen = revealed_lines(current_phase_start())
        import casting_board
        on_stage = casting_board.interview_on_stage(order, logs, seen) if seen and order else None
        if on_stage:
            current, count = on_stage
            # over when every line of it is on screen AND the engine has moved on to the next person
            # (the log grows a line at a time, so "all of the log shown" alone isn't the end: with
            # the intro and question shown, the answer and Caesar's reaction just aren't written yet)
            finished = state.get("phase") != "intro" or order.index(current) < int(state.get("turn_index") or 0)
            if finished and count >= len(logs.get(current) or []):  # this interview is over
                after = order[order.index(current) + 1:]
                if not after:
                    return "Continue ▸"
                return "Your interview ▸" if after[0] == HUMAN_NAME else f"Meet {name_of(after[0])} ▸"
    return "Next line ▸"


def feed_body(height, spot=False):
    st.markdown(stage_html(height), unsafe_allow_html=True)
    typing_slot(spot)  # the "…" bubble appears here while the next line is being written
    next_button()


def next_button():
    """The one Next button, named for what it does (next_label)."""
    if wait_for_engine():
        return
    if more_to_come() and not card_pending():
        button_text = next_label()
        navigation = st.empty()
        if navigation.button(button_text, key="feed_next", type="primary", width="stretch"):
            navigation.empty()
            if caught_up() and engine_can_go():
                show_typing(replying_now())
            next_line()
            st.rerun()


# ---------- the show's scenery: one scene per phase, all from scenes.py ----------
# Which backdrop each phase uses. The Island Time rooms are separate (room_view): these are settings
# for the show around them, not places anyone can walk to.
PHASE_SCENE = {"opening": "stage", "intro": "stage", "pairing": "stage", "round_twist": "stage", "prediction": "stage",
               "partner_chat": "lounge", "vote_huddle": "lounge", "notebook": "confessional",
               "confessionals": "confessional", "vote": "ceremony", "elimination": "ceremony", "round_end": "ceremony",
               "final_pitches": "jury", "jury_deliberation": "jury", "jury_vote": "jury",
               "final_result": "stage", "final_guesses": "confessional", "finished": "stage"}


def scene_person(person, tag="", speaking=False):
    you = person == HUMAN_NAME and not st.session_state.get("replay_mode")
    name = "Caesar" if person == "Caesar" else ("You" if you else name_of(person))
    return (bubble_face(person), name, tag, speaking)


def solo_scene(kind, label, height=96, host=None):
    """A small scene for a turn card: the backdrop, you in it, and (optionally) Caesar's line."""
    say = ("Caesar", host, "left") if host else None
    cast = ([scene_person("Caesar")] if host else []) + [scene_person(HUMAN_NAME)]
    st.markdown(scenes.scene_html(kind, cast, say=say, label=label, height=height, spread=bool(host)),
                unsafe_allow_html=True)


def turn_scene_panel(turn):
    """The left half of a form screen: where you are in the show, and what this screen is for."""
    state = st.session_state.state
    with st.container(key="panel_scene"):
        if turn == "name":
            st.markdown(scenes.scene_html("backstage", (), label="Backstage", height=200)
                        + f"<div class='ai-host-line'><b>Caesar:</b> {esc(show_words.HOST_LINES['picks'])}</div>",
                        unsafe_allow_html=True)
            look_picker()
        elif turn == "notebook":
            st.markdown(scenes.scene_html("confessional", [scene_person(HUMAN_NAME)], label="Your notebook · off the record",
                                          height=200)
                        + "<span class='ai-flag'>Optional · only you see this</span> <span class='ai-note'>"
                        "Not shared with Caesar or the contestants. It comes back at the reveal.</span>",
                        unsafe_allow_html=True)
            helping_hand_line(boxed=False)
        elif turn == "vote":
            notes = []
            own = game.find_my_pair(HUMAN_NAME, state["pairs"])
            names = st.session_state.services["names"]
            if own is not None:
                notes.append(show_words.OWN_PAIR_NOT_ON_BALLOT.format(pair=human.format_pair(state["pairs"][own], names)))
            immune = [human.format_pair(state["pairs"][p], names) for p in state.get("immune_pairs", [])]
            if immune:
                notes.append(show_words.immune_note(immune))
            st.markdown(scenes.scene_html("ceremony", [scene_person("Caesar", speaking=True)]
                                          + [scene_person(p, "Your partner" if p == my_partner() else "") for p in state["players"]],
                                          height=200, spread=True)
                        + f"<div class='ai-host-line'><b>Caesar:</b> {esc(show_words.HOST_LINES['vote'])}</div>"
                        f"<div class='ai-tip'>{esc(' '.join(notes))}</div>", unsafe_allow_html=True)
            helping_hand_line(boxed=False)
        else:  # the jury vote
            st.markdown(scenes.scene_html("jury", [scene_person("Caesar")] + [scene_person(p, "Your partner" if p == my_partner() else "")
                                                                   for p in state["players"]],
                                          label="The jury deck", height=200, spread=True)
                        + f"<div class='ai-host-line'><b>Caesar:</b> {esc(show_words.HOST_LINES['jury'])}</div>"
                        "<div class='ai-tip'>You're on the jury: your vote decides who wins Agent Island, and your "
                        "secret mission is still on.</div>", unsafe_allow_html=True)


def phase_scene_html(phase, height=124):
    """The scene at the top of the stage for this phase: Caesar on one side, the people this moment
    is about on the other, and one bubble: the last line you've heard here if one of them said it,
    otherwise Caesar's scripted host line for the scene (show_words.HOST_LINES)."""
    kind = PHASE_SCENE.get(phase)
    if not kind:
        return ""
    state = st.session_state.state
    seen = revealed_lines(current_phase_start())
    people = []
    if phase == "intro":
        order, logs = state.get("interview_order") or [], state.get("interview_log") or {}
        on_stage = casting_board.interview_on_stage(order, logs, seen) if seen and order else None
        people = [on_stage[0]] if on_stage else []
    elif kind in ("stage", "ceremony", "jury"):
        people = list(state.get("players") or [])
    partner = my_partner()
    speaker, words = None, ""
    if seen:
        who, sep, said = seen[-1].partition(": ")
        key = speaker_key(who.strip()) if sep else None
        if key == "Caesar" or key in people:
            speaker, words = key, said
    cast = [scene_person("Caesar", speaking=speaker == "Caesar")]
    cast += [scene_person(p, "Your partner" if p == partner else "", speaking=p == speaker) for p in people]
    stage_key = LIVE_STAGE.get(phase, "")
    # No bubbles here: what's been said is right below the scene, so the stage just lights up whoever
    # spoke. Before anyone has, Caesar's scripted host line sits under the scene (never over a face).
    host = show_words.HOST_LINES.get(stage_key) if not (speaker or seen) else None
    if host:
        cast[0] = scene_person("Caesar", speaking=True)
    return (scenes.scene_html(kind, cast, height=height, spread=True)
            + (f"<div class='ai-host-line'><b>Caesar:</b> {esc(host)}</div>" if host else ""))


FEED_TITLES = {"intro": "The interviews", "opening": "The interviews", "pairing": "The pairing",
               "round_twist": "Who's safe?", "prediction": "Who's safe?", "partner_chat": "Partner chat",
               "notebook": "Notebook time", "confessionals": "Confessionals", "vote_huddle": "Partner check-ins",
               "vote": "The vote", "elimination": "The vote", "round_end": "End of the round",
               "final_pitches": "Final pitches", "jury_deliberation": "The jury", "jury_vote": "The jury votes",
               "final_result": "The verdict", "final_guesses": "The verdict", "finished": "The verdict"}


def feed_subtitle():
    """Island Time: where you are and who can hear what (a line under "What you hear")."""
    state = st.session_state.state
    room = next((r for r, people in (state.get("rooms") or {}).items() if HUMAN_NAME in people), None)
    if not room:
        return ""
    if room == "Fire Pit":
        return "Fire Pit · public: everyone here hears everything"
    return f"{room} · you hear the room, never other people's private chats"


def show_feed(height=360):
    with st.container(key="panel_feed"):
        phase = shown_phase()
        if phase in ("island_hour", "last_call"):
            card_heading(stage_title(), "What you hear")
            sub = feed_subtitle()
            if sub:
                st.markdown(f"<div class='ai-feed-sub'>{esc(sub)}</div>", unsafe_allow_html=True)
        elif phase == "intro" and interview_html():  # the interview names itself ("Meet Dylan")
            st.markdown(f"<div class='ai-kicker'>{esc(stage_title())} · the interviews</div>", unsafe_allow_html=True)
        else:
            card_heading(stage_title(), FEED_TITLES.get(phase, "What you hear"))
        if phase not in ("island_hour", "last_call"):
            scene = phase_scene_html(phase, height=140 if phase == "intro" else 124)
            if scene:
                st.markdown(scene, unsafe_allow_html=True)
        feed_body(height)


def stage_title():
    state = st.session_state.state
    phase = shown_phase()
    if phase in ("name", "opening", "intro"):
        return "Meet the cast"
    if phase in FINAL_PHASES:
        return "The final"
    round_text = f"Round {state['round']} · " if state.get("round") else ""
    return round_text + PHASE_TITLES.get(phase, "On the island")


# ---------- Island Hour: your room on the left, the island map on the right ----------
# The room is a zoomed-in view of where you are (the scene, who's there, what's said, what you can
# do); the map is the zoomed-out view, with Enter room on every other room. During a private chat
# the room view turns into the chat, and the map stays exactly where it is.

ROOM_SLOT = {"Fire Pit": 0, "Beach": 1, "Hot Tub": 2, "Kitchen": 2, "Hammocks": 3}
ROOM_ICON = {"Fire Pit": "🔥", "Beach": "🌊", "Hot Tub": "♨️", "Kitchen": "🍳", "Hammocks": "🌴"}


def map_rooms(state):
    """The four rooms in their places on the map (a recording from before the Hot Tub keeps its Kitchen)."""
    names = list((state.get("rooms") or {}).keys())
    if len(names) != 4 or any(n not in ROOM_SLOT for n in names):
        names = list(island.rooms_for(names))
    return sorted(names, key=ROOM_SLOT.get)


def my_partner():
    state = st.session_state.state
    return next((b if a == HUMAN_NAME else a for a, b in state.get("pairs", []) if HUMAN_NAME in (a, b)), None)


def island_moment():
    """Everything both sides of Island Time need, worked out once per run from the game state."""
    state = st.session_state.state
    playing = HUMAN_NAME in state["players"]
    view = island.agent_view(state, HUMAN_NAME) if playing else None
    my_room = next((r for r, people in state["rooms"].items() if HUMAN_NAME in people), None)
    if my_room is None and HUMAN_NAME in state.get("cast", []):  # a juror: the room they're watching
        my_room = island_engine.watched_room(state) if "_island" in state else None
    my_turn = state["waiting_for"] == "island_action" and playing and players_turn()
    menu = human.island_menu(view, st.session_state.services["names"]) if my_turn else []
    mine = [c for c in state["convos"] if HUMAN_NAME in c["people"]]
    talking = next((c for c in mine if c.get("status") == "active"), None)
    private = next((c for c in mine if c.get("kind") == "private"), None)
    return {"state": state, "view": view, "room": my_room, "my_turn": my_turn, "playing": playing,
            "options": (view or {}).get("action_options") or {}, "actions": [action for _, action in menu],
            "convo": talking, "private": private, "stage": (state.get("_island") or {}).get("stage"),
            "answering": state["waiting_for"] == "island_answer" and playing and players_turn(),
            "watching": state["waiting_for"] == "jury_watch" and players_turn()}


def show_island(moment=None):
    """The map: four rooms in their places, who's in each, the Fire Pit's free seats, and (on the
    jury) Watch. It's for looking: moving is a choice in your turn box, so a click here never uses
    a move by accident."""
    moment = moment or island_moment()
    state = moment["state"]
    in_convo = {person: c for c in state["convos"] for person in c["people"]}
    with st.container(key="panel_island"):
        st.markdown("<div class='ai-room-head'><span class='ai-h' style='margin:0;font-size:1.1rem'>The island</span>"
                    "<span class='ai-note' style='margin:0'><span class='ai-key-partner'>★</span> your partner</span></div>", unsafe_allow_html=True)
        rooms = map_rooms(state)  # The map shows activity everywhere, never private words.
        for row in (rooms[:2], rooms[2:]):
            for column, room in zip(st.columns(2), row):
                with column:
                    room_card(state, room, room == moment["room"], moment, in_convo)


def seats_text(state, room):
    """'2/4' for the Fire Pit (who's sitting there out of its seats); '' anywhere else."""
    seats = (state.get("settings") or {}).get("fire_pit_seats")
    if room != "Fire Pit" or not seats:
        return ""
    return f"{len(state['rooms'].get(room, []))}/{seats}"


def talking_label(convo, past):
    """What the map says about one conversation it can see (never its words)."""
    people = convo["people"]
    if convo.get("kind") == "group":
        return f"{len(people)} {'talked' if past else 'are talking'} round the fire"
    a, b = people[0], people[1]
    if HUMAN_NAME in (a, b):
        other = b if a == HUMAN_NAME else a
        me = esc(name_of(HUMAN_NAME)) if past else "You"
        return f"{me} &amp; {esc(name_of(other))} {'talked' if past else 'are talking'}"
    return f"{esc(name_of(a))} &amp; {esc(name_of(b))} {'whispered' if past else 'are whispering'}"


def map_talk_line(convos):
    """The live map's one line about the conversations in a room (who, never what)."""
    if len(convos) > 1:
        return f"{len(convos)} conversations"
    convo = convos[0]
    if convo.get("kind") == "group":
        return f"{len(convo['people'])} talking together"
    a, b = (("You" if p == HUMAN_NAME else esc(name_of(p))) for p in convo["people"][:2])
    if b == "You":
        a, b = b, a
    return f"{a} &amp; {b} talking"


def room_card(state, room, mine, moment, in_convo):
    key, _ = ROOM_STYLE[room]
    people = state["rooms"].get(room, [])
    partner = my_partner()
    with st.container(key=f"room_{key}{'_mine' if mine else ''}"):
        juror = HUMAN_NAME not in state.get("players", [])
        past = bool(st.session_state.get("replay_mode"))  # a replay: a moment that already happened
        if past:
            label = f"{name_of(HUMAN_NAME).upper()} {'WATCHED HERE' if juror else 'WAS HERE'}"
        else:
            label = "WATCHING" if juror else ("IN A CHAT" if moment and moment.get("convo") and moment["convo"].get("kind") == "private" else "YOU")
        here = f"<span class='ai-here'>{esc(label)}</span>" if mine else ""
        seats = "" if past else seats_text(state, room)
        full = bool(seats) and len(people) >= state["settings"]["fire_pit_seats"]
        seat_tag = (f"<span class='ai-seats{' full' if full else ''}' title='Seats at the Fire Pit: first come, first served'>"
                    f"{'FULL ' if full else ''}{seats}</span>") if seats else ""
        here_talks = [c for c in state["convos"] if c["room"] == room and c.get("status", "active") == "active"]
        if past:
            talks = "".join(f"<div class='ai-whisper'><span class='ai-bubble'>• • •</span>{talking_label(c, past)}</div>"
                            for c in here_talks)
        else:  # the live map: one short line, so a crowded card keeps room for its faces
            talks = (f"<div class='ai-whisper'><span class='ai-bubble'>• • •</span>{map_talk_line(here_talks)}</div>"
                     if here_talks else "")
        faces = "".join(avatar(p, partner=p == partner and not past)
                        for p in people) or "<span class='ai-empty'>Nobody here</span>"
        crowd = " crowd" if len(people) > 3 else ""  # 4+ people: smaller faces, four to a row, so all fit
        st.markdown(
            f"<div class='ai-room-head'><span class='ai-room-name'>{ROOM_ICON.get(room, '')} {esc(room)}</span>{seat_tag}{here}</div>"
            f"<div class='ai-people{crowd}'>{faces}</div>{talks}", unsafe_allow_html=True)
        if not moment or past:
            return
        if mine and moment["playing"] and not moment["watching"]:
            st.markdown("<div class='ai-nav-here'>📍 You are here</div>", unsafe_allow_html=True)
        if moment["watching"]:  # on the jury: choose the room you watch this hour
            if st.button(f"Watch the {room}", key=f"watch_{key}", width="stretch",
                         type="primary" if mine else "secondary", help=show_words.TIPS["jury_box"]):
                submit(room)


def turn_pill(kind, text):
    """Whose move it is, at a glance: "mine" (your turn), "others" (contestants are taking turns),
    "reply" (someone is replying to you)."""
    icon = {"mine": "▶", "others": "⏳", "reply": "💬", "done": "✓"}[kind]
    return f"<span class='ai-pill {kind}'>{icon} {esc(text)}</span>"


def round_rules_board(moment):
    """ISLAND TIME · ROUND RULES: always on screen during Island Time, under the map: the two steps of
    every hour and what each action costs, so the Rules dialog is never needed mid-game. (What you have
    left is in the strip at the top.)"""
    state = moment["state"]
    settings = state.get("settings") or {}
    hours, seats = settings.get("beats", 4), settings.get("fire_pit_seats")
    with st.container(key="panel_allowance"):
        head = (f"<div class='ai-rules-head'><span class='ai-rules-title'>Island Time · Round rules</span>"
                f"<span class='ai-legend'>{hours} hours · noon to {show_words.hour_text(12 + hours)}</span></div>")
        if not moment["playing"]:
            st.markdown(head + f"<div class='ai-legend' style='margin-top:4px'>{esc(show_words.TIPS['jury_box'])}</div>",
                        unsafe_allow_html=True)
            return
        # The rules only (what you have left is in the strip at the top): two steps, short aligned rows
        def rows(items):
            return "".join(f"<div class='ai-rrow'><span>{esc(name)}</span><em>{esc(cost)}</em></div>" for name, cost in items)
        turn = rows([("🪑 Stay", "no allowance"), ("👣 Move", "1 move"), ("💬 Private chat", "1 invitation")])
        talk = rows([("✉️ Messages", "up to 2/hour"),
                     ("🔥 Fire Pit", f"public{f', {seats} seats' if seats else ''}"),
                     ("🔒 Private chat", "1 hr or less")])
        steps = ("<div class='ai-rules-cols'>"
                 f"<div class='ai-rules-col'><b>1 · Take your turn</b><div class='ai-rules-intro'>One turn each hour.</div>{turn}</div>"
                 f"<div class='ai-rules-col'><b>2 · Socialize</b><div class='ai-rules-intro'>After everyone's turn.</div>{talk}</div>"
                 "</div><div class='ai-rules-foot'>Messages reset hourly; moves and invitations, each round.</div>")
        st.markdown(head + steps, unsafe_allow_html=True)


def room_scene_html(moment, height=150):
    """Your room, zoomed in: its backdrop, everyone in it (your partner marked), and a bubble over
    whoever spoke last, but only for a line you've already heard, said here."""
    state = moment["state"]
    room = moment["room"]
    people = list(state["rooms"].get(room, [])) if room else []
    partner = my_partner()
    last = [text for _, text, meta in this_hour_here(room)
            if meta and meta.get("kind") == "line"] if room else []  # said here, this hour, already shown
    speaker, words = None, ""
    if last:
        who, sep, said = last[-1].partition(": ")
        key = speaker_key(who.strip()) if sep else None
        if key in people:
            speaker, words = key, said
    ordered = [p for p in people if p != HUMAN_NAME] + ([HUMAN_NAME] if HUMAN_NAME in people else [])
    cast = [(bubble_face(p), "You" if p == HUMAN_NAME else name_of(p),
             "Your partner" if p == partner else "", p == speaker) for p in ordered]
    say = None
    if speaker:
        side = "left" if ordered.index(speaker) < len(ordered) / 2 else "right"
        say = ("You" if speaker == HUMAN_NAME else name_of(speaker), words, side)
    return scenes.scene_html(room or "Fire Pit", cast, say=say, height=height)


def talked_this_hour(state):
    """Whether you were in a conversation this hour (it may have finished while others go on)."""
    return any(row.get("round") == state.get("round") and row.get("clock") == state.get("clock")
               and HUMAN_NAME in (row.get("listeners") or []) and row.get("scope") != "jury"
               for row in state.get("dialogue_log") or [])


def hour_note(moment):
    """One line saying where you stand this hour, outside your turn (invitations, waiting, talking)."""
    state = moment["state"]
    if not moment["playing"] or moment["my_turn"] or moment["answering"]:
        return ""
    private, stage = moment["private"], moment["stage"]
    if private and private.get("status") == "pending":
        inviter, invitee = private["people"]
        if invitee == HUMAN_NAME:
            if stage == "actions" and HUMAN_NAME not in state["_island"]["actions"]:
                return f"📨 {name_of(inviter)} invited you to a private chat. You'll choose what to do on your turn."
            if HUMAN_NAME not in private.get("accepted", []):
                return f"📨 {name_of(inviter)} invited you to a private chat: you'll answer when the talking starts."
            return f"📨 You'll talk with {name_of(inviter)} once everyone has taken their turn."
        return f"📨 You invited {name_of(invitee)}. If they say yes, you talk once everyone has taken their turn."
    if stage in ("answers", "lines"):
        if talked_this_hour(state):
            return "💬 Your conversation is over for this hour; the others are still talking."
        return "💬 The conversations are happening. You're not in one this hour."
    if stage == "actions" and HUMAN_NAME in state["_island"]["actions"]:
        return "✓ You've taken your turn this hour. The talking starts once everyone has."
    return ""


def room_view(moment):
    """Left side of Island Time when you're not in a conversation: the room you're in, what you've
    heard this hour, and (on your turn) the Your Turn box."""
    state = moment["state"]
    room = moment["room"]
    others = [name_of(p) for p in state["rooms"].get(room, []) if p != HUMAN_NAME] if room else []
    if not moment["playing"]:
        listed = (others[0] if len(others) == 1 else ", ".join(others[:-1]) + " and " + others[-1]) if others else "nobody"
        who = f"Watching from the jury box: {listed} {'is' if len(others) == 1 else 'are'} here."
    elif len(others) > 3:  # a crowd: the picture names them all
        who = f"You're here with {len(others)} others."
    elif others:
        who = "You're here with " + (others[0] if len(others) == 1 else ", ".join(others[:-1]) + " and " + others[-1]) + "."
    else:
        who = "You're alone here. Someone may turn up, or you can move."
    privacy = ("Public: everyone sitting here talks together and hears everything." if room == "Fire Pit"
               else "You hear what's said in this room, never other people's private chats.")
    # Your turn: Caesar's helping hand takes the "who's here" line (his tip says who's here and what
    # you could do). THE ISLAND'S READ sits under the picture whenever someone's here with you
    help_tip = helping_hand_html() if moment["my_turn"] else ""
    read = read_on_you_html() if moment["playing"] else ""
    with st.container(key="panel_room"):
        st.markdown(f"<div class='ai-room-head'><span class='ai-h' style='margin:0;font-size:1.3rem'>"
                    f"{ROOM_ICON.get(room, '')} The {esc(room or 'island')}</span>"
                    f"<span class='ai-here'>{'WATCHING' if not moment['playing'] else 'YOU ARE HERE'}</span></div>"
                    + (help_tip or f"<div class='ai-feed-sub'>{esc(who)} {esc(privacy)}</div>")
                    + room_scene_html(moment, height=128) + read, unsafe_allow_html=True)
        note = hour_note(moment)
        if note:
            st.markdown(f"<div class='ai-hour-note'>{esc(note)}</div>", unsafe_allow_html=True)
        with st.container(key="here_head", horizontal=True, vertical_alignment="center"):
            st.markdown("<div class='ai-kicker' style='margin:0'>This hour here</div>", unsafe_allow_html=True)
            if room and st.button("📜 Room history", key="here_history", type="tertiary",
                                  help=f"Everything you've seen and heard at the {room} so far. Free: it doesn't use your turn."):
                room_history_dialog(room)
        here = this_hour_here(room)
        rows = "".join(special_event_html(text) or speech_row(text) for _, text, _ in here)
        st.markdown(f"<div class='ai-scroll' style='max-height:200px'><div>{rows}</div></div>" if rows else
                    "<div class='ai-empty' style='margin:2px 0'>It's quiet here for now.</div>", unsafe_allow_html=True)
        typing_slot(not (moment["my_turn"] or moment["answering"]))  # the "…" of whoever's writing
        next_button()
        if moment["my_turn"]:
            with st.container(key="acts_here"):  # anchored at the bottom of the room panel
                your_turn_box(moment)
        elif moment["answering"]:
            with st.container(key="acts_here"):
                answer_box(moment)


def why_not_chat(moment):
    """Why there's no private chat to start right now ("" when there is one)."""
    state, options, room = moment["state"], moment["options"], moment["room"]
    if options.get("start_with"):
        return ""
    return ("" if room == "Fire Pit" else  # (the heading says the Fire Pit is public)
            "No invitations left this round." if state["convos_left"][HUMAN_NAME] <= 0 else
            "Nobody here is free for a private chat.")


def why_not_move(moment):
    """Why some or all moves aren't on offer ("" when nothing's missing)."""
    state, options, room = moment["state"], moment["options"], moment["room"]
    if not options.get("move_to"):
        return "No moves left this round."
    if room != "Fire Pit" and "Fire Pit" not in options["move_to"]:
        return f"The Fire Pit is full ({seats_text(state, 'Fire Pit')})."
    return ""


def action_button(label, action, key, help_text, primary=False):
    if st.button(label, key=key, width="stretch", help=help_text, type="primary" if primary else "secondary"):
        submit(action)


def your_turn_box(moment):
    """YOUR TURN: every turn-using choice in one box, in two groups by where you'll be:
    STAY IN THIS ROOM (stay, or start a private chat with someone free here) and MOVE TO ANOTHER ROOM.
    Invited before your turn? Stay with them, leave & stay, or leave & invite someone else; then
    LEAVE & MOVE TO ANOTHER ROOM. Costs are in each group's heading; what isn't possible gets a reason."""
    state, options = moment["state"], moment["options"]
    inviter = options.get("invited_by")
    moves, chats = state["moves_left"][HUMAN_NAME], state["convos_left"][HUMAN_NAME]
    title = (f"▶ Your turn · {name_of(inviter)} invited you to chat" if inviter
             else f"▶ Your turn · pick one action")
    st.markdown(f"<div class='ai-turnbox-title'>{esc(title)}</div>", unsafe_allow_html=True)
    targets, rooms = options.get("start_with", []), options.get("move_to", [])
    invites_left = f"1 invitation ({chats} left)"

    def chat_buttons(row, word):
        for target in targets:
            if len(targets) > 4:  # a crowd: names only (the heading says what they do)
                label = name_of(target)
            elif len(targets) > (1 if inviter else 2):
                label = f"💬 {word} {name_of(target)}" if inviter else f"💬 {name_of(target)}"
            else:
                label = f"💬 {'Leave & invite' if inviter else 'Chat with'} {name_of(target)}"
            row.append((label, {"kind": "start", "target": target}, f"talk_{target}",
                        f"{'Leave & invite' if inviter else 'Invite'} {name_of(target)}. "
                        + show_words.ISLAND_ACTIONS["chat"]["detail"], False))

    def group(head, buttons, note=""):
        # the group's name, what its actions cost, and (when something's missing) why, on one line
        parts = [p for p in (head[1], note) if p]
        st.markdown(f"<div class='ai-turnbox-head'><b class='ai-group'>{esc(head[0])}</b>"
                    + "".join(f" · {esc(p)}" for p in parts) + "</div>", unsafe_allow_html=True)
        if buttons:
            for column, (label, action, key, help_text, primary) in zip(st.columns(max(3, len(buttons))), buttons):
                with column:
                    action_button(label, action, key, help_text, primary)

    stay = []
    if inviter:
        stay.append((f"💬 Stay with {name_of(inviter)}", {"kind": "stay"}, "act_stay",
                     f"Stay in the conversation with {name_of(inviter)}: you talk once everyone has taken their turn.", True))
        stay.append(("🪑 Leave & stay", {"kind": "stay", "leave": True}, "act_leave",
                     show_words.ISLAND_ACTIONS["leave"]["detail"], False))
        cost = "staying: no allowance used" + (f" · leave & invite: {invites_left}" if targets else "")
        if len(stay) + len(targets) > 6:  # a crowd: the invitations get their own row (short screens drop the picture)
            st.markdown("<div class='ai-rows3'></div>", unsafe_allow_html=True)
            group(("Stay in this room", cost), stay)
            more = []
            chat_buttons(more, "Invite")
            for column, (label, action, key, help_text, primary) in zip(st.columns(max(3, len(more))), more):
                with column:
                    action_button(label, action, key, help_text, primary)
        else:
            chat_buttons(stay, "Invite")
            group(("Stay in this room", cost), stay)
    else:
        here = "Fire Pit" == moment["room"]
        stay.append(("🪑 Stay", {"kind": "stay"}, "act_stay",
                     show_words.ISLAND_ACTIONS["listen" if here else "stay"]["detail"], False))
        chat_buttons(stay, "")
        cost = ("no allowance used · the public talk starts after everyone's turn" if here
                else "Stay: no allowance used" + (f" · Private chat: {invites_left}" if targets else ""))
        group(("Stay in this room", cost), stay, why_not_chat(moment))
    walks = []
    for room in rooms:
        seats = seats_text(state, room)
        key, _ = ROOM_STYLE[room]
        walks.append((f"{ROOM_ICON.get(room, '')} {room}" + (f" · {seats}" if seats else ""),
                      {"kind": "move", "room": room}, f"walk_{key}",
                      f"{'Leave & walk' if inviter else 'Walk'} to the {room}. " + show_words.ISLAND_ACTIONS["move"]["detail"], False))
    group(("Leave & move to another room" if inviter else "Move to another room", f"1 move ({moves} left)" if rooms else ""),
          walks, why_not_move(moment))


def answer_box(moment):
    """An invitation that arrived after your turn: yes or no, as the talking begins."""
    convo = moment["private"]
    inviter = convo["people"][0] if convo else None
    st.markdown(f"<div class='ai-turnbox-title'>📨 {esc(name_of(inviter))} invited you to a private chat at the "
                f"{esc(convo['room'])}</div><div class='ai-legend'>You've already taken your turn this hour. Saying yes "
                "or no doesn't use a turn or one of your invitations.</div>", unsafe_allow_html=True)
    yes, no = st.columns(2)
    with yes:
        if st.button(f"💬 Join {name_of(inviter)}", key="answer_yes", type="primary", width="stretch"):
            submit(True)
    with no:
        if st.button("Turn it down", key="answer_no", width="stretch",
                     help="Stay where you are. Turning someone down says something too."):
            submit(False)


def show_island_side():
    """Island Time, right side: the map and the Round Rules board. It stays put whatever the left
    side is showing."""
    moment = island_moment()
    # (the final hour shows in the strip at the top: "Time is running out", in its warning colour)
    show_island(moment)
    round_rules_board(moment)
    show_whispers(moment["convo"], draw=False)  # (what's going on elsewhere is on the map)


def show_island_main():
    """Island Time, left side: your room, or the conversation you're in."""
    moment = island_moment()
    if moment["convo"]:
        show_conversation(moment["convo"])
        return
    room_view(moment)


def speaking_order_html(convo):
    """The conversation's speaking order: pass 1 of 2, and who's speaking, done or waiting."""
    order = island.speaking_order(convo)
    slots, index = convo.get("slots") or [], convo.get("slot_index", 0)
    per_pass = len(order["order"]) or 1
    start = (order["pass"] - 1) * per_pass
    chips = ""
    for offset, person in enumerate(order["order"]):
        slot = start + offset
        state_word = "Speaking" if slot == index else ("Done" if slot < index else "Waiting")
        me = " me" if person == HUMAN_NAME else ""
        chips += (f"<span class='ai-order-chip {state_word.lower()}{me}'>{bubble_face(person)}"
                  f"<span>{'You' if person == HUMAN_NAME else esc(name_of(person))}</span><em>{state_word}</em></span>")
    label = ("Speaking pass" if convo.get("kind") == "group" else "Exchange") + f" {order['pass']} of {order['passes']}"
    return f"<div class='ai-order'><span class='ai-order-label'>{label}</span>{chips}</div>"


def revealed_convo_lines(convo):
    """The conversation's lines minus any the feed hasn't revealed yet: Next shows them one at a
    time, so a line the engine already wrote must not appear before its click."""
    lines = list(convo["lines"])
    waiting = [text for kind, text in st.session_state.feed[st.session_state.shown:] if kind == "line"]
    while lines and lines[-1] in waiting:
        waiting.remove(lines.pop())
    return lines


def earlier_fire_pit_html(state):
    """The Fire Pit talk you heard before this hour, every round (nothing resets between rounds),
    under small "Earlier here" headings: from the events' own records, only what you were there for
    (or watched as a juror) and have already been shown."""
    earlier, last = "", None
    now = (state.get("round", 0), state.get("clock", 0))
    for _, kind, text, meta in seen_events():
        if not (meta and meta.get("kind") == "line" and meta.get("room") == "Fire Pit"
                and meta.get("scope") in ("public", "watched") and meta.get("clock") is not None
                and (meta.get("round", 0), meta["clock"]) < now):
            continue
        stamp = (meta.get("round", 0), meta["clock"])
        if stamp != last:
            last = stamp
            earlier += (f"<div class='ai-kicker' style='margin:6px 0 2px'>Earlier here · "
                        f"{'' if stamp[0] == now[0] else f'Round {stamp[0]} · '}{esc(feed_hour_label(stamp[1]))}</div>")
        earlier += line_html(text)
    return earlier


def chat_entries(here, convo, lines):
    """What your chat panel shows, in order: how the chat began ("Bella pulls Hailey aside"), its
    lines, and anything else you saw happen in this room from then on ("Zayn pulls Taylor aside at
    the Hammocks") in its place, so every Next shows something. here: this_hour_here(room) rows."""
    start = next((i for i, (_, _, meta) in enumerate(here) if meta and meta.get("kind") == "notice"
                  and set(meta.get("people") or []) == set(convo["people"])), None)
    if start is None:
        return list(lines)
    notices, said = [], 0
    for _, text, meta in here[start + 1:]:
        if meta and meta.get("kind") == "line" and meta.get("convo") == convo.get("id"):
            said += 1
        elif meta and meta.get("kind") == "notice":
            notices.append((min(said, len(lines)), text))  # after the lines said before it
    entries = [here[start][1]]
    for count in range(len(lines) + 1):
        entries += [text for at, text in notices if at == count]
        if count < len(lines):
            entries.append(lines[count])
    return entries


def show_conversation(convo):
    """A conversation you're in, in the room panel's place: the Fire Pit's public conversation or a
    private chat. Same pattern for both: who hears it, the speaking order, the lines, your messages
    left this hour, and (when it's your turn to speak) Send and Pass, plus End chat in private."""
    state = st.session_state.state
    group = convo.get("kind") == "group"
    others = [p for p in convo["people"] if p != HUMAN_NAME]
    if group:
        title = f"{ROOM_ICON.get('Fire Pit', '')} Public conversation · Fire Pit"
        who = "Everyone sitting at the Fire Pit hears this."
        face = ""
    else:
        other = others[0]
        pron = card_pronouns(name_of(other))
        title = (f"Private chat with {esc(name_of(other))}"
                 + (f" <span class='ai-pron'>({esc(pron)})</span>" if pron else "")
                 + (" <span class='ai-partner-tag'><span class='ai-key-partner'>★</span> Your partner</span>"
                    if other == my_partner() else ""))
        who = f"Only you and {esc(name_of(other))} hear this · {ROOM_ICON.get(convo['room'], '')} {esc(convo['room'])}"
        face = bubble_face(other)
    # how this chat began ("Bella pulls Hailey aside"), once it's been shown, then its lines
    entries = chat_entries(this_hour_here(convo["room"]), convo, revealed_convo_lines(convo))
    body = "".join(line_html(line) for line in entries) or (
        "<div class='ai-empty'>Nobody has said anything yet this hour.</div>")
    if group:  # the Fire Pit carries on, every round (nothing resets): what you heard here before, faded, above
        earlier = earlier_fire_pit_html(state)
        if earlier:  # (heard, so not the replay's "unheard" look: just faded)
            body = (f"<div style='opacity:.7'>{earlier}</div>"
                    "<div class='ai-kicker' style='margin:8px 0 2px'>This hour</div>" + body)
    with st.container(key="panel_chat"):
        st.markdown(
            f"<div class='ai-chat-head'>{face}<div style='flex:1'><div class='ai-h' style='margin:0;font-size:1.15rem'>{title}</div>"
            f"<div class='ai-tip' style='margin:0'>{'🔥' if group else '🔒'} {who}</div></div></div>"
            + speaking_order_html(convo) + read_on_you_html(limit=1)  # one line: the controls stay in view
            + f"<div class='ai-scroll ai-chat'><div>{body}</div></div>", unsafe_allow_html=True)
        typing_slot()  # the "…" bubble of whoever is writing appears here
        with st.container(key="chat_bottom"):  # anchored at the bottom of the panel
            chat_controls(convo, state)


def chat_controls(convo, state):
    left = island.messages_left(state, HUMAN_NAME)
    mine = players_turn() and state["waiting_for"] == "island_line"
    st.markdown(f"<div class='ai-why' style='text-align:left'><b>{left}/2 messages left this hour.</b> "
                + ("" if left else "You've used both: keep listening. ")
                + "Nobody can move until the hour ends.</div>", unsafe_allow_html=True)
    if not mine:
        next_button()  # the next person speaks (their "…" bubble shows while they write)
        return
    example = show_words.INPUT_PLACEHOLDERS["fire_pit" if convo.get("kind") == "group" else "private_chat"]
    with st.form("island_line", clear_on_submit=True, border=False):
        text = st.text_area("Your message", placeholder=example + "  (Ctrl+Enter sends)", height=68,
                            label_visibility="collapsed", key="island_line_draft")  # kept while dialogs open
        if st.form_submit_button("Send", type="primary", width="stretch"):
            if human.is_valid_speech(text):
                submit(text.strip())
            st.warning("Type a message first, or press Pass.")
    buttons = st.columns(2 if convo.get("kind") == "private" else 1)
    with buttons[0]:
        if st.button("Pass", key="line_pass", width="stretch",
                     help="Say nothing this time. Passing doesn't use a message."):
            submit(island.PASS)
    if convo.get("kind") == "private":
        with buttons[1]:
            if st.button("End chat", key="line_end", width="stretch",
                         help="Walk out of this chat now. They'll notice."):
                submit(island.END)


def whisper_items(my_convo):
    state = st.session_state.state
    return [f"{esc(name_of(c['people'][0]))} &amp; {esc(name_of(c['people'][1]))} are talking at the {esc(c['room'])}"
            for c in state["convos"] if c is not my_convo and HUMAN_NAME in state["players"]
            and c.get("kind", "private") == "private" and c.get("status", "active") == "active"]


def show_whispers(my_convo, draw=True):
    state = st.session_state.state
    items = whisper_items(my_convo)
    # Who moved where is already in "What you hear", so it isn't repeated here: this is only what's
    # going on elsewhere right now (conversations you can see but can't hear).
    recent = [m for m in st.session_state.moves if m["round"] == state["round"] and m.get("visible", False)][-6:]
    from contextlib import nullcontext
    with st.container(key="dark_whispers") if draw else nullcontext():
        listed = "".join(f"<li>{item}</li>" for item in items) or "<li>No other conversations right now.</li>"
        if draw:
            st.markdown("<div class='ai-h' style='font-size:1rem;margin:0 0 2px'>Around the island</div>"
                        f"<ul class='ai-whispers'>{listed}</ul>"
                        "<div class='ai-note' style='color:#d9c39b;margin:2px 0 0'>What they say stays secret until the reveal.</div>",
                        unsafe_allow_html=True)
    for move in recent:
        key = move["notice_id"]
        if key not in st.session_state.setdefault("seen_notice_ids", set()):
            st.session_state.seen_notice_ids.add(key)
            st.session_state.setdefault("seen_notice_lines", []).append(move["text"])


# ---------- a chat with your partner: the conversation layout ----------
# The strategy chat and the pre-vote check-in: the chat on the left, Caesar's helping hand on the
# right, and your reply box under both. Same rectangle whether it's your turn or theirs.

CONVO_PHASES = {"partner_chat": ("partner", "partner_line", "Strategy chat"),
                "vote_huddle": ("vote_huddle", "vote_huddle_line", "Pre-vote check-in")}


def my_pair_chat(kind):
    """Your own partner chat of this kind this round (live or just finished), or None."""
    state = st.session_state.state
    current = (state.get("_pair_chat") or {}).get("current")
    if current and HUMAN_NAME in current.get("people", []) and current.get("kind") == kind:
        return current
    return next((c for c in reversed(state.get("pair_chats", []))
                 if c.get("kind") == kind and HUMAN_NAME in c["people"] and c.get("round") == state["round"]), None)


def conversation_now():
    phase = shown_phase()
    if phase not in CONVO_PHASES or HUMAN_NAME not in st.session_state.state.get("players", []):
        return False
    waiting = st.session_state.state.get("waiting_for")
    if players_turn() and waiting not in (CONVO_PHASES[phase][1], "vote_huddle"):
        return False  # some other turn of yours (a notebook, a vote): the usual layout shows it
    return my_pair_chat(CONVO_PHASES[phase][0]) is not None


def replies_left_text(convo):
    """"2 replies left": how many more times YOU speak in this 4-line chat (2 each)."""
    mine = sum(1 for line in convo["lines"] if line.startswith(name_of(HUMAN_NAME) + ": "))
    left = max(0, 2 - mine)
    return "No replies left" if not left else f"{left} repl{'y' if left == 1 else 'ies'} left"


def conversation_stage():
    state = st.session_state.state
    kind, turn_kind, label = CONVO_PHASES[shown_phase()]
    convo = my_pair_chat(kind)
    other = next(p for p in convo["people"] if p != HUMAN_NAME)
    my_turn = players_turn() and state["waiting_for"] == turn_kind
    lines = "".join(line_html(line) for line in revealed_lines(current_phase_start()))
    if my_turn:
        pill = turn_pill("mine", "Your turn to reply")
    elif replies_left_text(convo) == "No replies left" and not (state.get("_pair_chat") or {}).get("current"):
        pill = turn_pill("done", "Chat over")
    else:
        pill = turn_pill("reply", f"{name_of(other)}'s turn")
    head = (f"<div class='ai-chat-head'>{bubble_face(other)}<div style='flex:1'><div class='ai-h' style='margin:0;font-size:1.2rem'>"
            f"Private chat with {esc(name_of(other))} {pill}</div><div class='ai-tip' style='margin:0'>"
            f"Round {state['round']} · {label} · <b>{replies_left_text(convo)}</b> · free: it doesn't use a private chat"
            f"</div></div></div>")
    body = (f"<div class='ai-scroll ai-chat ai-convo'><div>"
            f"{lines or '<div class=ai-empty>Nobody has said anything yet.</div>'}</div></div>")
    topic = "partner_chat" if kind == "partner" else ("partner_huddle_reply" if convo["lines"] else "partner_huddle")
    tip = (show_words.TIPS["partner_chat"] if kind == "partner"
           else show_words.HELPING_HAND_TIPS[topic].format(partner=name_of(other)))

    lounge = scenes.scene_html("lounge", [scene_person(other, "Your partner"), scene_person(HUMAN_NAME)],
                               label="The lounge · private", height=150)

    def chat_panel():
        with st.container(key="panel_convo"):
            st.markdown(head + lounge + body, unsafe_allow_html=True)
            typing_slot()  # your line, then their "…", appear right under the chat

    def coach_panel(buttons):
        with st.container(key="panel_coaching"):
            helping_hand_badge()
            if not buttons:  # (with suggestions to offer, the chat's header already says it's free)
                st.markdown(f"<div class='ai-tip'>{esc(tip)}</div>", unsafe_allow_html=True)
            if buttons:
                st.markdown("<div class='ai-note'>Not sure what to say? Add a prompt to your message:</div>",
                            unsafe_allow_html=True)
                for i, question in enumerate(show_words.PARTNER_COACHING):
                    st.form_submit_button(f"＋ {question}", key=f"coach_{i}", width="stretch",
                                          on_click=add_coaching, args=(turn_kind, question))
                st.markdown("<div class='ai-note'>Suggestions are private and added to your draft. "
                            "Nothing is sent until you press Send.</div>", unsafe_allow_html=True)
            elif not my_turn:
                over = replies_left_text(convo) == "No replies left"
                starting = players_turn() and state["waiting_for"] == "vote_huddle"
                st.markdown("<div class='ai-note'>" + (
                    "A free, private check-in before the vote. You each get two lines." if starting else
                    "That's your chat for now. Press Next to carry on." if over else
                    f"{esc(name_of(other))} is talking. Read along: your reply box opens when it's your turn.")
                    + "</div>", unsafe_allow_html=True)

    with st.container(key="convo_stage"):
        if my_turn:
            # One form holds the chat, the coaching and the reply box: a suggestion submits the form, so
            # what you've typed arrives first and the suggestion is added to it. Ctrl+Enter presses the
            # form's first button on the page, so the reply box comes first in the page and CSS moves it
            # under the chat; otherwise Ctrl+Enter added a suggestion instead of sending.
            with st.form(turn_kind, clear_on_submit=False, border=False):
                reply = st.container(key="panel_reply")  # first in the page (CSS shows it last)
                chat_column, coach_column = st.columns([2.5, 1], gap="medium")
                with reply:
                    box, send = st.columns([6, 1], vertical_alignment="bottom")
                    send.form_submit_button("Send", type="primary", width="stretch", on_click=queue_line, args=(turn_kind,))
                    box.text_area("Your reply", key=turn_kind + "_draft", height=68, label_visibility="collapsed",
                                  placeholder=f"Type your reply to {name_of(other)}…  (Ctrl+Enter sends)")
                with chat_column:
                    chat_panel()
                with coach_column:
                    coach_panel(buttons=kind == "partner")
            if st.session_state.pop("_send_empty", None) == turn_kind:
                st.warning("Please write your reply first.")
            sent = st.session_state.get("_send")
            if sent and sent[0] == turn_kind:
                st.session_state.pop("_send", None)
                submit(sent[1])
        else:
            chat_column, coach_column = st.columns([2.5, 1], gap="medium")
            with chat_column:
                chat_panel()
            with coach_column:
                coach_panel(buttons=False)
            if players_turn() and state["waiting_for"] == "vote_huddle":  # the check-in starts when you say so
                if st.button(f"Talk with {name_of(other)}", type="primary", key="join_vote_huddle", width="stretch"):
                    submit(True)  # part of every round: no skip button
            else:
                next_button()


# ---------- every other turn: one card on the right ----------

def wish_pick(person):
    st.session_state.wish_pick = person


def partner_wish_board():
    """Who's got your back? Pick a partner straight from the casting cards: read someone, choose
    them on their own card, then send one wish. (It used to be the board in one column and a list
    of names in another, so you had to read, remember a name, then find it again.)"""
    state = st.session_state.state
    names = st.session_state.services["names"]
    candidates = [p for p in state["players"] if p != HUMAN_NAME]
    cards = {c["name"]: c for c in casting_board.casting_board(state, names, board_shown()) if c.get("name")}
    picked = st.session_state.get("wish_pick")
    reads = {c.get("read") for c in cards.values() if c.get("name") != names.get(HUMAN_NAME)}
    same_read = len(reads) <= 1  # one read for everyone says nothing about anyone
    board, side = st.columns([3.3, 1.3], gap="medium")
    with board, st.container(key="panel_wish_board"):
        st.markdown("<div class='ai-h' style='margin:0'>Choose your potential partner</div>"
                    "<div class='ai-tip'>Based on your interviews, who would you like to team up with? "
                    "More on everyone on the casting board (<b>Cast</b>, at the top).</div>",
                    unsafe_allow_html=True)
        for row_start in range(0, len(candidates), 3):
            for column, person in zip(st.columns(3), candidates[row_start:row_start + 3]):
                name = names.get(person, person)
                card = cards.get(name, {})
                profile = card.get("profile") or {}
                said = [line.partition(": ")[2] for line in profile.get("interview", []) if line.startswith(name + ": ")]
                summary = card.get("read") if card.get("read") and not same_read else (said[0] if said else "")
                chosen = picked == person
                with column, st.container(key=f"wish_card_{person.replace(' ', '_')}{'_chosen' if chosen else ''}"):
                    st.markdown(
                        f"<div class='ai-wish-head{' chosen' if chosen else ''}'>{bubble_face(person)}<div>"
                        f"<div class='ai-h' style='margin:0;font-size:1.05rem'>{esc(name)}</div>"
                        f"<div class='ai-note'>({esc(card_pronouns(name))})</div></div>"
                        f"{'<span class=ai-check>✓</span>' if chosen else ''}</div>"
                        + (f"<div class='ai-wish-quote'>{esc(summary)}</div>" if summary else ""),
                        unsafe_allow_html=True)
                    if profile.get("interview"):
                        with st.expander("View interview"):
                            st.markdown("".join(line_html(line) for line in profile["interview"]), unsafe_allow_html=True)
                    st.button("✓ Selected" if chosen else "Choose", key=f"wish_{person}", width="stretch",
                              type="primary" if chosen else "secondary", on_click=wish_pick, args=(person,))
    with side, st.container(key="panel_turn"):
        if picked:
            faces = (f"<div class='ai-wish-pair'>{bubble_face(HUMAN_NAME)}<span>♥</span>{bubble_face(picked)}</div>"
                     f"<div class='ai-tip' style='text-align:center'>You'd like to be paired with "
                     f"<b>{esc(names.get(picked, picked))}</b>.</div>")
        else:
            faces = ("<div class='ai-wish-pair'>" + bubble_face(HUMAN_NAME) + "<span>♥</span>"
                     "<div class='ai-tile ai-bub-tile blank ai-q'>?</div></div>"
                     "<div class='ai-tip' style='text-align:center'>No preference yet: Caesar decides.</div>")
        st.markdown(scenes.scene_html("backstage", (), label="Backstage", height=70)
                    + f"<div class='ai-host-line'><b>Caesar:</b> {esc(show_words.HOST_LINES['wish'])}</div>"
                    "<div class='ai-h' style='font-size:1.2rem'>Your wish</div>" + faces, unsafe_allow_html=True)
        st.button("No preference: let Caesar decide" if picked else "✓ No preference: Caesar decides", key="wish_none",
                  width="stretch", type="tertiary", on_click=wish_pick, args=(None,), disabled=not picked)
        if st.button("Send wish to Caesar ▸", key="wish_send", type="primary", width="stretch"):
            st.session_state.pop("wish_pick", None)
            submit(picked)
        st.markdown("<div class='ai-note'>Only Caesar sees your wish. It's a preference, not a guarantee: "
                    "he considers it, but makes the final pairing decision.</div>", unsafe_allow_html=True)


def partner_wish_turn():
    state = st.session_state.state
    candidates = [p for p in state["players"] if p != HUMAN_NAME]
    names = dict(st.session_state.services["names"])
    with st.container(key="panel_partner_wish"):
        card_heading("Before the pairing", "Who would you like as your partner?")
        st.caption("Only Caesar sees your wish until the final reveal. He considers it, but decides the pairs himself.")
        with st.form("partner_wish", border=False):
            choice = st.radio("Your private partner wish", [None] + candidates,
                              format_func=lambda p: "No preference" if p is None else names.get(p, p),
                              key="partner_wish_choice")
            if st.form_submit_button("Send wish to Caesar", type="primary", width="stretch"):
                submit(choice)


def enter_hint(action="send"):
    """The keyboard shortcut, under the text box (Streamlit's own hint covered what you typed)."""
    st.markdown(f"<div class='ai-enter-hint'>Press Ctrl+Enter (⌘+Enter on a Mac) to {action}, or click the button.</div>",
                unsafe_allow_html=True)


def text_turn(kind, kicker, title, button, dark=False):
    tip = show_words.INPUT_TIPS[kind]
    state = st.session_state.state
    question = ((state.get("interview_current_question") or state.get("interview_questions", {}).get(HUMAN_NAME))
                if kind == "intro" else None)
    if question:
        kicker, title, button = "Opening interview", "Caesar has a question for you", "Answer Caesar"
    with st.container(key=f"{'dark' if dark else 'panel'}_turn"):
        if kind == "confess":
            solo_scene("confessional", "● REC · the confessional")
        card_heading(kicker, title, kind)
        if kind == "confess":
            st.markdown("<span class='ai-flag official'>Recorded for the show</span> <span class='ai-note'>"
                        "Kept for the reveal. The other contestants never see it.</span>", unsafe_allow_html=True)
        if question:
            st.markdown(f"**Caesar:** {esc(question)}")
        if kind == "pitch":
            pitch_idea_card(state)
        if kind == "island_line":
            convo = next((c for c in state.get("convos") or [] if HUMAN_NAME in (c.get("people") or [])), None)
            if convo and len(convo.get("people") or []) == 2:
                # lines alternate, so with N lines left you speak ceil(N/2) more times, this one included
                mine_left = (int(convo.get("lines_left") or 1) + 1) // 2
                st.markdown(f"<div class='ai-rule'>{esc(show_words.lines_left_note(mine_left))}</div>",
                            unsafe_allow_html=True)
        with st.form(kind, clear_on_submit=True, border=False):
            text = st.text_area("Your answer" if question else tip["label"],
                                placeholder=tip["example"], height=110)
            enter_hint()
            if st.form_submit_button(button, type="primary", width="stretch"):
                if human.is_valid_speech(text):
                    submit(text.strip())
                st.warning("Say something! You can't skip your turn.")


def pitch_idea_card(state):
    """Before the human writes the pair's one pitch: their AI partner's private suggestion
    (made once by the engine and kept in the state), and who the pitch speaks for."""
    partner = next((p for pair in state.get("pairs") or [] if HUMAN_NAME in pair for p in pair if p != HUMAN_NAME), None)
    idea = state.get("pitch_idea") or {}
    who = name_of(partner) if partner else "your partner"
    if idea.get("text"):
        st.markdown(
            f"<div class='ai-kicker'>{esc(who)} · your partner · private, only you can hear this</div>"
            f"<div class='ai-speech'>\u201c{esc(idea['text'])}\u201d</div>", unsafe_allow_html=True)
    st.markdown(f"<div class='ai-rule'>{esc(show_words.pitch_job(who))}</div>", unsafe_allow_html=True)


def name_turn():
    """Name, fun fact and the three casting picks, on one card (all required)."""
    tip = show_words.INPUT_TIPS["name"]
    with st.container(key="panel_turn"):
        card_heading("Casting", "Who are you?", "name")
        with st.form("name", border=False):  # (your look is on the left, in the backstage mirror)
            name = st.text_input(tip["label"], placeholder=tip["example"], max_chars=human.MAX_NAME_LENGTH)
            pronoun_pick = st.radio("Pronouns", list(agents.PRONOUN_CHOICES), index=None, horizontal=True,
                                    key="player_pronouns")
            fact = screen_extras.fun_fact_input()
            st.markdown(f"<div class='ai-kicker' style='margin-top:10px'>{esc(show_words.INPUT_TIPS['casting']['label'])}</div>"
                        f"{tip_line('casting')}", unsafe_allow_html=True)
            answers = []
            for number, (left, right, _, _) in enumerate(show_words.CASTING_PICKS):
                answers.append(st.radio(f"{left} or {right}?", [left, right], index=None,
                                        horizontal=True, key=f"pick_{number}"))
            if st.form_submit_button("Join the island", type="primary", width="stretch"):
                problems = []
                if not human.is_valid_player_name(name):
                    problems.append(human.name_message(name))
                if not screen_extras.clean_fun_fact(fact):
                    problems.append("Add one fun fact about you.")
                if any(answer is None for answer in answers):
                    problems.append("Pick one side for each of the three questions.")
                if pronoun_pick is None:
                    problems.append("Pick your pronouns.")
                if not problems:
                    st.session_state.state["player_look"] = current_look()
                    save_casting_picks(answers)
                    screen_extras.save_fun_fact(st.session_state.state, fact)
                    # this game's names only; the engine copies them into the prompts under its lock
                    st.session_state.services["names"][HUMAN_NAME] = name.strip()
                    remember_pronouns(agents.PRONOUN_CHOICES[pronoun_pick])
                    submit(name.strip())
                for problem in problems:
                    st.warning(problem)


def remember_pronouns(pronoun):
    """The player's pick, plus every contestant's own, for this game's prompts (game.game_cast)."""
    state, names = st.session_state.state, st.session_state.services["names"]
    state["player_pronouns"] = pronoun
    everyone = {names.get(role, role): agents.NAME_PRONOUNS.get(names.get(role, role), "they")
                for role in state["players"] if role != HUMAN_NAME}
    everyone[names[HUMAN_NAME]] = pronoun
    st.session_state.services["pronouns"] = everyone


LOOK_KEYS = {"hair_color": "look_hair_color", "hair_rainbow": "look_hair_rainbow", "hair_shade": "look_hair_shade",
             "hair": "look_hair", "texture": "look_texture", "skin": "look_skin",
             "face": "look_face", "extra": "look_extra"}


def current_look():
    return pixel_avatars.clean_look({part: st.session_state.get(key) for part, key in LOOK_KEYS.items()})


def surprise_look():
    for part, value in pixel_avatars.random_look().items():
        st.session_state[LOOK_KEYS[part]] = value


def look_picker():
    """Pick your pixel avatar, with a live preview. Outside the form so the preview updates as you click."""
    for part, key in LOOK_KEYS.items():
        st.session_state.setdefault(key, pixel_avatars.DEFAULT_LOOK[part])
    st.markdown("<div class='ai-kicker'>Your look</div>"
                "<div class='ai-tip'>How you'll appear on the island. Change it any time before you join.</div>",
                unsafe_allow_html=True)
    face_col, shuffle_col = st.columns([1, 1], vertical_alignment="center")
    with face_col:
        st.markdown(f"<div class='ai-look-preview'><div class='ai-tile me' style='background:{YOU_COLOR}'>"
                    f"{pixel_avatars.player_svg(current_look())}</div></div>", unsafe_allow_html=True)
    with shuffle_col:
        st.button("Surprise me", key="look_shuffle", on_click=surprise_look, width="stretch")
    st.pills("Hair colour", pixel_avatars.HAIR_COLORS, key="look_hair_color")
    look = current_look()
    if look["hair_color"] == "Rainbow":  # any colour: pick it on a rainbow
        rainbow = "".join(f"<span style='background:{pixel_avatars.hair_hex('Rainbow', 4, name)}'></span>"
                          for name in pixel_avatars.RAINBOW)
        st.markdown(f"<div class='ai-skin-strip'>{rainbow}</div>", unsafe_allow_html=True)
        st.select_slider("Rainbow colour", options=list(pixel_avatars.RAINBOW), key="look_hair_rainbow")
        look = current_look()
    shades = "".join(f"<span style='background:{pixel_avatars.hair_hex(look['hair_color'], shade, look['hair_rainbow'])}'>"
                     "</span>" for shade in range(1, len(pixel_avatars.HAIR_SHADES) + 1))
    st.markdown(f"<div class='ai-skin-strip'>{shades}</div>", unsafe_allow_html=True)
    st.select_slider("Shade", options=list(range(1, len(pixel_avatars.HAIR_SHADES) + 1)), key="look_hair_shade",
                     format_func=lambda shade: pixel_avatars.HAIR_SHADES[shade - 1])
    st.pills("Hair length", pixel_avatars.HAIR_STYLES, key="look_hair")
    st.select_slider("Hair texture", options=pixel_avatars.HAIR_TEXTURES, key="look_texture")
    strip = "".join(f"<span style='background:{tone}'></span>" for tone in pixel_avatars.SKIN_TONES)
    st.markdown(f"<div class='ai-skin-strip'>{strip}</div>", unsafe_allow_html=True)
    st.select_slider("Skin tone", options=list(range(1, len(pixel_avatars.SKIN_TONES) + 1)), key="look_skin")
    st.pills("Face", pixel_avatars.FACES, key="look_face")
    st.pills("Extra", pixel_avatars.EXTRAS, key="look_extra")


def save_casting_picks(answers):
    """Store the picks where the interview can read them:
    state["player_picks"] = ["funny", "a planner", ...] and state["player_bio"] = Caesar's bio line."""
    picks = []
    for answer, (left, right, left_words, right_words) in zip(answers, show_words.CASTING_PICKS):
        if answer == left:
            picks.append(left_words)
        elif answer == right:
            picks.append(right_words)
    state = st.session_state.state
    state["player_picks"] = picks
    state["player_bio"] = agents.player_casting_bio(picks)


def ballot_pick(key, value):
    st.session_state[key] = value


def pair_ballot(pairs, choosable, notes, pick_key, button_word):
    """The pairs as cards with both faces: one to click on each card you can choose, and a plain
    reason on each card you can't (your own pair, an immune pair). Returns the chosen pair or None."""
    picked = st.session_state.get(pick_key)
    if picked not in choosable:
        picked = None
    per_row = 2 if len(pairs) in (2, 4) else 3
    cells = []
    for start in range(0, len(pairs), per_row):
        cells += list(st.columns(per_row))
    for number, pair in enumerate(pairs):
        column = cells[number]
        chosen = picked == number
        status = "chosen" if chosen else ("open" if number in choosable else "closed")
        with column, st.container(key=f"ballot_{status}_{number}"):
            names = " & ".join(name_of(p) for p in pair)
            badge = "<span class='ai-check'>✓</span>" if chosen else ""
            st.markdown(f"<div class='ai-ballot-head'><span class='ai-kicker' style='margin:0'>Pair {number + 1}</span>{badge}</div>"
                        f"<div class='ai-ballot-faces'>{''.join(bubble_face(p) for p in pair)}</div>"
                        f"<div class='ai-ballot-names'>{esc(names)}</div>"
                        + (f"<div class='ai-ballot-note' style='margin-bottom:12px'>{esc(notes[number])}</div>" if number in notes else ""),
                        unsafe_allow_html=True)
            if number in choosable:
                st.button("✓ Selected" if chosen else button_word, key=f"{pick_key}_{number}", width="stretch",
                          type="primary" if chosen else "secondary", on_click=ballot_pick, args=(pick_key, number))
    return picked


def vote_turn():
    state = st.session_state.state
    options = game.eligible_pairs(state, HUMAN_NAME)  # skips your pair and immune pairs
    own = game.find_my_pair(HUMAN_NAME, state["pairs"])
    notes = {p: "🛡 Immune this round: not on the ballot" for p in state.get("immune_pairs", [])}
    if own is not None:
        notes[own] = "Your pair: not on the ballot"
    with st.container(key="panel_turn"):
        card_heading("The vote", "Who should go home?", "vote")
        # nothing is picked until the player picks, so nobody casts a vote by accident
        choice = pair_ballot(state["pairs"], options, notes, "vote_pick", "Select pair")
        if st.button("Cast vote", type="primary", width="stretch", disabled=choice is None,
                     help=None if choice is not None else "Choose a pair first"):
            st.session_state.pop("vote_pick", None)
            submit([choice] if human.RANKED_VOTES else choice)
        if choice is None:
            st.markdown("<div class='ai-note' style='text-align:center'>Select the pair you want to send home, then press Cast vote.</div>",
                        unsafe_allow_html=True)


def jury_turn():
    state = st.session_state.state
    with st.container(key="dark_jury_vote"):
        st.markdown("<div class='ai-crown'>♛</div>", unsafe_allow_html=True)
        card_heading("The jury vote", "Send one more pair home", "jury_vote")
        st.markdown("<div class='ai-tip'>The pair you don't send home wins Agent Island.</div>",
                    unsafe_allow_html=True)
        goes_home = pair_ballot(state["pairs"][:2], [0, 1], {}, "jury_pick", "Select pair")
        if st.button("Cast jury vote", type="primary", width="stretch", disabled=goes_home is None):
            st.session_state.pop("jury_pick", None)
            submit(game.jury_ballot_for(goes_home))  # the engine counts the pair that STAYS (and wins)


TEXT_TURNS = {  # kind -> (kicker, title, button, dark panel?)
    "intro": ("Introductions", "Tell the island who you are", "Introduce myself", False),
    "speak": ("Group talk", "Your turn to talk", "Say it", False),
    "confess": ("Private", "Confessional", "Save confession", True),
    "pitch": ("The final · your pair's pitch", "Make your case!", "Deliver our pitch", False),
    "island_line": ("Island Time", "Your line", "Send", False),
}


def show_turn():
    state = st.session_state.state
    if st.session_state.error and st.session_state.error.startswith("SETUP: "):
        with st.container(key="panel_turn"):
            card_heading("Setup needed", "The AI can't connect yet")
            st.markdown(esc(st.session_state.error[len("SETUP: "):]))
            st.markdown("<div class='ai-tip'>Fix it, stop Streamlit with Ctrl+C, run it again, and start a new game. "
                        "Or start a new game with Simulated replies on (Presenter settings, under the game picker).</div>", unsafe_allow_html=True)
        return
    if st.session_state.error:
        with st.container(key="panel_turn"):
            card_heading("Uh oh", "Something crashed")
            st.caption("Copy this for the group chat:")
            st.code(st.session_state.error)
        return
    if state["blocked_reason"]:
        with st.container(key="panel_turn"):
            card_heading("Paused", "Waiting on the team")
            st.markdown(esc(state["blocked_reason"]))
        return
    if state["phase"] == "finished":
        if not caught_up():
            st.caption("Read the final announcement, then open the reveal.")
            return
        with st.container(key="panel_turn"):
            card_heading("Game over", "That's a wrap!")
            st.markdown(f"<div class='ai-speech'>{esc(show_words.PHASE_INTROS.get('reveal', ''))}</div>",
                        unsafe_allow_html=True)
            st.write("")
            if st.button("Open the reveal", type="primary", key="open_reveal", width="stretch"):
                st.session_state.show_reveal = True
                st.session_state.reveal_view = "verdict"
                st.rerun()
        return

    kind = state["waiting_for"]
    if players_turn() and kind not in ("partner_line", "vote", "name", "notebook"):  # (those screens say it themselves)
        helping_hand_line()
    if not players_turn():
        waiting_card()
    elif kind == "name":
        name_turn()
    elif kind == "partner_wish":
        partner_wish_turn()
    elif kind == "notebook":
        notebook_turn()
    elif kind == "vote_huddle":
        with st.container(key="panel_vote_huddle"):  # a light card, like every other turn (readable text)
            card_heading("Before the vote", "Talk it over with your partner")
            st.caption("A free, private check-in before voting. You each get two lines, and you don't have to agree.")
            if st.button("Talk with my partner", type="primary", key="join_vote_huddle"):
                submit(True)  # part of every round: no skip button
    elif kind == "jury_listen":
        stage = state.get("_pair_chat", {}).get("stage")
        with st.container(key="panel_turn"):
            if stage == "partner":
                card_heading("You're on the jury", "Listen in on a strategy chat?")
                st.caption("Every pair plans the round together before Island Time. Pick one to listen to. "
                           "Nobody knows you're there, and you can't say anything.")
            else:
                card_heading("You're on the jury", "Listen in before the vote?")
                st.caption("Every pair has a private check-in before voting. Pick one to listen to. "
                           "Nobody knows you're there, and you can't say anything.")
            names = st.session_state.services["names"]
            options = list(range(len(state["pairs"]))) + [None]
            choice = st.radio("Pair to listen to", options, key=f"jury_listen_{state['round']}_{stage}",
                              format_func=lambda i: "Don't listen in" if i is None
                              else human.format_pair(state["pairs"][i], names),
                              label_visibility="collapsed")
            if st.button("Listen in" if choice is not None else ("Skip to Island Time" if stage == "partner" else "Skip to the vote"), type="primary",
                         width="stretch", key="jury_listen_go"):
                submit(choice)
    elif kind in ("partner_line", "jury_line", "vote_huddle_line"):
        pair_chat_turn(kind)
    elif kind == "vote":
        vote_turn()
    elif kind == "jury_vote":
        jury_turn()
    elif kind in TEXT_TURNS:
        kicker, title, button, dark = TEXT_TURNS[kind]
        text_turn(kind, kicker, title, button, dark)
    elif kind:
        with st.container(key="panel_turn"):
            card_heading("Hmm", "Unexpected turn")
            st.markdown(f"The engine is waiting for '{esc(kind)}', which this page can't answer yet.")



def waiting_words():
    if st.session_state.state["waiting_for"]:
        return "Your turn is coming up. Click Next to read what happened first."
    return "Click Next to hear what happens next."  # nothing runs until you click, so no "loading" words


def first_impressions():
    """During the interviews, the right side lists who you've met so far with a line from each, so
    the space works for you (it used to say "Watching the show")."""
    state = st.session_state.state
    names = st.session_state.services["names"]
    order = state.get("interview_order") or []
    seen = revealed_lines(current_phase_start())
    logs = state.get("interview_log") or {}
    on_stage = casting_board.interview_on_stage(order, logs, seen) if seen and order else None
    met = order[:order.index(on_stage[0])] if on_stage else []
    now = on_stage[0] if on_stage else None
    notebook = state.get("caesar_notebook") or {}
    # the interview is over (Caesar's reaction, which writes his notebook card, is in its log) and
    # all of it is on your screen: show their impression now, before the show moves on
    if now and now in notebook and on_stage[1] >= len(logs.get(now) or []):
        met, now = met + [now], None
    # Caesar's first impression of each person you've met, straight from his notebook: they're in
    # `met` only once their whole interview, his reaction included, has reached your screen
    reads = {p: casting_board._card_read(notebook.get(p), name_of(p)) for p in met if p in notebook}
    same_read = len(set(reads.values())) <= 1 and len(reads) > 1  # one read for all says nothing
    with st.container(key="panel_turn"):
        card_heading("First impressions", "The cast")
        rows = ""
        # Everyone in interview order, you included: the people you've met with Caesar's whole first
        # impression (it's short: never cut off), whoever is on stage now, and the rest greyed
        # out until their turn (names and faces only: nothing said yet).
        for person in order:
            name = name_of(person)
            you = person == HUMAN_NAME
            label = "You" if you else name
            if person in met:
                status, note = "met", ((reads.get(person) if not same_read else "")
                                       or ("You've been interviewed" if you else "Interviewed"))
            elif person == now:
                status, note = "now", "On stage now"
            else:
                status, note = "next", "Your interview is coming up" if you else "Not interviewed yet"
            rows += (f"<div class='ai-met {status}{' me' if you else ''}'>{bubble_face(person)}<div><b>{esc(label)}</b> "
                     f"<span class='ai-note'>{esc(card_pronouns(name))}</span>"
                     + (f"<div class='ai-met-line'>{esc(note)}</div>" if note else "") + "</div></div>")
        st.markdown(f"<div class='ai-met-list'>{rows}</div>"
                    "<div class='ai-tip' style='margin:6px 0 0'>More on everyone, with Caesar's notes, on the "
                    "casting board: open <b>Cast</b> at the top.</div>", unsafe_allow_html=True)


def waiting_card():
    """What the right side shows while it isn't the player's turn (never "The island is talking")."""
    if shown_phase() == "intro" and not st.session_state.state["waiting_for"]:
        first_impressions()
        return
    with st.container(key="panel_turn"):
        if st.session_state.state["waiting_for"]:
            card_heading("Almost you", "Your turn is next")
        else:
            card_heading("Sit tight", f"You're watching: {FEED_TITLES.get(shown_phase(), 'the show').lower()}")
        st.markdown(f"<div class='ai-tip'>{esc(waiting_words())}</div>", unsafe_allow_html=True)


# ---------- the reveal (end of game) ----------
# Everything here was hidden during play: secret roles, every private 1-on-1 the
# player missed, and how each AI really felt. Data: state["private_log"],
# state["opinions"] / ["opinion_history"], and Bella's state["reveal_data"].
# Words come from show_words.REVEAL_HEADINGS (Julia's).

def role_tagline(role, state=None):
    """First sentence of the personality, turned from 'You are a...' into 'A...'. For a game recorded
    before the neutral role wording, the sentence that game's AI was actually given."""
    text = agents.PERSONALITIES.get(role, "")
    if state is not None and state.get("role_wording", 1) < ROLE_WORDING and role in ROLE_OPENERS_BEFORE_NEUTRAL:
        text = ROLE_OPENERS_BEFORE_NEUTRAL[role]
    first = text.split(". ")[0].strip().rstrip(".")
    for start, article in (("You are an ", "An "), ("You are a ", "A "), ("You are ", "")):
        if first.startswith(start):
            return article + first[len(start):] + "."
    return first + "." if first else ""


def eliminated_round(state):
    """person -> the round their pair was voted out."""
    out = {}
    for row in state.get("round_history", []):
        for person in row.get("eliminated") or []:
            out[person] = row["round"]
    return out


FELT_PHRASES = {"can't stand": "couldn't stand you", "dislikes": "disliked you",
                "neutral": "felt neutral about you", "likes": "liked you", "loves": "loved you"}


def felt_about_you(score):
    """'liked you', 'felt neutral about you', ... from a -5..+5 score."""
    if score is None:
        return "never made up their mind about you"
    return FELT_PHRASES.get(show_words.relationship_word(score), "felt something about you")


def feeling_bar(score):
    """A -5..+5 bar growing left (red) or right (green) from the middle."""
    if score is None:
        return "<span class='ai-note'>no score</span>"
    width = abs(score) * 10  # % of the full bar; 5 = half the bar
    color = "#4f8a3c" if score > 0 else "#b4462b"
    left = 50 if score >= 0 else 50 - width
    return (f"<div class='ai-bar'><div class='ai-bar-mid'></div>"
            f"<div class='ai-bar-fill' style='left:{left}%;width:{width}%;background:{color}'></div></div>")


def everyone(state):
    """Every contestant in the game, still playing or voted out."""
    return list(state["players"]) + [p for p in state.get("eliminated", []) if p not in state["players"]]


DISCOVERY_NOTES = {  # what each discovery is, and where its information comes from
    "fooled": ("Your secret mission", "Who figured out you were the human, and why.",
               "Recorded: each contestant's own official guesses and the reasons they gave."),
    "roles": ("Behind the masks", "Every contestant's hidden personality, and how their game ended.",
              "From the game's settings: the secret role each AI was given."),
    "feelings": ("Behind the relationships", "Where everyone's recorded relationship score with you ended up.",
                 "From the game's relationship scores (−5 to +5), not their own words."),
    "chats": ("Behind closed doors", "The private conversations you weren't part of.",
              "Recorded: exactly what was said."),
    "popularity": ("The numbers", "Who was liked, round by round.",
                   "From the relationship scores each round."),
    "reads": ("Your instincts", "What you wrote in your notebook, next to what was really going on.",
              "Your notebook, compared with the recorded scores."),
    "caesar": ("The host's predictions", "Your calls against Caesar's.",
               "Recorded predictions, checked against what happened."),
    "wishes": ("Before the pairing", "Who asked Caesar for whom, and whose wish he granted.",
               "Recorded: each wish and Caesar's reason."),
    "reasons": ("Behind the host's desk", "Why Caesar made each call, in his own words.",
                "Written by Caesar after the show, using only what he knew when he made each call. "
                "Tie-break reasons are what he said on air."),
    "board": ("The casting board", "Everyone's card as the game ended: status, partner, Caesar's read and profile.", ""),
    "caesar_notes": ("Caesar's notebook", "What Caesar noted about everyone.", ""),
    "player_notes": ("The player's notebook", "What the human wrote after each Island Time.", ""),
}


def reveal_go(view):
    st.session_state.reveal_view = view


def render_reveal(back_label="Back to the game summary", on_back=None, player_name=None):
    """The end: first the verdict (who won, both ways to win), then the discoveries, one at a time,
    with a list of all of them on the left. player_name: set when replaying someone else's game, so
    the screen names them instead of "you"."""
    state = st.session_state.state
    words = show_words.REVEAL_HEADINGS
    winner = tuple(state.get("winner") or ())
    out_round = eliminated_round(state)
    first_pairs = (state.get("round_history") or [{}])[0].get("pairs") or state["pairs"]
    partner = next((p for pair in first_pairs if HUMAN_NAME in pair for p in pair if p != HUMAN_NAME), None)
    reveal = state.get("reveal_data") or {}
    found = [("fooled", words["fooled"], "🕵️"), ("roles", words["roles"], "🎭"),
             ("feelings", words["relationships"], "💞"), ("chats", words["missed_chats"], "🤫"),
             ("popularity", "Popularity", "📈"), ("reads", "Your reads vs. reality", "🔍"),
             ("caesar", words["vs_caesar"], "🎩"), ("wishes", words["wishes"], "💌"),
             ("reasons", words["reasons"], "🎬")]
    if player_name:  # a replay also opens the screens a player had during the game, with nothing held back
        found += [("board", "Casting board", "📋"), ("caesar_notes", "Caesar's notebook", "📓"),
                  ("player_notes", f"{player_name}'s notebook", "✏️")]
    view = st.session_state.get("reveal_view", "verdict")
    keys = [key for key, _, _ in found]

    def leave():
        if on_back:
            on_back()
        else:
            st.session_state.show_reveal = False
        st.session_state.pop("reveal_view", None)

    if view not in keys and view != "wrap":
        # ---- the verdict: who won, both ways to win, then the way in to the secrets ----
        icon, title, _ = show_words.STAGE_BANNERS["verdict"]  # the same strip as every phase (live or replay)
        st.markdown(f"<div class='ai-now ai-stage-verdict'><span class='ai-strip-icon'>{icon}</span><b>{esc(title)}</b>"
                    f"<span class='ai-strip-job'><i>Caesar:</i> {esc(show_words.HOST_LINES['verdict'])}</span></div>",
                    unsafe_allow_html=True)
        with st.container(key="stage_verdict"):
          (middle,) = st.columns(1)
          with middle:
            with st.container(key="reveal_head"):
                st.markdown(finale_html(state, winner, out_round, player_name), unsafe_allow_html=True)
            with st.container(key="panel_reveal_head"):
                if state.get("jury_winner") and tuple(state["jury_winner"]) != winner:
                    st.caption("Jury's choice: " + " & ".join(name_of(p) for p in state["jury_winner"]))
                if player_name:
                    st.caption(f"This is a replay. Wherever the reveal says \"you\", it means {player_name}, the human player.")
                st.markdown("<div class='ai-h' style='text-align:center;margin:2px 0'>The game is over. The secrets aren't.</div>"
                            f"<div class='ai-tip' style='text-align:center'>{len(found)} discoveries from behind the scenes: "
                            "who suspected you, every private chat you missed, where everyone's feelings ended up and more.</div>",
                            unsafe_allow_html=True)
                go, back = st.columns([2, 1])
                go.button("Uncover the island's secrets ▸", key="reveal_open", type="primary", width="stretch",
                          on_click=reveal_go, args=(keys[0],))
                if back.button(back_label, key="end_reveal", width="stretch"):
                    leave()
                    st.rerun()
        return

    # ---- the discoveries: a compact result on top, the list on the left, one discovery at a time ----
    st.markdown(finale_html(state, winner, out_round, player_name, compact=True), unsafe_allow_html=True)
    with st.container(key="stage_reveal"):
        nav, panel = st.columns([1.1, 2.8], gap="medium")
        with nav, st.container(key="panel_reveal_nav"):
            st.markdown("<div class='ai-kicker'>Behind the island</div>", unsafe_allow_html=True)
            for number, (key, title, icon) in enumerate(found):
                st.button(f"{icon} {title}", key=f"reveal_nav_{key}", width="stretch",
                          type="primary" if key == view else "secondary", on_click=reveal_go, args=(key,))
            st.button("🌅 That's a wrap", key="reveal_nav_wrap", width="stretch",
                      type="primary" if view == "wrap" else "secondary", on_click=reveal_go, args=("wrap",))
            if st.button(back_label, key="end_reveal", type="tertiary", width="stretch"):
                leave()
                st.rerun()
        with panel:
            if view == "wrap":
                closing_card(player_name)
                st.button("‹ Back to the verdict", key="reveal_verdict", on_click=reveal_go, args=("verdict",))
                return
            number = keys.index(view)
            title = found[number][1]
            kicker, line, source = DISCOVERY_NOTES[view]
            with st.container(key=f"panel_tab_{view}"):
                st.markdown(f"<div class='ai-kicker'>{esc(kicker)}</div><div class='ai-h' style='font-size:1.5rem'>{esc(title)}</div>"
                            f"<div class='ai-tip' style='margin-bottom:2px'>{esc(line)}</div>"
                            + (f"<div class='ai-source'>{esc(source)}</div>" if source else ""), unsafe_allow_html=True)
                with st.container(key="reveal_body"):
                    discovery_body(view, state, reveal, winner, out_round, partner, player_name)
            back, count, forward = st.columns([1.2, 1, 1.2], vertical_alignment="center")
            back.button("‹ Back to the verdict", key="reveal_verdict", width="stretch", on_click=reveal_go, args=("verdict",))
            count.markdown(f"<div class='ai-note' style='text-align:center;margin:0;color:#f3e3c3'>Discovery {number + 1} of {len(found)}</div>",
                           unsafe_allow_html=True)
            following = keys[number + 1] if number + 1 < len(keys) else "wrap"
            forward.button("Next discovery ▸" if following != "wrap" else "Wrap up ▸", key="reveal_next",
                           type="primary", width="stretch", on_click=reveal_go, args=(following,))


def reveal_reasons(state):
    """CAESAR'S REASONS: each call he made, then why, in his words (written after the show)."""
    rows = state.get("caesar_reasons") or []
    if not rows:
        st.info(show_words.REVEAL_HEADINGS["reasons_none"])
        return
    titles = show_words.CAESAR_CALLS
    for row in rows:
        when = (f"Round {row['round']} · " if row.get("round") and row.get("moment") in ("immunity", "prediction")
                else "")
        label = when + titles.get(row.get("moment"), "Caesar's call") + (" · said on air" if row.get("on_air") else "")
        st.markdown(f"<div class='ai-reason'><div class='ai-kicker'>{esc(label)}</div>"
                    f"<div class='ai-reason-call'>{esc(row.get('decision', ''))}</div>"
                    f"<div class='ai-reason-why'><i>Caesar:</i> \u201c{esc(row.get('reason', ''))}\u201d</div></div>",
                    unsafe_allow_html=True)


def discovery_body(view, state, reveal, winner, out_round, partner, player_name):
    words = show_words.REVEAL_HEADINGS
    if view == "reasons":
        reveal_reasons(state)
        return
    if view == "fooled":
        reveal_guesses(state)
    elif view == "roles":
        reveal_roles(state, winner, out_round, partner)
    elif view == "feelings":
        reveal_feelings(state)
    elif view == "chats":
        reveal_chats(state)
    elif view == "popularity":
        reveal_popularity(reveal)
    elif view == "reads":
        reveal_reads(reveal.get("reads_vs_reality", []))
    elif view == "caesar":
        reveal_predictions(state, reveal)
    elif view == "wishes":
        rows = reveal.get("partner_wishes") or []
        if not rows:
            st.info(words["wishes_none"])
        else:
            st.dataframe(pd.DataFrame([{
                "Contestant": name_of(row["wisher"]),
                "Wanted": name_of(row["wish"]) if row.get("wish") else "No preference / no valid answer",
                "Outcome": ("Granted" if row.get("granted") else "Not granted") if row.get("wish") else "No wish",
                "Reason": row.get("why") or "—",
            } for row in rows]), hide_index=True, width="stretch")
    elif view == "board":
        show_casting_board(casting_board.EVERYTHING)
    elif view == "caesar_notes":
        show_caesar_notebook(boxed=False, shown=casting_board.EVERYTHING)
    elif view == "player_notes":
        show_player_notebook(empty=f"{player_name} didn't keep a notebook in this game.")


def finale_html(state, winner, out_round, player_name=None, compact=False):
    """The top of the reveal: a big result, confetti when the human won either way, and the two
    ways to win side by side (the jury's vote, and the secret mission of never being named)."""
    import reveal as reveal_rules
    result = reveal_rules.final_outcome(state, HUMAN_NAME)
    jury_won, secret_won, detection, key = result["jury_won"], result["secret_won"], result["detection"], result["key"]
    named = state.get("human_named")
    title, line = show_words.REVEAL_RESULTS[key]
    out = result["out_round"]
    jury_pair = result["jury_pair"]
    winners = " & ".join(name_of(p) for p in jury_pair) or "nobody"
    # who stands under the title: the jury's pair, or the human alone after a secret-only win
    shown_winners = (HUMAN_NAME,) if key == "secret" else jury_pair
    if jury_won:
        island = ("won", "WON", f"The jury picked {winners}.")
    elif out:
        island = ("lost", f"OUT IN ROUND {out}", f"Voted out, then a juror. {winners} took the island.")
    else:
        island = ("lost", "RUNNER-UP", f"Made the final; the jury picked {winners}.")
    if not detection:
        secret = ("", "OFF", "Human detection wasn't on in this game.")
    elif secret_won:
        secret = ("won", "UNDETECTED", "Every confessional and final guess missed the human.")
    elif named:
        secret = ("lost", "SPOTTED", f"Named as the human by {result['named_by']} contestant{'s' if result['named_by'] != 1 else ''}. See who in the reveal.")
    else:
        secret = ("", "UNDECIDED", "A guess never came back usable, so no secret win.")
    confetti = ""
    celebrated = st.session_state.setdefault("celebrated", set())  # confetti once per game, not on every rerun
    game_key = state.get("game_id") or id(state)
    if (jury_won or secret_won) and game_key not in celebrated and not compact:
        celebrated.add(game_key)
        colors = ["#f4c777", "#c15a3c", "#3d7f78", "#f7ead2", "#e58fb0"]
        confetti = "<div class='ai-confetti'>" + "".join(
            f"<i style='left:{(i * 37) % 100}%;background:{colors[i % 5]};animation-duration:{3 + (i % 5) * .7:.1f}s;"
            f"animation-delay:{(i % 7) * .4:.1f}s'></i>" for i in range(28)) + "</div>"
    card = lambda kicker, result: (
        f"<div class='ai-result {result[0]}'><div class='ai-result-kicker'>{kicker}</div>"
        f"<div class='ai-result-big'>{esc(result[1])}</div><div class='ai-result-line'>{esc(result[2])}</div></div>")
    line = line.format(who=player_name or "you", Who=player_name or "You", was="was" if player_name else "were")
    won = " won" if (jury_won or secret_won) else ""
    # The jury's winning pair, always named: on a secret-only win the human stands beside them, marked
    winners_html = (f"<div class='ai-winners'><div class='ai-people'>{''.join(avatar(p) for p in jury_pair)}</div>"
                    f"<div><div class='ai-winners-names'>{esc(winners)}</div><span class='ai-winners-tag'>The winning pair</span></div></div>"
                    if jury_pair else "")
    if key == "secret":
        winners_html += (f"<div class='ai-winners'><div class='ai-people'>{avatar(HUMAN_NAME)}</div>"
                         f"<div><div class='ai-winners-names'>{esc(player_name or name_of(HUMAN_NAME))}</div>"
                         "<span class='ai-winners-tag'>Secret mission winner</span></div></div>")
    kicker = 'Replay of ' + esc(player_name) + chr(39) + 's game' if player_name else 'The final verdict'
    if compact:  # the reveal's header: one line, so the discoveries get the room
        return (f"<div class='ai-finale compact{won}'><div class='ai-finale-bg'>{scenes.backdrop_svg('studio')}</div>"
                f"<div class='ai-finale-row' style='position:relative'><span class='ai-finale-cup'>🏆</span>"
                f"<div style='flex:1;min-width:0'><div class='ai-finale-title'>{esc(title)}</div>"
                f"<div class='ai-finale-line'>{'The island has spoken. ' if not player_name else ''}"
                f"Here's what happened behind {esc(player_name + chr(39) + 's') if player_name else 'your'} back.</div></div>"
                f"<div class='ai-finale-side'>{winners_html}</div></div></div>")
    host = (f"<div class='ai-winners'><div class='ai-people'><div class='ai-host-tile'>{bubble_face('Caesar')}</div></div>"
            "<div><div class='ai-winners-names'>Caesar</div><span class='ai-winners-tag host'>Your host</span></div></div>")
    winners_html = host + winners_html
    return (f"<div class='ai-finale{won}'><div class='ai-finale-bg'>{scenes.backdrop_svg('stage')}</div>{confetti}"
            f"<div style='position:relative;z-index:1;text-align:center'>"
            f"<div class='ai-finale-kicker'>{kicker}</div>"
            f"<div class='ai-finale-title'>{esc(title)}</div>"
            f"<div class='ai-finale-line'>{esc(line)}</div>"
            f"<div class='ai-winners-row'>{winners_html}</div></div>"
            f"<div class='ai-results'>{card('Win #1 · the jury vote', island)}"
            f"{card('Win #2 · the secret mission', secret)}</div></div>")


def wrap_svg():
    """The closing scene: a striped sunset between two pixel palms, over a teal sea."""
    sun = ("<clipPath id='wrap-sun'><circle cx='50' cy='26' r='13'/></clipPath><g clip-path='url(#wrap-sun)'>"
           "<rect x='36' y='12' width='28' height='28' fill='#f4c777'/>"
           + "".join(f"<rect x='36' y='{y}' width='28' height='{h}' fill='#1f4a43'/>" for y, h in ((27, 1), (30, 1.3), (33, 1.6), (36, 2)))
           + "</g>")
    sea = "<rect x='0' y='34' width='100' height='12' fill='#3d7f78'/><rect x='0' y='37' width='100' height='1' fill='#2f6b64'/>"
    palms = ""
    for base, lean in ((14, 1), (86, -1)):
        palms += "".join(f"<rect x='{base + lean * (i // 4)}' y='{44 - i * 2}' width='2' height='2' fill='#142a25'/>" for i in range(14))
        top_x, top_y = base + lean * 3, 16
        for dx, rise in ((-1, -0.9), (-1, -0.2), (1, -0.9), (1, -0.2), (0.5, -1.5), (-0.5, -1.5)):
            palms += "".join(f"<rect x='{top_x + dx * k * 1.7:.1f}' y='{top_y + rise * k + 0.2 * k * k:.1f}' width='2' height='2' fill='#142a25'/>"
                             for k in range(1, 7))
    return ("<svg viewBox='0 0 100 46' width='100%' preserveAspectRatio='xMidYMid meet' style='display:block;max-width:440px;margin:0 auto' "
            "xmlns='http://www.w3.org/2000/svg' shape-rendering='crispEdges' aria-hidden='true'>"
            "<rect width='100' height='46' fill='#1f4a43'/>" + sun + sea + palms + "</svg>")


def closing_card(player_name=None):
    """The very end, after the reveal: a sunset, "That's a wrap!", and where to go next."""
    with st.container(key="wrap_card"):
        st.markdown("<div class='ai-wrap'>" + wrap_svg() +
                    "<div class='ai-wrap-text'><div class='ai-finale-kicker'>Until next season…</div>"
                    "<div class='ai-wrap-title'>That's a wrap!</div>"
                    "<div class='ai-finale-line'>Every conversation, alliance and decision shaped a different story. "
                    "No two games are quite the same.</div></div></div>", unsafe_allow_html=True)
        another, home = st.columns(2)
        modes = replay.available()
        current = st.session_state.get("replay_mode")
        others = [m for m in modes if m != current]
        if player_name and others:
            label = f"Watch the {MODE_CHOICES[others[0]][0]} replay"
        else:
            label = "Play a game yourself" if player_name else ("Watch a real AI game" if modes else "Play again")
        if another.button(label, type="primary", width="stretch", key="wrap_another"):
            if player_name and others:
                start_replay(others[0])
            elif player_name:
                leave_replay()
            elif modes:
                st.session_state.pop("state", None)
                start_replay(modes[0])
            else:
                st.session_state.pop("state", None)
                st.session_state.chosen_mode = None
            st.rerun()
        if home.button("Return home", width="stretch", key="wrap_home"):
            if player_name:
                leave_replay()
            else:
                st.session_state.pop("state", None)
                st.session_state.chosen_mode = None
            st.rerun()
        st.markdown("<div class='ai-wrap-credit'>Created by Turanya, Julia &amp; Bella · Rutgers IEEE ML/AI Fellows</div>",
                    unsafe_allow_html=True)


def reveal_roles(state, winner, out_round, partner):
    feelings = {p: state.get("opinions", {}).get(p, {}).get(HUMAN_NAME) for p in everyone(state)}
    people = [p for p in everyone(state) if p != HUMAN_NAME]
    columns = st.columns(2)
    for number, person in enumerate(people):
        if person in winner:
            status = "Winner"
        elif person in out_round:
            status = f"Voted out in round {out_round[person]}"
        else:
            status = "Finalist"
        if person == partner:
            status += " · your partner"
        felt = felt_about_you(feelings.get(person))
        with columns[number % 2]:
            with st.container(key=f"panel_role_{number}"):
                st.markdown(
                    f"<div class='ai-chat-head'>{avatar(person)}<div>"
                    f"<div class='ai-kicker' style='margin:0'>{esc(status)}</div>"
                    f"<div class='ai-h' style='margin:0'>{esc(name_of(person))} was the {esc(person)}</div></div></div>"
                    f"<div style='font-size:.85rem;margin-bottom:6px'>{esc(role_tagline(person, state))}</div>"
                    f"<div class='ai-tip' style='margin:0'>By the end, {esc(name_of(person))} {esc(felt)}.</div>",
                    unsafe_allow_html=True)


def reveal_feelings(state):
    opinions = state.get("opinions", {})
    people = [p for p in everyone(state) if p != HUMAN_NAME and p in opinions]
    st.markdown("<div class='ai-h' style='font-size:1.1rem'>How everyone felt about you</div>"
                "<div class='ai-tip'>From can't stand to loves, at the end of the game.</div>",
                unsafe_allow_html=True)
    rows = []
    for person in sorted(people, key=lambda p: -(opinions[p].get(HUMAN_NAME) or 0)):
        score = opinions[person].get(HUMAN_NAME)
        rows.append(f"<div class='ai-bar-row'><div class='ai-bar-name'>{esc(name_of(person))}</div>"
                    f"{feeling_bar(score)}<div class='ai-bar-word'>{esc(show_words.relationship_word(score))}</div></div>")
    st.markdown("".join(rows) or "<div class='ai-empty'>No scores were saved.</div>", unsafe_allow_html=True)

    history = state.get("opinion_history", [])
    if history:
        st.write("")
        st.markdown("<div class='ai-h' style='font-size:1.1rem'>Round by round</div>", unsafe_allow_html=True)
        table = pd.DataFrame({
            f"Round {row['round']}": {name_of(p): show_words.relationship_word(row["opinions"].get(p, {}).get(HUMAN_NAME))
                                      for p in people}
            for row in history
        })
        st.dataframe(table, width="stretch")

    with st.expander("Everyone about everyone"):
        table = pd.DataFrame({
            name_of(target): {name_of(p): show_words.relationship_word(opinions[p].get(target)) for p in people}
            for target in everyone(state)
        })
        st.caption("Row = how that contestant felt about each column.")
        st.dataframe(table, width="stretch")


def missed_conversations(state, name_of=lambda role: role):
    """Every conversation the player wasn't there for: private chats, partner chats and check-ins,
    and anything said out loud at the Fire Pit while they were elsewhere (one group per hour)."""
    rows = state.get("private_log", []) + state.get("pair_chats", [])
    missed = [c for c in rows if HUMAN_NAME not in c.get("listeners", c.get("people", []))
              and not c.get("visible_to_player", False)]
    fire_pit = {}
    for row in state.get("dialogue_log") or []:
        if row.get("scope") == "room" and HUMAN_NAME not in (row.get("listeners") or []) and not row.get("watched"):
            fire_pit.setdefault((row.get("round"), row.get("clock")), []).append(row)
    for (round_number, clock), said in fire_pit.items():
        missed.append({"people": list(dict.fromkeys(r["speaker"] for r in said)), "round": round_number,
                       "room": "Fire Pit" + (f", {show_words.hour_text(12 + clock)}" if isinstance(clock, int) else ""),
                       "lines": [f"{name_of(r['speaker'])}: {r['text']}" for r in said]})
    return missed


def reveal_chats(state):
    me = name_of(HUMAN_NAME)
    missed = missed_conversations(state, name_of)
    if not missed:
        st.markdown("<div class='ai-empty'>You were there for every chat on the island.</div>", unsafe_allow_html=True)
        return
    st.markdown(f"<div class='ai-tip'>{len(missed)} conversation{'s' if len(missed) != 1 else ''} "
                f"you weren't there for, private chats and the Fire Pit. "
                f"Ones that mention you are open and marked.</div>", unsafe_allow_html=True)
    for convo in missed:
        people = convo["people"]
        b = people[-1]
        about_you = any(me.lower() in line.lower() for line in convo["lines"])
        mark = " · mentions you" if about_you else ""
        where = convo.get("room") or {"partner": "Partner strategy", "vote_huddle": "Pre-vote check-in",
                                      "jury_pair": "Jury talk", "jury_debate": "Jury debate"}.get(convo.get("kind"), "Private chat")
        with st.expander(f"Round {convo.get('round', '?')} · {where} · " + " & ".join(name_of(p) for p in people) + mark,
                         expanded=about_you):
            bubbles = []
            for line in convo["lines"]:
                speaker, _, said = line.partition(": ")
                side = " mine" if speaker == name_of(b) else ""
                text = esc(said).replace(esc(me), f"<b>{esc(me)}</b>")
                bubbles.append(f"<div class='ai-msg{side}'><b>{esc(speaker)}:</b> {text}</div>")
            st.markdown(f"<div class='ai-chat' style='max-height:none'>{''.join(bubbles)}</div>",
                        unsafe_allow_html=True)


def reveal_popularity(reveal):
    rounds = [r for r in reveal.get("popularity", []) if r.get("available")]
    if not rounds:
        st.markdown("<div class='ai-empty'>No popularity data for this game.</div>", unsafe_allow_html=True)
        return
    st.markdown("<div class='ai-tip'>How much everyone liked each contestant after each round, most liked first.</div>",
                unsafe_allow_html=True)
    columns = st.columns(min(len(rounds), 3))
    for number, row in enumerate(rounds):
        lines = []
        for entry in row["ranking"]:
            you = entry["player"] == HUMAN_NAME
            name = "You" if you else name_of(entry["player"])
            style = "font-weight:700;color:#a5512c" if you else ""
            lines.append(f"<div style='font-size:.88rem;{style}'>{esc(name)}</div>")
        with columns[number % len(columns)]:
            with st.container(key=f"box_pop_{number}"):
                st.markdown(f"<div class='ai-kicker'>Round {row['round']}</div>{''.join(lines)}",
                            unsafe_allow_html=True)


def reveal_reads(rows):
    if not rows:
        st.markdown("<div class='ai-empty'>You didn't save any notebook reads this game.</div>", unsafe_allow_html=True)
        return
    labels = {"trust_most": "You trusted most", "trust_least": "You trusted least",
              "meet_next": "You wanted to meet", "partner_trust": "Your partner"}
    for row in rows:
        if row.get("skipped"):
            st.markdown(f"<div class='ai-note'>Round {row['round']}: notebook skipped.</div>", unsafe_allow_html=True)
            continue
        lines = []
        for item in row["comparisons"]:
            target, felt = item.get("target"), item.get("feeling_toward_player")
            if not target:
                continue
            lines.append(f"<li>{esc(labels.get(item['field'], item['field']))}: <b>{esc(name_of(target))}</b>. "
                         f"They actually {esc(felt_about_you(felt))}.</li>")
        if lines:
            with st.container(key=f"box_reads_{row['round']}"):
                st.markdown(f"<div class='ai-kicker'>Round {row['round']}</div><ul style='margin:0'>{''.join(lines)}</ul>",
                            unsafe_allow_html=True)


def reveal_predictions(state, reveal):
    predictions = reveal.get("predictions", {})

    def score(result):
        if not result or not result.get("assessed"):
            return "No bets"
        return f"{result['correct']} of {result['assessed']}"

    for column, who, key, note in zip(st.columns(2), ("You", "Caesar"), ("player", "caesar"),
                                      ("Your notebook guesses of who'd go home.", "Caesar's secret bets.")):
        with column:
            with st.container(key=f"box_pred_{key}"):
                st.markdown(f"<div class='ai-kicker'>{who}</div><div class='ai-reveal-title' style='font-size:1.6rem'>"
                            f"{esc(score(predictions.get(key)))}</div><div class='ai-tip'>{note}</div>",
                            unsafe_allow_html=True)
    for round_number, ranking in state.get("caesar_rankings", {}).items():
        pairs = ranking.get("pairs", [])
        order = [" & ".join(name_of(p) for p in pairs[i]) for i in ranking.get("ranking", [])
                 if type(i) is int and 0 <= i < len(pairs)]
        if order:
            listed = "".join(f"<li>{esc(names)}</li>" for names in order)
            st.markdown(f"<div class='ai-kicker' style='margin-top:12px'>Caesar's danger ranking, round {esc(round_number)}</div>"
                        f"<ol style='margin:0'>{listed}</ol>", unsafe_allow_html=True)


def reveal_guesses(state):
    if not state.get("features", {}).get("detection"):
        st.markdown("<div class='ai-empty'>Human detection wasn't on in this game.</div>", unsafe_allow_html=True)
        return
    guesses = state.get("human_guesses", [])
    result = state.get("human_named")  # False = nobody named you (secret win), True = named, None = undecided
    st.markdown("<div class='ai-secret-intro'><b>But there's one more secret…</b>"
                "Every AI contestant made official guesses about who the human was: in each round's confessional, "
                "and once more at the very end. Here's who they named, and the reason each one gave.</div>",
                unsafe_allow_html=True)
    st.markdown(f"<div class='ai-speech'>{esc(show_words.secret_win_line(result, name_of(HUMAN_NAME)))}</div>",
                unsafe_allow_html=True)
    named = {g.get("guesser") for g in guesses if g.get("guess") == HUMAN_NAME}
    verdict = {False: "secret_win_yes", True: "secret_win_no"}.get(result, "secret_win_unknown")
    st.markdown(f"<div class='ai-tip' style='margin-top:8px'>{esc(show_words.REVEAL_HEADINGS['named_count'])}: "
                f"<b>{len(named)}</b> · {esc(show_words.REVEAL_HEADINGS['secret_win'])}: "
                f"<b>{esc(show_words.REVEAL_HEADINGS[verdict])}</b></div>", unsafe_allow_html=True)
    cards = []
    names = st.session_state.services["names"]
    slots = {(g.get("round"), g.get("guesser"), g.get("kind")) for g in guesses}
    # a required guess that never came back usable still counts against a secret win: show it as its own state
    missing = [dict(row, guess=None, why="") for row in state.get("required_guesses") or []
               if (row.get("round"), row.get("guesser"), row.get("kind")) not in slots]
    for g in list(guesses) + missing:  # the saved guesses, as recorded: who, their guess, the reason they gave
        guess = g.get("guess")
        valid = guess in names
        hit = guess == HUMAN_NAME
        when = "Final guess" if g.get("kind") == "final" else f"Round {g.get('round')} confessional"
        if hit:
            style, verdict_text = "hit", "🎯 Named the human"
        elif valid:
            style, verdict_text = "miss", f"Suspected {name_of(guess)}"
        else:
            style, verdict_text = "void", "No valid guess recorded"
        why = g.get("why") or ("Their answer didn't name a contestant, so it couldn't be counted." if style == "void" else "")
        cards.append(
            f"<div class='ai-guess {style}'><div class='ai-guess-head'>{avatar(g.get('guesser'))}"
            f"<div><div class='ai-h' style='font-size:1rem;margin:0'>{esc(name_of(g.get('guesser')))}</div>"
            f"<div class='ai-guess-verdict'>{esc(verdict_text)} · {esc(when)}</div></div></div>"
            f"<div class='ai-guess-why'>{esc(why)}</div></div>")
    if cards:
        st.markdown(f"<div class='ai-guesses'>{''.join(cards)}</div>", unsafe_allow_html=True)


def notebook_turn():
    state = st.session_state.state
    choices = state["players"] if HUMAN_NAME in state["players"] else state["cast"]
    choices = [None] + [person for person in choices if person != HUMAN_NAME]
    label = lambda person: name_of(person) if person else "Skip this question"
    with st.container(key="panel_turn"), st.container(key="notebook_box"):
        notebook_form(state, choices, label)


def notebook_form(state, choices, label):
    st.markdown("<div class='ai-h' style='margin:4px 0 0'>Your notebook</div>"
                f"<div class='ai-tip'>{esc(show_words.TIPS['notebook'])}</div>", unsafe_allow_html=True)
    with st.form("notebook", border=False):
        # the questions scroll on their own when the screen is short, so Save and Skip never cover one
        with st.container(key="notebook_questions"):
            trust = st.select_slider("How much do you trust your partner?", options=[1, 2, 3, 4, 5], value=3)
            st.markdown("<div class='ai-scale'><span>1 = not at all</span><span>5 = completely</span></div>",
                        unsafe_allow_html=True)
            most = st.selectbox("Who do you trust most?", choices, format_func=label)
            least = st.selectbox("Who do you trust least?", choices, format_func=label)
            meet = st.selectbox("Who do you want to get to know next?", choices, format_func=label)
            pairs = [None] + [i for i in range(len(state["pairs"])) if i not in state.get("immune_pairs", [])]
            prediction = st.selectbox("Which pair will go home?", pairs,
                                         format_func=lambda i: "Skip prediction" if i is None else f"Pair {i + 1}: " + " & ".join(name_of(p) for p in state["pairs"][i]))
        save_col, skip_col = st.columns(2)
        save = save_col.form_submit_button("Save notebook", type="primary", width="stretch")
        skip = skip_col.form_submit_button("Skip notebook", width="stretch")
        if save:
            submit({"partner_trust": trust, "trust_most": most, "trust_least": least,
                    "meet_next": meet, "prediction": prediction})
        elif skip:
            submit(None)


def pair_chat_turn(kind):
    state = st.session_state.state
    convo = state["_pair_chat"]["current"]
    with st.container(key="panel_turn"):
        pair_chat_body(kind, convo)


def pair_chat_body(kind, convo):
    title = "Pre-vote partner check-in" if kind == "vote_huddle_line" else "Partner strategy" if kind == "partner_line" else "Jury deliberation"
    topic = "partner_huddle" if kind == "vote_huddle_line" else "partner_chat" if kind == "partner_line" else ("spokesperson" if convo["kind"] == "jury_debate" else "deliberation")
    if kind == "vote_huddle_line" and convo["lines"]:  # the partner already spoke (they opened, or replied)
        topic = "partner_huddle_reply"
    tip = show_words.HELPING_HAND_TIPS[topic] if kind == "vote_huddle_line" else show_words.TIPS[topic]
    if kind == "vote_huddle_line":
        tip = tip.format(partner=name_of(next(p for p in convo["people"] if p != HUMAN_NAME)))
    me = name_of(HUMAN_NAME)
    bubbles = []
    for line in convo["lines"]:
        speaker, _, said = line.partition(": ")
        mine = " mine" if speaker == me else ""
        bubbles.append(f"<div class='ai-msg{mine}'><b>{esc(speaker)}:</b> {esc(said)}</div>")
    if kind == "partner_line":  # the chat itself is on the stage; Caesar's coaching sits beside it
        st.markdown(f"<div class='ai-kicker'>Private</div><div class='ai-h'>Your line</div>"
                    f"<div class='ai-tip'>{esc(tip)}</div>", unsafe_allow_html=True)
    else:
        st.markdown(f"<div class='ai-kicker'>Private</div><div class='ai-h'>{title}</div>"
                    f"<div class='ai-tip'>{esc(tip)}</div>"
                    f"<div class='ai-scroll ai-chat'><div>{''.join(bubbles) or '<div class=ai-empty>Start the conversation.</div>'}</div></div>",
                    unsafe_allow_html=True)
    if kind != "partner_line":
        typing_slot()  # this chat is drawn here, so the "…" bubble goes under it
    # every pair chat is 4 lines, alternating, so the player gets 2: say when the next one is the last
    mine_left = 2 if len(convo["lines"]) < 2 else 1
    st.markdown(f"<div class='ai-rule'>{esc(show_words.lines_left_note(mine_left))}</div>", unsafe_allow_html=True)
    composer(kind, coaching=kind == "partner_line")


def queue_line(kind):
    """Send button (a callback): take the draft, clear the box, and leave the line for this run to send."""
    key = kind + "_draft"
    text = str(st.session_state.get(key) or "")
    if human.is_valid_speech(text):
        st.session_state["_send"] = (kind, text.strip())
        st.session_state[key] = ""
    else:
        st.session_state["_send_empty"] = kind


def composer(kind, coaching=False, label="Your reply", button="Send", height=90):
    """The text box for a chat line. Send is the form's first button, so Ctrl+Enter sends.
    Caesar's coaching sits INSIDE the same form: clicking a suggestion submits the form too, so
    whatever you've typed reaches the app first and the suggestion is added after it, never replacing
    it. (Outside the form, a click arrived before your unsent text and wiped it.)"""
    with st.form(kind, clear_on_submit=False, border=False):
        st.text_area(label, key=kind + "_draft", height=height)
        enter_hint()
        st.form_submit_button(button, type="primary", width="stretch", on_click=queue_line, args=(kind,))
        if coaching:
            with st.expander("Not sure what to say? Caesar's coaching"):
                st.markdown(f"<div class='ai-tip'>{esc(show_words.PARTNER_COACHING_INTRO)}</div>"
                            "<div class='ai-note'>Private: a suggestion is added to your message, "
                            "and nothing is sent until you press Send.</div>", unsafe_allow_html=True)
                for i, question in enumerate(show_words.PARTNER_COACHING):
                    st.form_submit_button(question, key=f"coach_{i}", width="stretch",
                                          on_click=add_coaching, args=(kind, question))
    if st.session_state.pop("_send_empty", None) == kind:
        st.warning("Please write your line first.")
    sent = st.session_state.get("_send")
    if sent and sent[0] == kind:
        st.session_state.pop("_send", None)
        submit(sent[1])


def add_coaching(kind, question):
    """Add Caesar's suggestion to what's already in the box, never replacing what you typed."""
    key = kind + "_draft"
    typed = str(st.session_state.get(key) or "").rstrip()
    if question in typed:
        return
    st.session_state[key] = f"{typed} {question}" if typed else question


def coaching_panel(kind):
    """Caesar's coaching: question ideas for the partner chat, under the helping-hand badge."""
    with st.container(key="panel_coaching"):
        helping_hand_badge()
        st.markdown(f"<div class='ai-h' style='font-size:1.05rem'>Caesar's coaching</div>"
                    f"<div class='ai-tip'>{esc(show_words.PARTNER_COACHING_INTRO)}</div>"
                    "<div class='ai-note'>Only you can see this. Click one to add it to your message.</div>", unsafe_allow_html=True)
        for i, question in enumerate(show_words.PARTNER_COACHING):
            # a callback, because the text box above already exists in this run
            st.button(question, key=f"coach_{i}", width="stretch", on_click=add_coaching, args=(kind, question))


# ---------- Caesar's notebook (for the human's eyes only) ----------
# Caesar lets the human look because they're alone against the whole cast. Contestants never
# see it. Entries come only from the public interviews (game.py fills state["caesar_notebook"]).

def same_words(a, b):
    """True when two lines say the same thing (ignoring case, punctuation and filler)."""
    words = lambda text: {w for w in "".join(c.lower() if c.isalnum() else " " for c in str(text)).split()
                          if len(w) > 3}
    a, b = words(a), words(b)
    return bool(a and b) and len(a & b) / min(len(a), len(b)) >= 0.7


def helping_hand_line(repeats=(), boxed=True):
    """Caesar's helping hand: one line of help, readable (dark text on a cream panel) and
    skipped when it only repeats what the card above already says."""
    line = casting_board.helping_hand(st.session_state.state, st.session_state.services["names"])
    if not line or any(same_words(line, other) for other in repeats):
        return
    from contextlib import nullcontext
    with st.container(key="panel_help") if boxed else nullcontext():
        helping_hand_badge()
        st.markdown(f"<div class='ai-tip' style='margin:0'>{esc(line)}</div>", unsafe_allow_html=True)


def helping_hand_badge():
    """The small badge on every bit of help Caesar gives the human: his notebook and his
    partner-chat coaching."""
    st.markdown(
        "<span style='display:inline-flex;align-items:center;gap:5px;font-size:.7rem;font-weight:700;"
        "letter-spacing:.06em;text-transform:uppercase;padding:0;color:#a64f2c;margin:2px 0 6px'>"
        "<svg aria-hidden='true' width='12' height='12' viewBox='0 0 24 24' fill='none' stroke='currentColor' "
        "stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><path d='M18 11V6a2 2 0 0 0-4 0'/>"
        "<path d='M14 10V4a2 2 0 0 0-4 0v2'/><path d='M10 10.5V6a2 2 0 0 0-4 0v8'/>"
        "<path d='M18 8a2 2 0 1 1 4 0v6a8 8 0 0 1-8 8h-2c-2.8 0-4.5-.86-5.99-2.34l-3.6-3.6a2 2 0 0 1 2.83-2.82L7 15'/></svg>"
        f"{esc(show_words.HELPING_HAND)}</span>", unsafe_allow_html=True)


def show_caesar_notebook(boxed=True, shown=None):
    """shown: the lines on screen so far (default), or casting_board.EVERYTHING for a replay."""
    state = st.session_state.state
    notebook = state.get("caesar_notebook") or {}
    if not notebook:
        if not boxed:
            st.caption("Caesar hasn't written anything yet. His cards appear after each interview.")
        return
    interviewing = state.get("phase") == "intro"  # the engine's name for the interview phase
    from contextlib import nullcontext
    with st.container(key="panel_notebook") if boxed else nullcontext():
        with st.expander("Caesar's notebook · for your eyes only", expanded=interviewing) if boxed else nullcontext():
            # Kicker and heading so it never looks like the player's own notebook
            card_heading("From the host's desk", "Caesar's notebook")
            helping_hand_badge()
            if shown is None:  # a live game; a replay is not between him and the viewer
                st.markdown("<div class='ai-tip'>Darling, between us: here's what I'm noticing. "
                            "Don't let them see you looking.</div>", unsafe_allow_html=True)
            # Same pacing as the casting board (Julia's casting_board.py): a card shows once its
            # interview is on screen, and "referenced" once the announcement that used it is.
            import casting_board
            cards = casting_board.notebook_cards(state, st.session_state.services["names"],
                                                revealed_lines() if shown is None else shown)
            if any(c["referenced"] for c in cards):
                st.markdown(f"<div class='ai-tip'>{esc(show_words.TIPS['caesar_notebook_used'])}</div>",
                            unsafe_allow_html=True)
            for entry in cards:  # newest first
                title = "Caesar's read on you" if entry["is_you"] and shown is None else entry["name"]  # never the hidden role
                if entry["referenced"]:
                    title += " · " + show_words.NOTEBOOK_REFERENCED  # the card his latest announcement drew on
                st.markdown(f"**{esc(title)}**")
                if entry["keeping_quiet"]:
                    st.markdown("<div class='ai-note'>Caesar is keeping this one to himself.</div>",
                                unsafe_allow_html=True)
                    continue
                # The quote stays in the saved card (grounding, evaluation); the screen does not need it
                rows = [("What Caesar noticed", entry.get("observation")), ("Possible storyline", entry.get("storyline"))]
                for name, text in rows:
                    if text:
                        st.markdown(f"<div style='font-size:.86rem'><b>{name}:</b> {esc(text)}</div>",
                                    unsafe_allow_html=True)
                if entry.get("aside"):
                    st.markdown(f"<div class='ai-tip'><i>{esc(entry['aside'])}</i></div>", unsafe_allow_html=True)


# ---------- producer view (hidden info, for testing) ----------

def label(role):
    """Show name plus the hidden role, e.g. 'Selena (Villain)'."""
    shown = name_of(role)
    return shown if role == HUMAN_NAME else f"{shown} ({role})"


# ---------- evaluation numbers (producer view) ----------
# Bella's evaluate.py, run on this game and on every saved game in games/.
# Real and simulated games are kept apart: only real games count for the deck.

def pct(value):
    return "—" if value is None else f"{value:.0%}"


def stat_tile(column, number, label, note):
    column.markdown(
        f"<div class='ai-stat'><div class='ai-stat-num'>{esc(number)}</div>"
        f"<div class='ai-stat-label'>{esc(label)}</div><div class='ai-note'>{esc(note)}</div></div>",
        unsafe_allow_html=True)


def saved_reports():
    reports = []
    for path in sorted(Path("games").rglob("*.json")):
        try:
            reports.append(evaluate.evaluate_game(json.loads(path.read_text(encoding="utf-8"))))
        except (OSError, ValueError, TypeError, KeyError):
            continue  # old or partial files are skipped, like evaluate.py does
    return reports


def show_stat_tiles(summary, finished=True):
    detection = dict(summary.get("human_detection", {}))
    if not finished:  # end-of-game numbers would read as 0% mid-game
        detection.update(undetected_win_rate=None, game_completion_rate=None)
    tiles = [
        (pct(summary.get("informative_hit_rate")), "Votes follow feelings",
         f"vs {pct(summary.get('uniform_chance_baseline'))} by chance · {summary.get('informative_votes', 0)} votes"),
        (pct(summary.get("host_accuracy")), "Caesar's predictions",
         f"{summary.get('host_correct', 0)} of {summary.get('host_predictions', 0)} right"),
        (pct(detection.get("detection_rate")), "AIs spotted the human",
         f"{detection.get('valid_guesses', 0)} guesses"),
        (pct(detection.get("undetected_win_rate")), "Human never named",
         "secret wins" if finished else "known at the end"),
        (str(summary.get("privacy_routing_violations", 0)), "Privacy leaks",
         f"{summary.get('privacy_phrase_candidates', 0)} phrases to review"),
        (pct(detection.get("game_completion_rate")), "Games finished" if finished else "Game finished",
         f"{pct(detection.get('invalid_output_rate'))} unusable AI replies"),
    ]
    columns = st.columns(3)
    for number, (value, label, note) in enumerate(tiles):
        stat_tile(columns[number % 3], value, label, note)


def show_evaluation():
    state = st.session_state.state
    st.markdown("<div class='ai-h' style='font-size:1.1rem;margin-top:14px'>Evaluation numbers</div>"
                "<div class='ai-tip'>Code-only checks from evaluate.py. They describe what happened, "
                "not why.</div>", unsafe_allow_html=True)
    this_game, all_games = st.tabs(["This game", "All saved games"])
    with this_game:
        try:
            show_stat_tiles(evaluate.aggregate([evaluate.evaluate_game(state)], include_groups=False),
                            finished=state["phase"] == "finished")
        except (ValueError, TypeError, KeyError):
            st.caption("Numbers appear after the first vote.")
    with all_games:
        reports = saved_reports()
        if not reports:
            st.caption("No saved games yet. Each finished game is saved in the games folder.")
            return
        summary = evaluate.aggregate(reports)
        groups = summary.get("by_ai_mode", {})
        for mode, title in (("real", "Real AI games"), ("fake", "Simulated games")):
            if mode in groups:
                st.markdown(f"<div class='ai-kicker' style='margin-top:8px'>{title} · {groups[mode]['games']} "
                            f"game{'s' if groups[mode]['games'] != 1 else ''}</div>", unsafe_allow_html=True)
                show_stat_tiles(groups[mode])
        st.caption("Only the real AI games count for the deck. Simulated replies are random.")


def show_producer_view():
    state = st.session_state.state
    with st.container(key="panel_producer"):
        card_heading("Producer view · hidden from the player", "Behind the scenes")
        left, right = st.columns(2)
        with left:
            if state.get("convos"):
                st.markdown("**1-on-1s happening now**")
                for convo in state["convos"]:
                    with st.expander(f"{convo['room']}: " + " & ".join(label(p) for p in convo["people"])):
                        for line in convo["lines"] or ["(no lines yet)"]:
                            st.markdown(esc(line))
            if state.get("pairs"):
                st.markdown("**Pairs**")
                for number, (a, b) in enumerate(state["pairs"]):
                    st.markdown(f"- Pair {number + 1}: {label(a)} & {label(b)}")
            total = llm.token_totals()["TOTAL"]
            estimate = " (estimated)" if llm.FAKE_AI else f" ({llm.AI_PROVIDER}: {llm.MODEL})"
            st.markdown(f"**Tokens so far{estimate}:** {total['total']:,} in {total['calls']} calls")
        with right:
            if state.get("opinions"):
                st.markdown("**Relationship scores** (row = how they feel about each column, -5 to +5)")
                table = pd.DataFrame({
                    label(observer): {label(target): score for target, score in row.items()}
                    for observer, row in state["opinions"].items()
                }).T.astype(object).where(lambda t: t.notna(), "—")  # "—", never "None"
                st.dataframe(table, width="stretch")
                history = state.get("opinion_history", [])
                if history and history[-1].get("changes"):
                    with st.expander(f"Score changes in round {history[-1]['round']}"):
                        for change in history[-1]["changes"]:
                            st.markdown(
                                f"{label(change['observer'])} -> {label(change['target'])}: "
                                f"{change['before']:+d} to {change['after']:+d} "
                                f"({change['reason'].replace('_', ' ')})")
        screen_extras.render_producer_extras(state, label)
        show_evaluation()


# ---------- replays: a recorded real game, no API key needed ----------

REPLAY_CSS = """<style>
.ai-replay-scene { font-family: var(--pixel, monospace); color: #a5512c; letter-spacing: 1px;
  margin: 18px 0 8px; font-size: .95rem; text-transform: uppercase; }
.ai-replay-label { font-size: .85rem; font-weight: 800; color: #397a78; margin: 10px 0 4px; }
.ai-replay-banner { background: #25463f; color: #f1c26a; font-weight: 800; padding: 8px 12px;
  border-radius: 6px; margin: 8px 0; letter-spacing: .5px; }
.ai-replay-notice { font-size: .85rem; font-style: italic; color: #7d6446; margin: 2px 0; }
.ai-replay-unheard { opacity: .72; border-left: 3px dashed #a5512c; padding-left: 8px; }
.ai-replay-label.ai-replay-unheard { color: #a5512c; }
.ai-replay-body { max-height: 640px; overflow-y: auto; padding-right: 4px; }
</style>"""


def start_replay(mode):
    for key in ("state", "services"):
        st.session_state.pop(key, None)
    st.session_state.update(replay_mode=mode, replay_view="scenes")
    for key in ("replay_cp", "replay_jump", "replay_unheard"):
        st.session_state.pop(key, None)
    st.rerun()


def leave_replay():
    for key in ("replay_mode", "replay_view", "replay_cp", "replay_jump", "replay_unheard", "state", "services"):
        st.session_state.pop(key, None)
    st.session_state.chosen_mode = None


def replay_item_html(item):
    unheard = " ai-replay-unheard" if item.get("unheard") else ""
    if item["kind"] == "banner":
        return f"<div class='ai-replay-banner'>{esc(item['text'])}</div>"
    if item["kind"] == "label":
        return f"<div class='ai-replay-label{unheard}'>{esc(item['text'])}</div>"
    if item["kind"] == "notice":
        return f"<div class='ai-replay-notice'>{esc(item['text'])}</div>"
    host = " host" if item.get("host") else ""
    return (f"<div class='ai-iv-line{host}{unheard}'><b>{esc(item['speaker'])}</b>"
            f"<span>{esc(item['text'])}</span></div>")


REPLAY_INTRO = ("Explore a real recorded game of Agent Island: AI-written conversations, the human player's "
                "own words and choices, and the game's events, exactly as they happened. Nothing is "
                "regenerated, so there's no AI and no API key involved in watching.")


def replay_names():
    return st.session_state.services["names"]


def replay_entry_html(entry, unheard):
    """One recorded line, in the live feed's style."""
    speaker, text = entry.get("speaker"), str(entry.get("text") or "")
    if speaker == "Game":
        card = special_event_html(f"Game: {text}")
        return card or f"<div class='ai-replay-banner'>{esc(text)}</div>"
    who = name_of(speaker) if speaker in replay_names() else str(speaker)
    return line_html(f"{who}: {text}", dim=unheard)  # the same speech bubbles as the live game


def replay_lines_html(entries, show_unheard):
    """A checkpoint's lines, grouped by conversation like the live screens: the human's own chats
    as chat bubbles, other private chats and Fire Pit talk under a label, public lines as the feed."""
    rows, convo, bubbles = [], None, False
    for _, entry in entries:
        unheard = not replay.heard(entry)
        if unheard and not show_unheard:
            continue
        scope, room = entry.get("scope"), entry.get("room")
        people = tuple(entry.get("participants") or ())
        key = (entry.get("convo_id"), room, people) if scope in ("private", "room", "jury") else None
        if key != convo:
            if bubbles:
                rows.append("</div></div>")
            convo, bubbles = key, False
            if key:
                mine = HUMAN_NAME in people
                if scope == "room":
                    label = f"Group talk at the {room}" if room in island.ALL_ROOM_NAMES else "Group talk"
                elif scope == "jury":
                    label = "Jury room: " + " & ".join(name_of(p) for p in people)
                else:
                    others = [p for p in people if p != HUMAN_NAME]
                    where = (f" · {room}" if room in island.ALL_ROOM_NAMES
                             else " · strategy chat" if room == "partner" else " · check-in" if room == "vote_huddle" else "")
                    label = (f"{name_of(HUMAN_NAME)} with {' & '.join(name_of(p) for p in others)}" if mine
                             else "Private chat: " + " & ".join(name_of(p) for p in people)) + where
                dim = " ai-replay-unheard" if unheard else ""
                note = " (the human never heard this)" if unheard else ""
                rows.append(f"<div class='ai-replay-label{dim}'>{esc(label + note)}</div>")
                if mine and scope == "private":
                    rows.append("<div class='ai-chat' style='min-height:0;max-height:none'><div>")
                    bubbles = True
        rows.append(replay_entry_html(entry, unheard))
    if bubbles:
        rows.append("</div></div>")
    return "".join(rows)


def replay_own_action(notice):
    """What the human did, in the third person (the live notices say "You walk...")."""
    player, people, room = name_of(HUMAN_NAME), notice.get("people") or [], notice.get("room")
    other = name_of(people[1]) if len(people) > 1 else ""
    return {"move": f"{player} walked to the {room}.", "start": f"{player} pulled {other} aside at the {room}.",
            "leave": f"{player} walked away from {other}."}.get(notice.get("kind"), f"{player} at the {room}.")


def replay_empty_note(record, checkpoint, show_unheard):
    """Why a checkpoint has no lines on screen, in words (a quiet hour still happened)."""
    player = name_of(HUMAN_NAME)
    hidden = sum(1 for _, e in checkpoint["entries"] if not replay.heard(e))
    out = replay.out_in_round(record)
    juror = out is not None and checkpoint.get("round") is not None and checkpoint["round"] > out
    if juror:
        text = f"{player} was voted out in round {out} and followed this from the jury box."
    elif checkpoint["kind"] == "hour":
        text = f"Nobody talked where {player} could hear this hour."
    else:
        text = f"{player} heard nothing here."
    if hidden and not show_unheard:
        text += f" {hidden} line{'s were' if hidden != 1 else ' was'} said out of earshot: switch on the hidden conversations to read them."
    return f"<div class='ai-empty'>{esc(text)}</div>"


def replay_pairs_cards(pairs, lines=(), immune=(), out=()):
    cards = ""
    for number, pair in enumerate(pairs):
        mine = " mine" if HUMAN_NAME in pair else ""
        badge = ("<span class='ai-here'>YOUR PAIR</span>" if mine else "") + \
                ("<span class='ai-here' style='background:#f1c26a;color:#2a1a0c'>🛡️ IMMUNE</span>" if number in immune else "") + \
                ("<span class='ai-here' style='background:#8c2f1f'>OUT</span>" if tuple(pair) in out else "")
        line = (f"<div class='ai-pair-line'><b>Caesar:</b> {esc(lines[number])}</div>"
                if number < len(lines) and lines[number] else "")
        cards += (f"<div class='ai-pair{mine}'><div class='ai-room-head'><span class='ai-room-name'>Pair {number + 1}</span>"
                  f"{badge}</div><div class='ai-people'>{''.join(avatar(p) for p in pair)}</div>{line}</div>")
    return f"<div class='ai-pairs'>{cards}</div>"


def replay_people_html(people, empty="Nobody"):
    return f"<div class='ai-people'>{''.join(avatar(p) for p in people) or esc(empty)}</div>"


def replay_partner_card(record):
    partner = replay.partner_of(record)
    if not partner:
        return
    with st.container(key="panel_replay_partner"):
        st.markdown(f"<div class='ai-kicker'>{esc(name_of(HUMAN_NAME))}'s partner</div>"
                    f"<div class='ai-chat-head'>{avatar(partner)}<div class='ai-h' style='margin:0;font-size:1.15rem'>"
                    f"{esc(name_of(partner))}</div></div>", unsafe_allow_html=True)


def replay_casting(record):
    """Left side of the casting checkpoint: every interview, in order, as it was recorded."""
    order = record.get("interview_order") or []
    logs = record.get("interview_log") or {}
    blocks = ""
    for number, person in enumerate(order):
        lines = "".join(speech_row(line) for line in logs.get(person) or [])
        blocks += (f"<div class='ai-interview' style='margin-bottom:14px'><div class='ai-kicker'>Interview {number + 1} of {len(order)}</div>"
                   f"<div class='ai-iv-head'>{avatar(person)}<span class='ai-h' style='margin:0'>{esc(name_of(person))}</span></div>"
                   f"<div class='ai-iv-door'>{lines}</div></div>")
    return blocks


def replay_picks(record):
    """The first screen of a replay: the human's casting card, as they built it."""
    player = name_of(HUMAN_NAME)
    face = pixel_avatars.player_svg(record.get("player_look"), f"{player}'s avatar")
    chips = "".join(f"<span class='ai-chip'>{esc(p)}</span>" for p in record.get("player_picks") or [])
    fact = record.get("player_fun_fact")
    return (f"<div class='ai-castcard'><div class='ai-look-preview'><div class='ai-tile me' style='background:{YOU_COLOR}'>"
            f"{face}</div></div><div><div class='ai-kicker'>Contestant · the hidden human</div>"
            f"<div class='ai-h' style='font-size:1.6rem;margin:0 0 6px'>{esc(player)}</div>"
            + (f"<div class='ai-kicker' style='margin-top:6px'>Casting picks</div><div>{chips}</div>" if chips else "")
            + (f"<div class='ai-kicker' style='margin-top:10px'>Fun fact</div><div class='ai-feed-line'>{esc(fact)}</div>" if fact else "")
            + "</div></div>"
            "<div class='ai-tip' style='margin-top:12px'>Every other contestant is an AI agent with a secret personality. "
            "Nobody is told who the human is.</div>")


def replay_how_to_win(record):
    player = name_of(HUMAN_NAME)
    with st.container(key="panel_turn"):
        st.markdown("<div class='ai-kicker'>Two ways to win</div>"
                    "<div class='ai-h'>What to watch for</div>"
                    f"<div class='ai-feed-line'><b>🏆 The jury vote:</b> {esc(player)} and a partner survive the "
                    "eliminations and win over the jury at the final.</div>"
                    f"<div class='ai-feed-line'><b>🕵️ The secret mission:</b> no contestant ever names {esc(player)} "
                    "as the human, in a confessional or a final guess.</div>"
                    "<div class='ai-tip'>Press Next to start, or open the casting board and notebooks from the top bar.</div>",
                    unsafe_allow_html=True)


def replay_player_card(record, extra=""):
    player = name_of(HUMAN_NAME)
    picks = record.get("player_picks") or []
    facts = []
    if picks:
        facts.append(f"<b>Casting picks:</b> {esc(', '.join(map(str, picks)))}")
    if record.get("player_fun_fact"):
        facts.append(f"<b>Fun fact:</b> {esc(record['player_fun_fact'])}")
    with st.container(key="panel_replay_player"):
        st.markdown(f"<div class='ai-kicker'>The human player</div>"
                    f"<div class='ai-chat-head'>{avatar(HUMAN_NAME)}<div class='ai-h' style='margin:0'>{esc(player)}</div></div>"
                    + "".join(f"<div class='ai-feed-line'>{f}</div>" for f in facts)
                    + "<div class='ai-tip'>Everyone else is an AI agent. Their secret roles stay hidden until the reveal.</div>"
                    + extra,
                    unsafe_allow_html=True)


REPLAY_SCENE = {"picks": "backstage", "casting": "stage", "pairing": "stage", "start": "stage", "strategy": "lounge",
                "notebook": "confessional", "checkin": "lounge", "vote": "ceremony", "pitches": "jury",
                "jury": "jury", "verdict": "stage"}


def replay_scene_html(record, checkpoint):
    """The same scenery as a live game, with the recorded people only (no bubbles: the recorded
    lines are right below, word for word). Island Time has the map instead."""
    kind = REPLAY_SCENE.get(checkpoint["kind"])
    if not kind:
        return ""
    if checkpoint["kind"] == "picks":
        people = [HUMAN_NAME]
    elif checkpoint["kind"] in ("strategy", "checkin"):
        partner = replay.partner_of(record)
        people = [HUMAN_NAME] + ([partner] if partner else [])
    else:
        people = replay.roster_for(record, checkpoint.get("round") or 1)
    cast = ([] if kind in ("backstage", "lounge", "confessional") else [scene_person("Caesar")])
    cast += [scene_person(p) for p in people]
    return scenes.scene_html(kind, cast, height=112, spread=len(cast) > 1 and cast[0][1] == "Caesar")


def replay_hour_side(record, checkpoint):
    """Right side of an Island Time hour: the real island map at the end of that hour, what the
    human saw happen, and what the human did, all from the records."""
    round_number, clock = checkpoint["round"], checkpoint["clock"]
    rooms, unknown, convos = replay.rooms_at(record, round_number, clock)
    roster = replay.roster_for(record, round_number)
    state = st.session_state.state
    state.update(rooms=rooms, convos=convos, players=roster, clock=clock)
    my_room = next((room for room, people in rooms.items() if HUMAN_NAME in people), None)
    player = name_of(HUMAN_NAME)

    notices = [n for n in record.get("action_notices") or []
               if n.get("round") == round_number and n.get("clock") == clock and n.get("kind") in ("move", "start", "leave")]
    seen = [n for n in notices if casting_board.human_can_see(record, n)]
    mine = [n for n in notices if HUMAN_NAME in (n.get("people") or [])[:1]]
    spoke = any(e.get("speaker") == HUMAN_NAME for _, e in checkpoint["entries"])
    # the same order as a live game: the map first, then what the human did
    with st.container(key="panel_island"):
        st.markdown("<div class='ai-room-head'><span class='ai-h' style='margin:0;font-size:1.1rem'>The island</span>"
                    f"<span class='ai-note' style='margin:0'>Where everyone was at the end of {esc(replay.hour_label(clock))}</span></div>",
                    unsafe_allow_html=True)
        in_convo = {person: c for c in convos for person in c["people"]}
        names_list = map_rooms(state)
        for row in (names_list[:2], names_list[2:]):
            for column, room in zip(st.columns(2), row):
                with column:
                    room_card(state, room, room == my_room, [], in_convo)
        if unknown:
            st.caption("Not recorded this round: where " + ", ".join(name_of(p) for p in unknown) + " was.")
    with st.container(key="panel_turn"):
        st.markdown(f"<div class='ai-kicker'>Island Time · {esc(replay.hour_label(clock))}</div>"
                    f"<div class='ai-h'>{esc(player)} this hour</div>", unsafe_allow_html=True)
        if HUMAN_NAME not in roster:
            watched = [e for _, e in checkpoint["entries"] if e.get("watched")]
            if watched:  # recorded with the jury box: the room they chose, every word in it
                did = f"{player} watched the {watched[0].get('room')} from the jury box and heard everything said there."
            elif any(e.get("watched") for e in record.get("dialogue_log") or []):
                did = f"{player} watched from the jury box: every move, and nothing was said in the room {player} chose."
            else:  # recorded before the jury box existed
                did = (f"{player} was on the jury: every move was visible, but no private words. "
                       "(This game was recorded before jurors could watch a room.)")
        elif mine:
            did = " ".join(replay_own_action(n) for n in mine)
        elif spoke:
            did = f"{player} talked" + (f" at the {my_room}." if my_room else ".")
        else:
            did = f"No move or new chat was recorded for {player} this hour."
        st.markdown(f"<div class='ai-feed-line'>{esc(did)}</div>", unsafe_allow_html=True)
        others = [n for n in seen if n not in mine]
        if others:
            st.markdown(f"<div class='ai-kicker' style='margin-top:8px'>What {esc(player)} saw</div>" + "".join(
                f"<div class='ai-feed-line'>{esc(screen_extras.notice_line(n, replay_names(), human=player))}</div>" for n in others),
                unsafe_allow_html=True)



def replay_vote_left(record, checkpoint):
    round_number = checkpoint["round"]
    past = replay.round_record(record, round_number)
    rows = replay.vote_rows(record, round_number)
    text = "Vote totals:\n" + "\n".join(
        f"Pair {i + 1} ({name_of(a)} & {name_of(b)}): {votes} vote{'s' if votes != 1 else ''}"
        for i, ((a, b), votes) in enumerate(rows))
    html_out = totals_html(text) if rows else ""
    immune = past.get("immune_pairs") or []
    for index in immune:
        if index < len(rows):
            a, b = rows[index][0]
            html_out += special_event_html(f"Game: IMMUNITY: {name_of(a)} & {name_of(b)}") or ""
    out = past.get("eliminated") or []
    if out:
        html_out += special_event_html("ELIMINATED: " + " & ".join(name_of(p) for p in out)) or ""
    return html_out


def replay_vote_side(record, checkpoint):
    round_number = checkpoint["round"]
    out_so_far = [p for past in record.get("round_history") or [] if past.get("round", 0) <= round_number
                  for p in past.get("eliminated") or []]
    still = [pair for pair, _ in replay.vote_rows(record, round_number)
             if not set(pair) & set(out_so_far)]
    with st.container(key="panel_replay_left_in"):
        st.markdown(f"<div class='ai-kicker'>Still in the game</div><div class='ai-h'>{2 * len(still)} contestants</div>"
                    + replay_pairs_cards(still), unsafe_allow_html=True)
    with st.container(key="panel_replay_jury"):
        st.markdown(f"<div class='ai-kicker'>The jury</div><div class='ai-h'>{len(out_so_far)} juror{'s' if len(out_so_far) != 1 else ''}</div>"
                    + replay_people_html(out_so_far), unsafe_allow_html=True)


def replay_checkin_side(record, checkpoint):
    round_number = checkpoint["round"]
    past = replay.round_record(record, round_number)
    rows = replay.vote_rows(record, round_number)
    ballot = (past.get("votes") or {}).get(HUMAN_NAME)
    player = name_of(HUMAN_NAME)
    with st.container(key="panel_turn"):
        st.markdown(f"<div class='ai-kicker'>The vote</div><div class='ai-h'>{esc(player)}'s ballot</div>", unsafe_allow_html=True)
        if isinstance(ballot, int) and ballot < len(rows):
            a, b = rows[ballot][0]
            st.markdown(f"<div class='ai-feed-line'>{esc(player)} voted to send home Pair {ballot + 1}: "
                        f"{esc(name_of(a))} &amp; {esc(name_of(b))}.</div>", unsafe_allow_html=True)
        elif HUMAN_NAME not in replay.roster_for(record, round_number):
            st.markdown(f"<div class='ai-feed-line'>{esc(player)} was on the jury, so had no vote this round.</div>",
                        unsafe_allow_html=True)
        else:
            st.markdown(f"<div class='ai-empty'>{esc(player)}'s ballot wasn't recorded.</div>", unsafe_allow_html=True)
        st.caption("The totals are on the next screen.")


def replay_notebook(record, checkpoint):
    entry = next((n for n in record.get("player_notebook") or [] if n.get("round") == checkpoint["round"]), None)
    player = name_of(HUMAN_NAME)
    if not entry:
        return f"<div class='ai-empty'>{esc(player)} didn't fill in a notebook this round.</div>"
    if entry.get("skipped"):
        return f"<div class='ai-empty'>{esc(player)} skipped the notebook this round.</div>"
    answers = entry.get("answers") or {}
    pairs = entry.get("pairs") or [tuple(p) for p in replay.round_record(record, checkpoint["round"]).get("pairs") or []]
    def person(role):
        return name_of(role) if role in replay_names() else "—"
    rows = []
    if answers.get("partner_trust") is not None:
        rows.append(("Trust in partner", f"{answers['partner_trust']} / 5"))
    if answers.get("trust_most"):
        rows.append(("Trusts most", person(answers["trust_most"])))
    if answers.get("trust_least"):
        rows.append(("Trusts least", person(answers["trust_least"])))
    if answers.get("meet_next"):
        rows.append(("Wants to talk to next", person(answers["meet_next"])))
    prediction = answers.get("prediction")
    if isinstance(prediction, int) and prediction < len(pairs):
        a, b = pairs[prediction]
        rows.append(("Thinks this pair goes home", f"{name_of(a)} & {name_of(b)}"))
    body = "".join(f"<div class='ai-feed-line'><b>{esc(label)}:</b> {esc(value)}</div>" for label, value in rows)
    return (f"<div class='ai-event-card'><div class='ai-kicker'>{esc(player)}'s private notebook</div>{body}"
            "<div class='ai-tip'>Only the human sees this. The reveal checks these reads against the relationship scores the game recorded.</div></div>")


def replay_final_side(record, checkpoint):
    finalists = [tuple(p) for p in record.get("pairs") or []]
    jury = [p for past in record.get("round_history") or [] for p in past.get("eliminated") or []]
    with st.container(key="panel_replay_finalists"):
        st.markdown("<div class='ai-kicker'>The finalists</div>" + replay_pairs_cards(finalists), unsafe_allow_html=True)
    with st.container(key="panel_replay_jury"):
        speakers = {row.get("person") for row in record.get("jury_spokespeople") or []}
        note = (" · spokespeople: " + ", ".join(name_of(p) for p in jury if p in speakers)) if speakers & set(jury) else ""
        st.markdown(f"<div class='ai-kicker'>The jury{esc(note)}</div>" + replay_people_html(jury), unsafe_allow_html=True)
    idea = record.get("pitch_idea") or {}
    if checkpoint["kind"] == "pitches" and idea.get("text") and any(HUMAN_NAME in pair for pair in finalists):
        with st.container(key="panel_turn"):
            st.markdown(f"<div class='ai-kicker'>Private, before the pitch</div>"
                        f"<div class='ai-h' style='font-size:1.05rem'>{esc(name_of(idea.get('partner')))}'s pitch idea for {esc(name_of(HUMAN_NAME))}</div>"
                        f"<div class='ai-feed-line'>{esc(idea['text'])}</div>", unsafe_allow_html=True)


def replay_verdict_left(record):
    finalists = [tuple(p) for p in record.get("pairs") or []]
    votes = record.get("jury_votes") or {}
    counts = [sum(1 for v in votes.values() if v == i) for i in range(len(finalists))]
    if not finalists or not votes:
        return ""
    text = "Jury totals:\n" + "\n".join(
        f"{name_of(a)} & {name_of(b)}: {n} vote{'s' if n != 1 else ''} to win" for (a, b), n in zip(finalists, counts))
    out = totals_html(text)
    if len(counts) > 1 and counts.count(max(counts)) > 1:
        out += "<div class='ai-tip'>A tie on the jury, so Caesar made the call.</div>"
    return out


def replay_verdict_side(record):
    player = name_of(HUMAN_NAME)
    with st.container(key="panel_turn"):
        winners = [tuple(p) for p in [record.get("winner") or ()]][0]
        st.markdown("<div class='ai-kicker'>🎉 The end of the game</div>"
                    f"<div class='ai-h'>{esc(' & '.join(name_of(p) for p in winners))} take the island!</div>"
                    f"<div class='ai-people'>{''.join(avatar(p) for p in winners)}</div>"
                    f"<div class='ai-h' style='font-size:1.05rem'>One secret left: did anyone figure out {esc(player)} was the human?</div>"
                    f"<div class='ai-tip'>That's the second win: {esc(player)} also wins alone if nobody names them "
                    "as the human. Every guess, and why, is in the reveal.</div>", unsafe_allow_html=True)
        st.button("See the reveal", type="primary", width="stretch", key="replay_reveal_end",
                  on_click=lambda: st.session_state.update(replay_view="reveal", reveal_view="verdict"))


@st.dialog("Casting board", width="large")
def replay_board_dialog(shown):
    player = st.session_state.services["names"][HUMAN_NAME]
    st.caption(f"As it was at this moment of the game, from {player}'s seat: where it says \"You\", that's {player}.")
    show_casting_board(shown)


@st.dialog("Caesar's notebook", width="large")
def replay_caesar_dialog(shown):
    st.caption("As it was at this moment of the game. In the live game this sat beside the feed.")
    show_caesar_notebook(boxed=False, shown=shown)


@st.dialog("Player's notebook")
def replay_notebook_dialog(player):
    st.caption(f"{player}'s private answers after each Island Time, as far as this moment of the game.")
    show_player_notebook(empty=f"{player} hasn't filled it in yet at this point.")


def replay_go(cp_id):
    st.session_state.replay_cp = cp_id
    st.session_state.replay_jump = cp_id


@st.dialog("Dialogue transcript", width="large")
def replay_transcript_dialog(record):
    unheard = bool(st.session_state.get("replay_unheard"))
    st.caption("As it was at this moment of the game: every line said so far, in order"
               + (", including the hidden conversations." if unheard else ", as the human heard it.")
               + " Who moved where each hour is on that hour's screen.")
    scenes = replay.build_scenes(record, show_unheard=unheard)
    st.markdown(scene_html(scenes) if scenes else "<div class='ai-empty'>Nothing has been said yet.</div>",
                unsafe_allow_html=True)


def show_replay():
    mode = st.session_state.replay_mode
    try:
        record = replay.load(mode)
        checkpoints = replay.build_checkpoints(record)
    except (OSError, ValueError, KeyError, TypeError):
        st.error("This replay file is missing or damaged.")
        if st.button("Back to the start"):
            leave_replay()
            st.rerun()
        return
    names = replay.names(record)
    st.session_state.services = {"names": names}
    st.session_state.state = replay.as_state(record)  # read-only: nothing here runs the engine or calls an AI
    if st.session_state.get("replay_view") == "reveal":
        render_reveal(back_label="Back to the replay",
                      on_back=lambda: st.session_state.update(replay_view="scenes"),
                      player_name=names[HUMAN_NAME])
        return

    st.markdown(REPLAY_CSS, unsafe_allow_html=True)
    ids = [cp["id"] for cp in checkpoints]
    current_id = st.session_state.get("replay_cp")
    if current_id not in ids:
        current_id = ids[0]
        replay_go(current_id)
    position = ids.index(current_id)
    checkpoint = checkpoints[position]
    show_unheard = bool(st.session_state.get("replay_unheard"))
    # An interactive snapshot: the board and both notebooks open as they were at this moment
    shown = replay.snapshot_lines(record, checkpoints, position)
    st.session_state.state.update(
        player_notebook=replay.snapshot_notebook(record, checkpoints, position),
        phase="intro" if checkpoint["kind"] == "casting" else "island_hour")

    # the top bar and phase strip, as in a live game
    bits = [checkpoint["title"]]
    partner = replay.partner_of(record)
    if partner and position >= ids.index("pairing"):  # nobody has a partner before the pairing
        bits.append(f"Partner: {name_of(partner)}")
    with st.container(key="topbar"):
        title, *buttons = st.columns([3.1, 1.3, 1.5, 1.4, 1.3], vertical_alignment="center")
        title.markdown(f"<div class='ai-head'><span class='ai-title'>AGENT ISLAND</span>"
                       f"<span class='ai-phase'>{esc(' · '.join(bits))}</span></div>", unsafe_allow_html=True)  # recorded real AI
        if buttons[0].button("Casting board", key="replay_board", width="stretch"):
            replay_board_dialog(shown)
        if buttons[1].button("Caesar's notebook", key="replay_caesar", width="stretch"):
            replay_caesar_dialog(shown)
        if buttons[2].button(f"{names[HUMAN_NAME]}'s notebook", key="replay_mine", width="stretch"):
            replay_notebook_dialog(names[HUMAN_NAME])
        if buttons[3].button("Transcript", key="replay_transcript", width="stretch"):
            replay_transcript_dialog(replay.snapshot_record(record, checkpoints, position))
    now = replay.TABS.index(checkpoint["tab"])
    tabs = "".join(f"<span class='ai-tab {'now' if i == now else 'done' if i < now else 'next'}'>"
                   f"{'▶ ' if i == now else ''}{esc(label)}</span>" for i, label in enumerate(replay.TABS))
    st.markdown(f"<div class='ai-tabs ai-strip'>{tabs}</div>", unsafe_allow_html=True)

    with st.container(key="panel_replay_head"):  # one compact control bar, so the moment itself gets the room
        # one row, the same height as a live game's strip, so the stage below starts where it always does
        st.markdown(f"<div class='ai-replay-line' title='{esc(REPLAY_INTRO)}'><span class='ai-kicker' style='margin:0'>"
                    f"▶ Recorded {esc(MODE_CHOICES[mode][0])} game · real AI · read-only</span> "
                    f"<span class='ai-note'>{esc(replay.summary(record))} · nothing regenerated</span></div>",
                    unsafe_allow_html=True)
        back, jump, forward, spoil, leave, toggle = st.columns([1, 2.4, 1, 1, 1, 1.7], vertical_alignment="center")
        toggle.toggle("Hidden chats", key="replay_unheard",
                      help="Behind the scenes: private chats and Fire Pit talk the human wasn't there for.")
        back.button("← Previous", key="replay_prev", width="stretch", disabled=position == 0,
                    on_click=replay_go, args=(ids[max(0, position - 1)],))
        jump.selectbox("Jump to", ids, key="replay_jump", label_visibility="collapsed",
                       format_func=lambda i: f"{ids.index(i) + 1}/{len(ids)} · {checkpoints[ids.index(i)]['title']}",
                       on_change=lambda: st.session_state.update(replay_cp=st.session_state.replay_jump))
        forward.button("Next →", key="replay_next", type="primary", width="stretch", disabled=position == len(ids) - 1,
                       on_click=replay_go, args=(ids[min(len(ids) - 1, position + 1)],))
        spoil.button("Reveal ⚠", key="replay_reveal", width="stretch", help="Jump to the reveal: spoilers!",
                     on_click=lambda: st.session_state.update(replay_view="reveal", reveal_view="verdict"))
        if leave.button("Exit replay", key="replay_leave", width="stretch"):
            leave_replay()
            st.rerun()

    kind = checkpoint["kind"]
    lines = replay_lines_html(checkpoint["entries"], show_unheard)
    stage = st.container(key="stage_replay")  # the same game window as a live game
    main_column, side_column = stage.columns([1, 1.12] if checkpoint["kind"] == "hour" else [3, 2], gap="medium")
    with main_column, st.container(key="panel_feed"):
        heading = {"picks": "Meet the human player", "casting": "The interviews", "notebook": "After Island Time",
                   "vote": "The votes are in", "verdict": "And the winners are..."}.get(
            kind, f"What {names[HUMAN_NAME]} heard")
        card_heading(checkpoint["title"], heading)
        last_hour = kind == "hour" and checkpoint["clock"] == int((record.get("settings") or {}).get("beats") or 6) - 1
        hours = int((record.get("settings") or {}).get("beats") or 6)
        st.markdown(stage_banner_html("last_hour" if last_hour else kind, line=REPLAY_STAGE_LINES.get(kind), hour=
                                      checkpoint["clock"] if kind == "hour" else None, hours=hours if kind == "hour" else None),
                    unsafe_allow_html=True)
        st.markdown(replay_scene_html(record, checkpoint), unsafe_allow_html=True)
        if kind == "picks":
            body = replay_picks(record)
        elif kind == "casting":
            body = replay_casting(record)
        elif kind == "pairing":
            pairs = (record.get("round_history") or [{}])[0].get("pairs") or record.get("pairs") or []
            pair_lines = record.get("pairing_lines") or []
            body = ("" if pair_lines else lines) + "<div class='ai-kicker' style='margin:4px 0 8px'>Here are your pairs</div>" \
                + replay_pairs_cards(pairs, pair_lines)
            if pair_lines and record.get("pairing_send_off"):
                body += f"<div class='ai-pair-line' style='margin-top:10px'><b>Caesar:</b> {esc(record['pairing_send_off'])}</div>"
        elif kind == "notebook":
            body = replay_notebook(record, checkpoint)
        elif kind == "vote":
            body = replay_vote_left(record, checkpoint) + lines
        elif kind == "verdict":
            body = replay_verdict_left(record) + lines
        else:
            body = lines
        if not body.strip():
            body = replay_empty_note(record, checkpoint, show_unheard)
        elif kind not in ("picks", "casting", "pairing", "notebook") and not lines and checkpoint["entries"]:
            body += replay_empty_note(record, checkpoint, show_unheard)
        st.markdown(f"<div class='ai-replay-body'>{body}</div>", unsafe_allow_html=True)
    with side_column:
        if kind == "hour":
            replay_hour_side(record, checkpoint)
        elif kind == "picks":
            replay_how_to_win(record)
        elif kind == "casting":
            replay_player_card(record)
        elif kind == "pairing":
            wish = record.get("player_partner_wish")
            granted = replay.partner_of(record) == wish
            replay_player_card(record, (
                f"<div class='ai-feed-line' style='margin-top:8px'><b>Partner wish:</b> {esc(name_of(wish))}"
                f"{' (granted)' if granted else ' (Caesar chose differently)'}</div>"
                "<div class='ai-tip'>Who the agents wished for is in the reveal.</div>") if wish in names else "")
        elif kind == "start":
            past = replay.round_record(record, checkpoint["round"])
            with st.container(key="panel_replay_left_in"):
                st.markdown("<div class='ai-kicker'>This round's pairs</div>" + replay_pairs_cards(
                    [tuple(p) for p in past.get("pairs") or []], immune=past.get("immune_pairs") or []),
                    unsafe_allow_html=True)
        elif kind == "checkin":
            replay_checkin_side(record, checkpoint)
            replay_partner_card(record)
        elif kind == "vote":
            replay_vote_side(record, checkpoint)
        elif kind in ("pitches", "jury"):
            replay_final_side(record, checkpoint)
        elif kind == "verdict":
            replay_verdict_side(record)
        else:
            replay_partner_card(record)


def scene_html(scenes):
    return "".join(f"<div class='ai-replay-scene'>{esc(scene['title'])}</div>"
                   + "".join(replay_item_html(item) for item in scene["items"]) for scene in scenes)


# ---------- page ----------

inject_css()

if st.session_state.get("replay_mode"):  # watching a recorded game: no engine, no sidebar
    show_replay()
    st.stop()

fake = llm.FAKE_AI
if "state" in st.session_state:  # the sidebar only matters once a game is running
    with st.sidebar:
        st.markdown("<div class='ai-h'>Agent Island</div>", unsafe_allow_html=True)
        st.markdown(f"<div class='ai-note'>Playing: {MODE_CHOICES[st.session_state.get('mode', 'quick')][0]}</div>",
                    unsafe_allow_html=True)
        if st.button("New game", type="primary", width="stretch",
                     disabled=bool(st.session_state.get("engine_gate") and st.session_state.engine_gate.locked())):
            new_game_dialog()
        st.divider()
        if st.session_state.get("game_fake"):
            st.markdown("<div class='ai-note'>Simulated replies: no AI</div>", unsafe_allow_html=True)
        with st.expander("Presenter tools"):  # collapsed so players don't wander in
            st.toggle("Producer view (hidden info)", key="producer_view",
                      value=os.environ.get("AGENT_ISLAND_PRODUCER") == "1")
        st.caption("Private conversations are heard only by the two people in them.")
st.session_state.pace = "Click Next"
producer = bool(st.session_state.get("producer_view"))

if "state" in st.session_state:
    drain_engine_events(st.session_state.state)
show_header()

def begin_from_welcome():
    # Presenter settings from the welcome screen (env vars still set the defaults). Kept on this
    # session's game, never written to os.environ, so one visitor can't change another's game.
    st.session_state.game_fake = bool(st.session_state.get("opt_fake", fake)) or preview_mode()
    start_game(chosen_mode(), st.session_state.game_fake, demo_first=bool(st.session_state.get("opt_demo")))
    st.rerun()


if "state" not in st.session_state:
    _, middle, _ = st.columns([0.35, 4, 0.35] if not st.session_state.get("chosen_mode") else [1, 3, 1])
    with middle:
        if not st.session_state.get("chosen_mode"):
            mode_picker()  # step 1: Quick or Standard
        else:  # step 2: How to Play for that game, then Let's play!
            with st.container(key="panel_welcome"):
                how_to_play_card("welcome_page", on_finish=begin_from_welcome, finish_label="Let's play!")
            name = MODE_CHOICES[chosen_mode()][0]
            if st.button(f"← Not {name}? Pick a different game", key="change_mode"):
                st.session_state.chosen_mode = None
                st.rerun()
            st.markdown("<div class='ai-sub' style='margin-top:6px'>The Rules button brings these cards back anytime.</div>",
                        unsafe_allow_html=True)
    st.stop()

state = st.session_state.state
in_island_hour = shown_phase() in ("island_hour", "last_call") and state.get("rooms")
st.session_state.in_island = bool(in_island_hour)

if state["phase"] == "finished" and st.session_state.get("show_reveal"):
    render_reveal()
    st.stop()

show_phase_card()
turn = state["waiting_for"] if players_turn() else None
with st.container(key="stage_island" if in_island_hour else "stage"):  # the game window: columns scroll inside
    if not card_pending() and turn in ("name", "notebook", "vote", "jury_vote"):
        # Building your contestant, the notebook and the ballots: the scene (and what it's for) on the
        # left, the form on the right, filling the same window as every other phase
        scene_column, form_column = st.columns([1, 1.25], gap="medium")
        with scene_column:
            turn_scene_panel(turn)
        with form_column:
            show_turn()
    elif not card_pending() and turn == "partner_wish":
        partner_wish_board()
    elif not card_pending() and conversation_now():
        conversation_stage()
    elif not card_pending():  # the stage: only the current phase
        island_ok = in_island_hour and not st.session_state.error and not state["blocked_reason"]
        main_column, side_column = st.columns([1.6, 1] if island_ok else [3, 2], gap="medium")
        with main_column:
            if island_ok:
                show_island_main()  # your room (or your chat); the map stays on the right
            elif in_island_hour:
                show_feed(height=230)
            elif not (state["waiting_for"] in ("notebook", "vote", "jury_vote") and players_turn()):
                show_feed()
        with side_column:
            if island_ok:
                show_island_side()
            else:
                show_turn()

if producer:
    st.write("")
    show_producer_view()