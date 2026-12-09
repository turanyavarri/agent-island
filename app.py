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
import island_engine
import pixel_avatars
import replay
import show_words
from game import HUMAN_NAME, NO_INPUT


st.set_page_config(page_title="Agent Island", page_icon="🏝️", layout="wide")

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
    "Kitchen": ("kitchen", "#ead3b4"),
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
.block-container {{ padding-top: 2.2rem; max-width: 1280px; }}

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
.ai-title {{ font-family: 'Silkscreen', monospace; font-weight: 700; font-size: 2.3rem; color: #f6e8c6;
  text-shadow: 3px 3px 0 var(--teal-deep); line-height: 1; }}
.ai-sub {{ font-family: 'Space Mono', monospace; color: #e8dcbc; font-size: .9rem; }}
.ai-tabs {{ display: flex; flex-wrap: wrap; gap: 6px; margin-left: auto; }}
.ai-strip {{ margin: 2px 0 12px; }}
[class*="st-key-panel_mode_"] {{ min-height: 230px; }}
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
.ai-iv-door {{ border-left: 4px solid var(--gold); padding: 2px 0 2px 14px; transform-origin: left; }}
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
.ai-tip {{ font-size: .82rem; color: #6f5435; margin: 4px 0 6px; }}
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
.ai-whispers li {{ font-size: .82rem; margin-bottom: 6px; }}
.ai-note {{ font-size: .75rem; opacity: .75; }}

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
</style>
""", unsafe_allow_html=True)


# ---------- game setup + engine loop ----------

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
    if demo_first:
        state["demo_interview_first"] = True
    st.session_state.update(
        state=state, services=services, feed=[], last_phase=None,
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
    feed.extend(("line", event) for event in state["events"])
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


def avatar(person):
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
    return (f"<div class='ai-av'><div class='ai-tile{me}' style='background:{avatar_color(person)}'>"
            f"{drawn or esc(name[:1].upper())}</div><div class='ai-nm'>{esc(shown)}</div></div>")


def stage_banner_html(kind, hour=None, hours=None):
    """One bright strip saying what this screen is (show_words.STAGE_BANNERS). hour/hours (0-based,
    Island Time only) add a row of pips: which hour of the afternoon this is."""
    icon, title, line = show_words.STAGE_BANNERS.get(kind, ("", "", ""))
    if not title:
        return ""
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
        if shown_phase() == "island_hour" and state.get("rooms"):
            bits.append(island.clock_text(state))
            room = next((r for r, people in state["rooms"].items() if HUMAN_NAME in people), None)
            if room:
                bits.append(f"You're at the {room}")
            moves = state.get("moves_left", {}).get(HUMAN_NAME)
            chats = state.get("convos_left", {}).get(HUMAN_NAME)
            if moves is not None and chats is not None:
                bits.append(f"{moves} move{'s' if moves != 1 else ''}, {chats} chat{'s' if chats != 1 else ''} left")
        partner = next((b if a == HUMAN_NAME else a for a, b in state.get("pairs", [])
                        if HUMAN_NAME in (a, b)), None)
        if partner:
            bits.append(f"Partner: {name_of(partner)}")

    with st.container(key="topbar"):
        welcome = not state and not st.session_state.get("chosen_mode")  # the banner has its own big title
        title, *buttons = st.columns([7.1, 0.9] if welcome else [3.3, 0.9, 1.9, 1.6, 1.3], vertical_alignment="center")
        if not welcome:
            title.markdown(
                f"<div class='ai-head'><span class='ai-title'>AGENT ISLAND</span>"
                f"<span class='ai-phase'>{esc(' · '.join(bits))}</span></div>", unsafe_allow_html=True)
        if buttons[0].button("Rules", key="top_rules", width="stretch"):
            open_rules()
        if state:
            if buttons[1].button("Casting board", key="top_caesar", width="stretch"):
                casting_board_dialog()
            if buttons[2].button("My notebook", key="top_mine", width="stretch"):
                my_notebook_dialog()
            if buttons[3].button("Full feed", key="top_feed", width="stretch"):
                full_feed_dialog()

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

def board_shown():
    return revealed_lines() + list(st.session_state.get("seen_notice_lines", []))


@st.dialog("Casting board", width="large")
def casting_board_dialog():
    show_casting_board(board_shown())


def show_casting_board(shown):
    """The board's cards. shown: the lines on screen so far, or casting_board.EVERYTHING (a replay)."""
    cards = casting_board.casting_board(st.session_state.state, st.session_state.services["names"], shown)
    if not cards:
        st.info("The cast will appear as their interviews reach the screen.")
    columns = st.columns(2)
    for index, card in enumerate(cards):
        with columns[index % 2], st.container(border=True):
            st.markdown("**" + (card.get("name") or "Coming up") + "**")
            st.caption(card["status_text"])
            if card.get("partner"):
                st.write("Partner: " + card["partner"])
            if card.get("read"):
                st.write(card["read"])
            if card.get("latest"):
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
    st.caption("Everything said in public so far.")
    st.markdown(feed_html(560, 0), unsafe_allow_html=True)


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
  box-shadow: 6px 6px 0 var(--teal-deep); margin: 0 0 22px; min-height: 300px; }
.ai-hero-art { position: absolute; inset: 0; width: 100%; height: 100%; }
.ai-hero-text { position: relative; z-index: 1; padding: 26px 30px 0; max-width: 62%; }
.ai-hero-kicker { font-family: 'Pixelify Sans', sans-serif; color: #f4c777; letter-spacing: 2px; font-size: .82rem;
  text-transform: uppercase; }
.ai-hero-title { font-family: 'Silkscreen', monospace; font-weight: 700; color: #f7ead2; font-size: 3.4rem; line-height: 1;
  margin: 8px 0 10px; text-shadow: 4px 4px 0 #142a25; }
.ai-hero-line { font-family: 'Space Mono', monospace; color: #e8dcbc; font-size: .95rem; line-height: 1.5; }
.ai-hero-line b { color: #f4c777; font-weight: 700; }
.ai-hero-cast { position: relative; z-index: 1; display: flex; gap: 10px; align-items: flex-end; flex-wrap: wrap;
  padding: 18px 30px 16px; }
.ai-hero-face { width: 46px; height: 46px; border: 2px solid var(--line); background: #3d7f78;
  box-shadow: 2px 2px 0 rgba(20,42,37,.8); overflow: hidden; display: flex; align-items: center; justify-content: center; }
.ai-hero-face .ai-face { width: 100%; height: 100%; display: block; image-rendering: pixelated; }
.ai-hero-face.host { width: 56px; height: 56px; background: #c15a3c; }
.ai-hero-face.you { background: #f4c777; font-family: 'Silkscreen', monospace; font-size: 1.5rem; color: #1f4a43; }
.ai-hero-tag { font-family: 'Pixelify Sans', sans-serif; font-size: .72rem; color: #f7ead2; text-align: center; margin-top: 3px; }
@media (max-width: 1100px) { .ai-hero-text { max-width: 100%; } .ai-hero-art { opacity: .3; } }
@media (max-width: 760px) { .ai-hero-title { font-size: 2.4rem; } }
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
            "<div class='ai-hero-title'>AGENT<br>ISLAND</div>"
            "<div class='ai-hero-line'>AI contestants with secret personalities. Caesar, a host who remembers "
            "everything. And <b>one hidden human: you</b>. Survive the votes with your partner, and don't let them "
            "figure out who's real.</div></div>"
            f"<div class='ai-hero-cast'>{cast}</div></div>")


def mode_picker():
    """Step 1 of the welcome: Quick or Standard. Step 2 is How to Play for that game."""
    st.markdown(hero_html(), unsafe_allow_html=True)
    st.markdown("<div class='ai-kicker' style='color:#f1c26a'>Welcome to Agent Island</div>"  # light: on the teal
                "<div class='ai-h' style='font-size:1.5rem;color:#f8ebcb'>Which game do you want to play?</div>"
                "<div class='ai-tip' style='color:#e8dcbc'>Then Caesar explains how it works. "
                "You can start a new game anytime from the sidebar.</div>", unsafe_allow_html=True)
    columns = st.columns(2, gap="medium")
    for column, (mode, (name, size, points)) in zip(columns, MODE_CHOICES.items()):
        with column, st.container(key=f"panel_mode_{mode}"):
            items = "".join(f"<li>{esc(point)}</li>" for point in points)
            st.markdown(f"<div class='ai-h' style='margin:0'>{name}</div><div class='ai-note'>{size}</div>"
                        f"<ul class='ai-card-points' style='margin:8px 0 12px'>{items}</ul>", unsafe_allow_html=True)
            if st.button(f"Play {name}", key=f"pick_{mode}", type="primary", width="stretch"):
                st.session_state.chosen_mode = mode
                st.session_state.welcome_page = 0
                st.rerun()
    if preview_mode():
        st.markdown("<div class='ai-tip' style='color:#e8dcbc;margin-top:10px'>Interactive preview: games here use "
                    "simulated replies, not live AI, so the dialogue is placeholder text. "
                    "To see what the real AI said, watch a replay below.</div>", unsafe_allow_html=True)
    replay_picker()
    presenter_settings()


def replay_picker():
    """Below the game picker: watch a recorded real AI game, no key needed."""
    modes = replay.available()
    if not modes:
        return
    st.markdown("<div class='ai-h' style='font-size:1.2rem;color:#f8ebcb;margin-top:18px'>Or watch a real game</div>"
                "<div class='ai-tip' style='color:#e8dcbc'>A full game recorded with real AI and a human player, moment by moment, "
                "ending with the reveal.</div>", unsafe_allow_html=True)
    columns = st.columns(len(MODE_CHOICES), gap="medium")
    for column, mode in zip(columns, MODE_CHOICES):
        if mode in modes:
            with column:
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


def reveal_next():
    """Show the next feed entry (phase headers come along with the line after them)."""
    feed = st.session_state.feed
    shown = st.session_state.shown
    while shown < len(feed) and feed[shown][0] == "phase":
        shown += 1
    st.session_state.shown = min(shown + 1, len(feed))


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
            title, _, rest = line.partition(": ")
            text = f"<b>{esc(title)}:</b>{esc(rest)}" if rest else esc(line)
            st.markdown(f"<div class='ai-now'>{text}</div>", unsafe_allow_html=True)
        return
    if start in st.session_state.setdefault("cards_done", set()):
        st.markdown(f"<div class='ai-now'><b>{esc(guide['label'])}:</b>{esc(guide['text'])}</div>",
                    unsafe_allow_html=True)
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


def feed_html(height, start=0):
    """The lines the player has seen, from feed index start (the stage passes the
    current phase's header; the Full feed passes 0)."""
    citations = notebook_tags()
    island_lines = {line.strip() for line in (st.session_state.state.get("island_citations") or {})}
    rows = []
    for kind, text in st.session_state.feed[start or 0:st.session_state.shown]:
        if kind == "phase":
            rows.append(f"<div><span class='ai-feed-phase'>{esc(text)}</span></div>")
            continue
        card = special_event_html(text)
        if card:
            rows.append(card)
            continue
        for line in str(text).split("\n"):
            speaker, sep, words = line.partition(": ")
            if sep and len(speaker) <= 24 and "Pair" not in speaker:
                host = " host" if speaker.strip() == "Caesar" else ""
                rows.append(f"<div class='ai-feed-line{host}'><b>{esc(speaker)}:</b> {esc(words)}</div>")
                if host and words.strip() in citations:  # Caesar drew on his notebook for this line
                    rows.append(f"<div class='ai-note' style='margin:-2px 0 6px 12px'>From Caesar's notebook · "
                                f"{esc(citations[words.strip()])}</div>")
                elif host and words.strip() in island_lines:  # ...or on something said on the island
                    rows.append("<div class='ai-note' style='margin:-2px 0 6px 12px'>From earlier on the island</div>")
            elif line.strip():
                rows.append(f"<div class='ai-feed-line'>{esc(line)}</div>")
    # No "Something's happening" here: in Click Next nothing is being written until the player clicks,
    # so it read as "wait" next to a live Next button. The one waiting message sits by the navigation.
    body = "".join(rows) or "<div class='ai-empty'>Nothing yet.</div>"
    return f"<div class='ai-scroll' style='max-height:{height}px'><div>{body}</div></div>"


# ---------- special stages: interviews and pairs ----------

def revealed_lines(start=0):
    """Public lines the player has seen, from feed index start."""
    return [text for kind, text in st.session_state.feed[start or 0:st.session_state.shown] if kind == "line"]


def typing_row():
    return ""  # A single waiting message lives beside the disabled navigation.


def speech_row(line, new=False):
    """new=True animates the line in (only the newest one, so redraws don't replay it)."""
    speaker, sep, words = str(line).partition(": ")
    if not sep:
        return f"<div class='ai-feed-line'>{esc(line)}</div>"
    extra = (" host" if speaker.strip() == "Caesar" else "") + (" new" if new else "")
    return f"<div class='ai-iv-line{extra}'><b>{esc(speaker)}</b><span>{esc(words)}</span></div>"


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
        mark = {"done": "✓ Saved", "now": "▶ Now", "next": "Up next" if index == number + 1 else ""}[status]
        grid += f"<div class='ai-grid-cell {status}'>{avatar(person)}<span>{mark}</span></div>"
    done_row = f"<div class='ai-iv-grid'>{grid}</div>"
    who = "Your interview" if current == HUMAN_NAME else name_of(current)
    return (f"<div class='ai-interview'>"
            f"<div class='ai-kicker'>Interview {number + 1} of {len(order)}</div>"
            f"<div class='ai-iv-head'>{avatar(current)}<span class='ai-h' style='margin:0'>{esc(who)}</span></div>"
            f"<div class='ai-iv-door{' open' if len(shown) == 1 else ''}'>"
            f"{''.join(speech_row(line, new=line == seen[-1]) for line in shown)}</div>"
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
    seen = set(revealed_lines())
    other = next(p for p in convo["people"] if p != HUMAN_NAME)
    me = name_of(HUMAN_NAME)
    bubbles = []
    for line in convo["lines"]:
        if line not in seen:
            continue
        speaker, _, words = line.partition(": ")
        mine = " mine" if speaker == me else ""
        bubbles.append(f"<div class='ai-msg{mine}'>{esc(words)}</div>")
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


def feed_body(height):
    st.markdown(stage_html(height), unsafe_allow_html=True)
    if wait_for_engine():
        return
    if more_to_come() and not card_pending():
        button_text = "Continue" if shown_phase() == "pairing" and caught_up() else "Next ▸"
        navigation = st.empty()
        if navigation.button(button_text, key="feed_next", type="primary", width="stretch"):
            if caught_up() and engine_can_go():
                navigation.info(WAITING_TEXT)
            else:
                navigation.empty()
            next_line()
            st.rerun()


def show_feed(height=360):
    with st.container(key="panel_feed"):
        card_heading(stage_title(), "What you hear")
        live_stage = LIVE_STAGE.get(shown_phase(), "")
        state = st.session_state.state
        in_hours = live_stage in ("hour", "last_hour") and state.get("settings")
        st.markdown(stage_banner_html(live_stage, min(state.get("clock", 0), state["settings"]["beats"] - 1) if in_hours else None,
                                      state["settings"]["beats"] if in_hours else None), unsafe_allow_html=True)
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


# ---------- Island Hour: the map ----------

def show_island():
    state = st.session_state.state
    view = island.agent_view(state, HUMAN_NAME) if HUMAN_NAME in state["players"] else None
    my_room = next((r for r, people in state["rooms"].items() if HUMAN_NAME in people), None)
    if my_room is None and HUMAN_NAME in state.get("cast", []):  # a juror: mark the room they're watching
        my_room = island_engine.watched_room(state) if "_island" in state else None
    can_act = state["waiting_for"] == "island_action" and view is not None and players_turn()
    menu = human.island_menu(view, st.session_state.services["names"]) if can_act else []
    actions = [action for _, action in menu]
    in_convo = {person: c for c in state["convos"] for person in c["people"]}

    with st.container(key="panel_island"):
        st.markdown(
            "<div class='ai-room-head'><span class='ai-h' style='margin:0'>The island</span>"
            "<span class='ai-tip' style='margin:0'>On your turn: move to another room, or talk to someone already in yours.</span></div>",
            unsafe_allow_html=True)

        rooms = list(island.ROOMS)  # The map shows activity everywhere, never private words.
        for row in (rooms[:2], rooms[2:]):
            columns = st.columns(2)
            for column, room in zip(columns, row):
                with column:
                    room_card(state, room, room == my_room, actions, in_convo)

        if can_act:
            stay_and_leave(actions, in_convo.get(HUMAN_NAME))


def room_card(state, room, mine, actions, in_convo):
    key, _ = ROOM_STYLE[room]
    people = state["rooms"].get(room, [])
    with st.container(key=f"room_{key}{'_mine' if mine else ''}"):
        juror = HUMAN_NAME not in state.get("players", [])
        past = bool(st.session_state.get("replay_mode"))  # a replay: a moment that already happened
        if past:
            label = f"{name_of(HUMAN_NAME).upper()} {'WATCHED HERE' if juror else 'WAS HERE'}"
        else:
            label = "YOU ARE WATCHING" if juror else "YOU ARE HERE"
        here = f"<span class='ai-here'>{esc(label)}</span>" if mine else ""
        talks = ""
        for convo in state["convos"]:
            if convo["room"] == room:
                a, b = convo["people"]
                if HUMAN_NAME in (a, b):
                    other = b if a == HUMAN_NAME else a
                    me = esc(name_of(HUMAN_NAME)) if past else "You"
                    text = f"{me} &amp; {esc(name_of(other))} {'talked' if past else 'are talking'}"
                else:
                    text = f"{esc(name_of(a))} &amp; {esc(name_of(b))} {'whispered' if past else 'are whispering'}"
                talks += f"<div class='ai-whisper'><span class='ai-bubble'>• • •</span>{text}</div>"
        faces = "".join(avatar(p) for p in people) or "<span class='ai-empty'>Nobody here</span>"
        st.markdown(
            f"<div class='ai-room-head'><span class='ai-room-name'>{esc(room)}</span>{here}</div>"
            f"<div class='ai-people'>{faces}</div>{talks}", unsafe_allow_html=True)

        if mine:
            starts = [action for action in actions if action["kind"] == "start"]
            columns = st.columns(2)
            for number, action in enumerate(starts):
                label = f"Talk to {name_of(action['target'])}"
                if columns[number % 2].button(label, key=f"talk_{action['target']}", width="stretch",
                                              help=show_words.ISLAND_ACTIONS["chat"]["detail"]):
                    submit(action)
            if starts:
                st.markdown(cost_tag("chat", detail=True), unsafe_allow_html=True)
            if {"kind": "speak"} in actions:
                with st.form("fire_pit", clear_on_submit=True, border=False):
                    tip = show_words.INPUT_TIPS["fire_pit"]
                    text = st.text_input(tip["label"], placeholder=tip["example"], help=tip["tip"])
                    st.markdown(cost_tag("speak", detail=True), unsafe_allow_html=True)
                    if st.form_submit_button("Say it out loud", width="stretch"):
                        if human.is_valid_speech(text):
                            submit({"kind": "speak", "text": text.strip()})
                        st.warning("Type what you want to say first.")
        elif {"kind": "move", "room": room} in actions:
            if st.button("Move here", key=f"walk_{key}", help=show_words.ISLAND_ACTIONS["move"]["detail"]):
                submit({"kind": "move", "room": room})
            st.markdown(cost_tag("move"), unsafe_allow_html=True)


def cost_tag(kind, detail=False):
    """What an Island Time action costs, shown before the player picks it (show_words.ISLAND_ACTIONS)."""
    action = show_words.ISLAND_ACTIONS[kind]
    free = " free" if action["cost"] == "Free" else ""
    extra = f" · {esc(action['detail'])}" if detail else ""
    return f"<div class='ai-cost{free}'><b>{esc(action['cost'])}</b>{extra}</div>"


def stay_and_leave(actions, my_convo):
    buttons = []
    if {"kind": "leave"} in actions and my_convo:
        other = next(p for p in my_convo["people"] if p != HUMAN_NAME)
        buttons.append((f"Walk out on {name_of(other)}", {"kind": "leave"}))
    if {"kind": "stay"} in actions:
        room = next((r for r, people in st.session_state.state["rooms"].items() if HUMAN_NAME in people), None)
        buttons.append(("Stay in the conversation" if my_convo else human.stay_label(room), {"kind": "stay"}))
    columns = st.columns(len(buttons) or 1)
    for column, (label, action) in zip(columns, buttons):
        if column.button(label, key=f"act_{action['kind']}", width="stretch",
                         help=show_words.ISLAND_ACTIONS["leave" if action["kind"] == "leave" else "stay"]["detail"]):
            submit(action)
        column.markdown(cost_tag("leave" if action["kind"] == "leave" else "stay"), unsafe_allow_html=True)


# ---------- Island Hour: the right side ----------

def show_island_side():
    state = st.session_state.state
    screen_extras.render_last_call(state)
    screen_extras.render_turn_banner(state)
    if players_turn():
        helping_hand_line()
    if state["waiting_for"] == "jury_watch" and players_turn():
        watching = island_engine.watched_room(state)
        names = st.session_state.services["names"]
        with st.container(key="panel_turn"):
            st.markdown(f"<div class='ai-kicker'>You're on the jury</div><div class='ai-h'>Where do you watch this hour?</div>"
                        f"<div class='ai-tip'>{esc(show_words.TIPS['jury_box'])}</div>", unsafe_allow_html=True)
            def who(room):
                here = [names.get(p, p) for p in state["rooms"].get(room, [])]
                return f"{room} · {', '.join(here) if here else 'empty'}"
            room = st.radio("Room to watch", list(island.ROOMS), index=list(island.ROOMS).index(watching),
                            format_func=who, key=f"jury_room_{state['round']}_{state['clock']}",
                            label_visibility="collapsed")
            if st.button(f"Watch the {room}", type="primary", width="stretch"):
                submit(room)
        show_whispers(None)
        return
    my_convo = next((c for c in state["convos"] if HUMAN_NAME in c["people"]), None)
    if my_convo:
        show_chat(my_convo)
    else:
        with st.container(key="panel_turn"):
            if state["waiting_for"] == "island_action" and players_turn():
                view = island.agent_view(state, HUMAN_NAME)
                card_heading("Island Time", "Your turn: pick ONE action", "island_action")
                screen_extras.render_hints(state, st.session_state.services["names"])
                for line in human.island_situation(view, st.session_state.services["names"])[2:]:  # [1] is in the turn banner
                    if line.startswith("Here with you"):
                        continue
                    st.markdown(f"<div style='font-size:.85rem'>{esc(line.strip('- '))}</div>",
                                unsafe_allow_html=True)
            else:
                card_heading("Island Time", "Others are taking their turns")
                st.caption("Press Next to see what they do. Your next turn comes after theirs.")
    show_whispers(my_convo)


def show_chat(convo):
    state = st.session_state.state
    other = next(p for p in convo["people"] if p != HUMAN_NAME)
    me = name_of(HUMAN_NAME)
    where = ("everyone here can hear" if convo["room"] == "Fire Pit" else "just the two of you")
    bubbles = []
    for line in convo["lines"]:
        speaker, _, words = line.partition(": ")
        mine = " mine" if speaker == me else ""
        bubbles.append(f"<div class='ai-msg{mine}'>{esc(words)}</div>")
    body = "".join(bubbles) or "<div class='ai-empty'>You start: 4 lines, 2 each, all this hour.</div>"

    with st.container(key="panel_chat"):
        st.markdown(
            f"<div class='ai-chat-head'>{avatar(other)}<div><div class='ai-h' style='margin:0;font-size:1.15rem'>"
            f"Talking with {esc(name_of(other))}</div><div class='ai-tip' style='margin:0'>"
            f"{esc(convo['room'])} · {where} · {convo['lines_left']} line{'' if convo['lines_left'] == 1 else 's'} left</div></div></div>"
            f"<div class='ai-scroll ai-chat'><div>{body}</div></div>", unsafe_allow_html=True)
        if state["waiting_for"] == "island_line" and players_turn():
            tip = show_words.INPUT_TIPS["island_line"]
            if len(convo.get("people") or []) == 2:
                # lines alternate, so with N lines left you speak ceil(N/2) more times, this one included
                mine_left = (int(convo.get("lines_left") or 1) + 1) // 2
                st.markdown(f"<div class='ai-rule'>{esc(show_words.lines_left_note(mine_left))}</div>",
                            unsafe_allow_html=True)
            with st.form("island_line", clear_on_submit=True, border=False):
                text = st.text_area(tip["label"], placeholder=tip["example"], height=80)
                enter_hint()
                st.markdown(tip_line("island_line"), unsafe_allow_html=True)
                if st.form_submit_button("Send", type="primary", width="stretch"):
                    if human.is_valid_speech(text):
                        submit(text.strip())
                    st.warning("Say something! You can't skip your turn.")


def show_whispers(my_convo):
    state = st.session_state.state
    items = [f"{esc(name_of(c['people'][0]))} &amp; {esc(name_of(c['people'][1]))} are talking at the {esc(c['room'])}"
             for c in state["convos"] if c is not my_convo and HUMAN_NAME in state["players"]]
    recent = [m for m in st.session_state.moves if m["round"] == state["round"] and m.get("visible", False)][-6:]
    items += [f"<span class='ai-note'>{esc(m['time'])}</span> {esc(m['text'])}" for m in reversed(recent)]
    with st.container(key="dark_whispers"):
        st.markdown("<div class='ai-h' style='font-size:1.1rem'>Whispers around the island</div>",
                    unsafe_allow_html=True)
        listed = "".join(f"<li>{item}</li>" for item in items) or "<li>All quiet... for now.</li>"
        st.markdown(f"<ul class='ai-whispers' style='padding-left:18px;margin:0'>{listed}</ul>"
                    "<div class='ai-note' style='color:#d9c39b'>What they said is revealed at the end of the game.</div>",
                    unsafe_allow_html=True)
    for move in recent:
        key = move["notice_id"]
        if key not in st.session_state.setdefault("seen_notice_ids", set()):
            st.session_state.seen_notice_ids.add(key)
            st.session_state.setdefault("seen_notice_lines", []).append(move["text"])


# ---------- every other turn: one card on the right ----------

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
        card_heading(kicker, title, kind)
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
        look_picker()
        with st.form("name", border=False):
            name = st.text_input(tip["label"], placeholder=tip["example"], max_chars=human.MAX_NAME_LENGTH)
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
                if not problems:
                    st.session_state.state["player_look"] = current_look()
                    save_casting_picks(answers)
                    screen_extras.save_fun_fact(st.session_state.state, fact)
                    # this game's names only; the engine copies them into the prompts under its lock
                    st.session_state.services["names"][HUMAN_NAME] = name.strip()
                    submit(name.strip())
                for problem in problems:
                    st.warning(problem)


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


def vote_turn():
    state = st.session_state.state
    options = game.eligible_pairs(state, HUMAN_NAME)  # skips your pair and immune pairs
    labels = {p: f"Pair {p + 1} · {human.format_pair(state['pairs'][p], st.session_state.services["names"])}" for p in options}  # shown from 1
    immune = [human.format_pair(state["pairs"][p], st.session_state.services["names"]) for p in state.get("immune_pairs", [])]
    with st.container(key="panel_turn"):
        card_heading("The vote", "Vote to send a pair home", "vote")
        own = game.find_my_pair(HUMAN_NAME, state["pairs"])
        unavailable = ([show_words.OWN_PAIR_NOT_ON_BALLOT.format(pair=human.format_pair(state["pairs"][own], st.session_state.services["names"]))]
                       if own is not None else []) + ([show_words.immune_note(immune)] if immune else [])
        if unavailable:  # name every pair that isn't on the ballot, and why
            st.caption(" ".join(unavailable))
        # index=None: no pair is picked until the player picks one, so nobody casts a vote by accident
        choice = st.radio(show_words.INPUT_TIPS["vote"]["label"], options, format_func=labels.get, index=None)
        if st.button("Cast vote", type="primary", width="stretch", disabled=choice is None):
            submit([choice] if human.RANKED_VOTES else choice)


def jury_turn():
    state = st.session_state.state
    labels = {p: f"Pair {p + 1} · {human.format_pair(state['pairs'][p], st.session_state.services["names"])}" for p in (0, 1)}  # shown from 1
    with st.container(key="dark_jury_vote"):
        st.markdown("<div class='ai-crown'>♛</div>", unsafe_allow_html=True)
        card_heading("The jury vote", "Send one more pair home", "jury_vote")
        st.markdown("<div class='ai-tip'>The pair you don't send home wins Agent Island.</div>",
                    unsafe_allow_html=True)
        goes_home = st.radio(show_words.INPUT_TIPS["jury_vote"]["label"], (0, 1), format_func=labels.get, index=None)
        if st.button("Cast jury vote", type="primary", width="stretch", disabled=goes_home is None):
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
                st.rerun()
        return

    kind = state["waiting_for"]
    if players_turn() and kind != "partner_line":  # the partner chat already has Caesar's coaching panel
        helping_hand_line()
    if not players_turn():
        waiting_card()
        if shown_phase() == "partner_chat" and my_partner_chat():
            coaching_panel("partner_line")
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


def waiting_card():
    """What the right side shows while it isn't the player's turn (never "The island is talking")."""
    with st.container(key="panel_turn"):
        if st.session_state.state["waiting_for"]:
            card_heading("Almost you", "Your turn is next")
        else:
            card_heading("Sit tight", "Watching the show")
        st.markdown(f"<div class='ai-tip'>{esc(waiting_words())}</div>", unsafe_allow_html=True)


# ---------- the reveal (end of game) ----------
# Everything here was hidden during play: secret roles, every private 1-on-1 the
# player missed, and how each AI really felt. Data: state["private_log"],
# state["opinions"] / ["opinion_history"], and Bella's state["reveal_data"].
# Words come from show_words.REVEAL_HEADINGS (Julia's).

def role_tagline(role):
    """First sentence of the personality, turned from 'You are a...' into 'A...'."""
    text = agents.PERSONALITIES.get(role, "")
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


def render_reveal(back_label="Back to the game summary", on_back=None, player_name=None):
    """player_name: set when replaying someone else's game, so the screen names them instead of "you"."""
    state = st.session_state.state
    words = show_words.REVEAL_HEADINGS
    winner = tuple(state.get("winner") or ())
    out_round = eliminated_round(state)
    first_pairs = (state.get("round_history") or [{}])[0].get("pairs") or state["pairs"]
    partner = next((p for pair in first_pairs if HUMAN_NAME in pair for p in pair if p != HUMAN_NAME), None)

    with st.container(key="reveal_head"):
        st.markdown(finale_html(state, winner, out_round, player_name), unsafe_allow_html=True)
    with st.container(key="panel_reveal_head"):
        if state.get("jury_winner") and tuple(state["jury_winner"]) != winner:
            st.caption("Jury's choice: " + " & ".join(name_of(p) for p in state["jury_winner"]))
        if player_name:
            st.caption(f"This is a replay. Wherever the reveal says \"you\", it means {player_name}, the human player.")
        if st.button(back_label, key="end_reveal"):
            if on_back:
                on_back()
            else:
                st.session_state.show_reveal = False
            st.rerun()

    st.write("")
    reveal = state.get("reveal_data") or {}
    tabs = [words["fooled"], words["roles"], words["relationships"], words["missed_chats"],
            words["popularity"], "Your reads vs reality", words["vs_caesar"], words["wishes"]]
    extras = {}  # a replay also opens the screens a player had during the game, with nothing held back
    if player_name:
        extras = {"Casting board": "board", "Caesar's notebook": "caesar_notes",
                  f"{player_name}'s notebook": "player_notes"}
        tabs += list(extras)
    with st.container(key="reveal_navigation"):
        st.markdown(
            "<div class='ai-reveal-nav'><div class='ai-kicker'>Behind the island</div>"
            "<div class='ai-h'>The game is over. The secrets aren't.</div>"
            f"<div class='ai-tip'>Click through all {len(tabs)} tabs below to discover what happened behind the scenes. "
            "Use the arrows or scroll sideways to see more tabs.</div></div>",
            unsafe_allow_html=True)
        icons = ["🕵️", "🎭", "💞", "🤫", "📈", "🔍", "🎩", "💌", "📋", "📓", "✏️"]  # one per tab, in order
        panes = dict(zip(tabs, st.tabs([f"{icon} {tab}" for icon, tab in zip(icons, tabs)])))

    def on_panel(tab, key):  # cream panel under a tab, so text isn't on the teal
        with panes[tab]:
            return st.container(key=f"panel_tab_{key}")

    with on_panel(words["fooled"], "fooled"):
        reveal_guesses(state)
    with panes[words["roles"]]:
        reveal_roles(state, winner, out_round, partner)
    with on_panel(words["relationships"], "feelings"):
        reveal_feelings(state)
    with on_panel(words["missed_chats"], "chats"):
        reveal_chats(state)
    with on_panel(words["popularity"], "popularity"):
        reveal_popularity(reveal)
    with on_panel("Your reads vs reality", "reads"):
        reveal_reads(reveal.get("reads_vs_reality", []))
    with on_panel(words["vs_caesar"], "caesar"):
        reveal_predictions(state, reveal)
    with on_panel(words["wishes"], "wishes"):
        st.write("Before the pairing, everyone could privately tell Caesar who they wanted. Here is what happened.")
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
    for tab, key in extras.items():
        with on_panel(tab, key):
            if key == "board":
                st.write("Everyone's card as the game ended: status, partner, Caesar's read and their profile.")
                show_casting_board(casting_board.EVERYTHING)
            elif key == "caesar_notes":
                show_caesar_notebook(boxed=False, shown=casting_board.EVERYTHING)
            else:
                st.write(f"What {player_name} wrote after each Island Time: who they trusted, "
                         "who they wanted to meet and who they thought was going home.")
                show_player_notebook(empty=f"{player_name} didn't keep a notebook in this game.")

    st.write("")
    closing_card(player_name)

def finale_html(state, winner, out_round, player_name=None):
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
        secret = ("lost", "SPOTTED", f"Named as the human by {result['named_by']} contestant{'s' if result['named_by'] != 1 else ''}. See who below.")
    else:
        secret = ("", "UNDECIDED", "A guess never came back usable, so no secret win.")
    confetti = ""
    celebrated = st.session_state.setdefault("celebrated", set())  # confetti once per game, not on every rerun
    game_key = state.get("game_id") or id(state)
    if (jury_won or secret_won) and game_key not in celebrated:
        celebrated.add(game_key)
        colors = ["#f4c777", "#c15a3c", "#3d7f78", "#f7ead2", "#e58fb0"]
        confetti = "<div class='ai-confetti'>" + "".join(
            f"<i style='left:{(i * 37) % 100}%;background:{colors[i % 5]};animation-duration:{3 + (i % 5) * .7:.1f}s;"
            f"animation-delay:{(i % 7) * .4:.1f}s'></i>" for i in range(28)) + "</div>"
    card = lambda kicker, result: (
        f"<div class='ai-result {result[0]}'><div class='ai-result-kicker'>{kicker}</div>"
        f"<div class='ai-result-big'>{esc(result[1])}</div><div class='ai-result-line'>{esc(result[2])}</div></div>")
    line = line.format(who=player_name or ("you" if key == "jury" else "You"))
    return (f"<div class='ai-finale'>{confetti}<div style='position:relative;z-index:1'>"
            f"<div class='ai-finale-kicker'>The reveal · {'replay of ' + esc(player_name) + chr(39) + 's game' if player_name else 'game over'}</div>"
            f"<div class='ai-finale-title'>{esc(title)}</div>"
            f"<div class='ai-finale-line'>{esc(line)}</div>"
            f"<div class='ai-people' style='margin:10px 0 0'>{''.join(avatar(p) for p in shown_winners)}</div></div>"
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
                    f"<div style='font-size:.85rem;margin-bottom:6px'>{esc(role_tagline(person))}</div>"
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
    with st.container(key="panel_turn"):
        notebook_form(state, choices, label)


def notebook_form(state, choices, label):
    st.markdown(f"<div class='ai-kicker'>Only you see this</div><div class='ai-h'>Your notebook</div>"
                f"<div class='ai-tip'>{esc(show_words.TIPS['notebook'])}</div>", unsafe_allow_html=True)
    with st.form("notebook", border=False):
        trust = st.select_slider("How much do you trust your partner?", options=[1, 2, 3, 4, 5], value=3)
        most = st.selectbox("Who do you trust most?", choices, format_func=label)
        least = st.selectbox("Who do you trust least?", choices, format_func=label)
        meet = st.selectbox("Who do you want to get to know next?", choices, format_func=label)
        pairs = [None] + [i for i in range(len(state["pairs"])) if i not in state.get("immune_pairs", [])]
        prediction = st.selectbox("Which pair will go home?", pairs,
                                  format_func=lambda i: "Skip prediction" if i is None else f"Pair {i + 1}: " + " & ".join(name_of(p) for p in state["pairs"][i]))
        save = st.form_submit_button("Save notebook", type="primary")
        skip = st.form_submit_button("Skip notebook")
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
    # every pair chat is 4 lines, alternating, so the player gets 2: say when the next one is the last
    mine_left = 2 if len(convo["lines"]) < 2 else 1
    st.markdown(f"<div class='ai-rule'>{esc(show_words.lines_left_note(mine_left))}</div>", unsafe_allow_html=True)
    with st.form(kind, clear_on_submit=True, border=False):
        text = st.text_area("Your line", key=kind + "_draft", height=90)
        enter_hint()
        if st.form_submit_button("Send", type="primary", width="stretch"):
            if human.is_valid_speech(text):
                submit(text.strip())
            st.warning("Please write your line first.")
    if kind == "partner_line":
        coaching_panel(kind)


def coaching_panel(kind):
    """Caesar's coaching: question ideas for the partner chat, under the helping-hand badge."""
    with st.container(key="panel_coaching"):
        helping_hand_badge()
        st.markdown(f"<div class='ai-h' style='font-size:1.05rem'>Caesar's coaching</div>"
                    f"<div class='ai-tip'>{esc(show_words.PARTNER_COACHING_INTRO)}</div>"
                    "<div class='ai-note'>Only you can see this. Click one to use it.</div>", unsafe_allow_html=True)
        for i, question in enumerate(show_words.PARTNER_COACHING):
            # a callback, because the text box above already exists in this run
            st.button(question, key=f"coach_{i}", width="stretch",
                      on_click=lambda q=question: st.session_state.__setitem__(kind + "_draft", q))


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
        "<span style='display:inline-flex;align-items:center;gap:5px;font-size:.72rem;font-weight:600;"
        "letter-spacing:.02em;padding:2px 9px;border-radius:999px;border:1px solid #a64f2c;color:#a64f2c;"
        "background:#fff6ea;margin:2px 0 6px'>"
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
    host = " host" if speaker == "Caesar" else ""
    dim = " ai-replay-unheard" if unheard else ""
    return f"<div class='ai-feed-line{host}{dim}'><b>{esc(who)}:</b> {esc(text)}</div>"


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
                    label = f"Group talk at the {room}" if room in island.ROOMS else "Group talk"
                elif scope == "jury":
                    label = "Jury room: " + " & ".join(name_of(p) for p in people)
                else:
                    others = [p for p in people if p != HUMAN_NAME]
                    where = (f" · {room}" if room in island.ROOMS
                             else " · strategy chat" if room == "partner" else " · check-in" if room == "vote_huddle" else "")
                    label = (f"{name_of(HUMAN_NAME)} with {' & '.join(name_of(p) for p in others)}" if mine
                             else "Private chat: " + " & ".join(name_of(p) for p in people)) + where
                dim = " ai-replay-unheard" if unheard else ""
                note = " (the human never heard this)" if unheard else ""
                rows.append(f"<div class='ai-replay-label{dim}'>{esc(label + note)}</div>")
                if mine and scope == "private":
                    rows.append("<div class='ai-chat' style='min-height:0;max-height:none'><div>")
                    bubbles = True
        if bubbles:
            me = entry.get("speaker") == HUMAN_NAME
            rows.append(f"<div class='ai-msg{' mine' if me else ''}'>{esc(entry.get('text'))}</div>")
        else:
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
                f"<div class='ai-feed-line'>{esc(screen_extras.notice_line(n, replay_names()))}</div>" for n in others),
                unsafe_allow_html=True)
    with st.container(key="panel_island"):
        st.markdown("<div class='ai-room-head'><span class='ai-h' style='margin:0'>The island</span>"
                    f"<span class='ai-tip' style='margin:0'>Where everyone was at the end of {esc(replay.hour_label(clock))}.</span></div>",
                    unsafe_allow_html=True)
        in_convo = {person: c for c in convos for person in c["people"]}
        names_list = list(island.ROOMS)
        for row in (names_list[:2], names_list[2:]):
            for column, room in zip(st.columns(2), row):
                with column:
                    room_card(state, room, room == my_room, [], in_convo)
        if unknown:
            st.caption("Not recorded this round: where " + ", ".join(name_of(p) for p in unknown) + " was.")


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
            "<div class='ai-tip'>Only the human sees this. The reveal checks these reads against what the agents really thought.</div></div>")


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
                  on_click=lambda: st.session_state.update(replay_view="reveal"))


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
                       f"<span class='ai-phase'>{esc(' · '.join(bits))}</span></div>", unsafe_allow_html=True)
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

    with st.container(key="panel_replay_head"):
        head, toggle = st.columns([3, 2], vertical_alignment="center")
        head.markdown(f"<div class='ai-kicker'>Recorded game · read-only replay</div>"
                      f"<div class='ai-h' style='margin:2px 0'>{esc(MODE_CHOICES[mode][0])} game</div>"
                      f"<div class='ai-note'>{esc(replay.summary(record))}</div>"
                      f"<div class='ai-tip' style='margin-top:6px'>{esc(REPLAY_INTRO)}</div>", unsafe_allow_html=True)
        toggle.toggle("Show hidden conversations", key="replay_unheard",
                      help="Behind the scenes: private chats and Fire Pit talk the human wasn't there for.")
        back, jump, forward = st.columns([1, 3, 1], vertical_alignment="center")
        back.button("← Previous", key="replay_prev", width="stretch", disabled=position == 0,
                    on_click=replay_go, args=(ids[max(0, position - 1)],))
        jump.selectbox("Jump to", ids, key="replay_jump", label_visibility="collapsed",
                       format_func=lambda i: f"{ids.index(i) + 1}/{len(ids)} · {checkpoints[ids.index(i)]['title']}",
                       on_change=lambda: st.session_state.update(replay_cp=st.session_state.replay_jump))
        forward.button("Next →", key="replay_next", type="primary", width="stretch", disabled=position == len(ids) - 1,
                       on_click=replay_go, args=(ids[min(len(ids) - 1, position + 1)],))
        _, spoil, leave = st.columns([3, 1, 1], vertical_alignment="center")
        spoil.button("Reveal (spoilers)", key="replay_reveal", width="stretch",
                     on_click=lambda: st.session_state.update(replay_view="reveal"))
        if leave.button("Back to the start", key="replay_leave", width="stretch"):
            leave_replay()
            st.rerun()

    kind = checkpoint["kind"]
    lines = replay_lines_html(checkpoint["entries"], show_unheard)
    main_column, side_column = st.columns([3, 2], gap="medium")
    with main_column, st.container(key="panel_feed"):
        heading = {"picks": "Meet the human player", "casting": "The interviews", "notebook": "After Island Time",
                   "vote": "The votes are in", "verdict": "And the winners are..."}.get(
            kind, f"What {names[HUMAN_NAME]} heard")
        card_heading(checkpoint["title"], heading)
        last_hour = kind == "hour" and checkpoint["clock"] == int((record.get("settings") or {}).get("beats") or 6) - 1
        hours = int((record.get("settings") or {}).get("beats") or 6)
        st.markdown(stage_banner_html("last_hour" if last_hour else kind,
                                      checkpoint["clock"] if kind == "hour" else None, hours if kind == "hour" else None),
                    unsafe_allow_html=True)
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
            del st.session_state["state"]  # back to the welcome screen: pick Quick or Standard again
            st.session_state.chosen_mode = None
            st.rerun()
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
    _, middle, _ = st.columns([1, 3, 1])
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
if not card_pending():  # the stage: only the current phase
    main_column, side_column = st.columns([3, 2], gap="medium")
    with main_column:
        if in_island_hour:
            show_feed(height=360)
        elif not (state["waiting_for"] in ("notebook", "vote", "jury_vote") and players_turn()):
            show_feed()
    with side_column:
        if in_island_hour and not st.session_state.error and not state["blocked_reason"]:
            show_island_side()
            with st.expander("Island map", expanded=True):
                show_island()
        else:
            show_turn()

if producer:
    st.write("")
    show_producer_view()