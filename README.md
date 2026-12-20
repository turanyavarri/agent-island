<p align="center">
  <img src="docs/images/banner.png" alt="Agent Island welcome screen: a pixel-art sunset with a palm tree over a teal sea, the title AGENT ISLAND, and Caesar, the seven contestants and a question-mark tile for the human lined up on the shore" width="660">
</p>

<h1 align="center">Agent Island 🌴</h1>

<p align="center"><b>Seven AI contestants. One human. Can you fool them all?</b></p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3-1f4a43?logo=python&logoColor=f7ead2">
  <img alt="Streamlit" src="https://img.shields.io/badge/Streamlit-app-c15a3c?logo=streamlit&logoColor=f7ead2">
  <img alt="Claude" src="https://img.shields.io/badge/Claude-Haiku_5.5-f4c777">
  <img alt="533 automated tests" src="https://img.shields.io/badge/tests-533-3d7f78">
</p>

Agent Island is a multi-agent social strategy game inspired by reality television. One human competes alongside AI contestants who each have their own personality, motivations, memories and strategy, hosted by Caesar, an AI host who remembers everything. It's a game of alliances, deception and jury votes, and a testbed for AI character design and contextual memory.

Built by Turanya, Julia and Bella, three AI Fellows in Rutgers University's IEEE ML/AI Club · December 2026

### 🏝️ **[Explore Agent Island](https://agent-island.streamlit.app)** · no installation, account or API key needed

| Choose your experience | What it is |
|---|---|
| **Quick replay** | A real recorded AI game (Claude Haiku 5.5): 6 contestants, one elimination, a human finalist |
| **Standard replay** | A real recorded AI game: 8 contestants, two eliminations, a human who goes on to the jury |
| **Interactive preview** | Play it yourself with *simulated* replies: the real game, placeholder dialogue, no AI |
| **Live play** | Run it locally with your own API key for real AI contestants ([Getting started](#getting-started)) |

<table>
  <tr>
    <td width="50%"><img src="docs/images/casting-call.png" alt="Quick replay, casting call: Julia's pixel avatar in the casting room, her casting picks (funny, a planner, a little suspicious) and her fun fact, beside a card explaining the two ways to win"></td>
    <td width="50%"><img src="docs/images/island-time.png" alt="Quick replay, Island Time at 2 pm: Dylan's private chat with Julia at the Hot Tub as chat bubbles, and the island map showing who was in each room at the end of that hour"></td>
  </tr>
  <tr>
    <td align="center"><b>Casting call</b>: build your contestant</td>
    <td align="center"><b>Island Time</b>: every hour, every room</td>
  </tr>
</table>

<details>
<summary><b>Behind the island (spoilers for the Quick replay)</b></summary>

<img src="docs/images/finale.png" alt="The verdict in the Quick replay: WINNERS! with Caesar beside Julia and Abel's avatars, the jury-vote card reading WON (the jury picked Julia and Abel), and the secret-mission card reading SPOTTED, named as the human by 3 contestants">

<img src="docs/images/secret-reveal.png" width="560" alt="The secret reveal in the Quick replay: one card per official guess, with each contestant's avatar, who they suspected and the reason they gave; the three final guesses that named Julia (Hailey, Dylan and Selena) are highlighted">

</details>

### 📊 Research at a glance

| Evaluation | Result |
|---|---|
| Blind single-line personality identification (LLM judge, chance 14.3%, n = 126 lines per version) | **67% → 83%** after the profile rewrites |
| Traditional ML baseline (nearest centroid on TF-IDF) | **53% → 72%** |
| Caesar's announcements grounded in a real earlier moment (two real games) | **8/8** with retrieval vs **0/8** without |
| Automated regression suite | **533** tests |

These are preliminary, small-scale evaluations, run in early December 2026; methods and caveats are in [Testing and research evaluation](#testing-and-research-evaluation).

### Contents

🎮 [How the game works](#how-the-game-works) · 🧠 [AI design](#ai-design) · 🏗️ [Technical architecture](#technical-architecture) · 🚀 [Getting started](#getting-started) · 🎬 [Replays](#interactive-preview-and-replays) · 🔍 [The reveal](#post-game-reveal) · 🛠️ [Maintainers](#maintainer-documentation) · 🧪 [Evaluation](#testing-and-research-evaluation) · 🙋 [Playtesting](#human-playtesting) · 🧭 [Limitations](#limitations-and-future-directions) · 👋 [Contributors](#contributors)

### At a glance

| | |
|---|---|
| **Multi-agent simulation** | Seven psychologically distinct AI contestants and an AI host, plus one human |
| **Agent design** | Motivation-based profiles, personality-weighted actions, relationship-dependent decisions |
| **Memory** | Complete, per-agent scoped history for contestants; episodic RAG (TF-IDF + cosine similarity) with code-checked citations for the host |
| **Engine** | Deterministic rules, resumable step loop, all-or-nothing AI steps, engine-enforced information boundaries |
| **Evaluation** | Blind LLM-judged personality test, traditional ML baseline, matched retrieval ablation, consistency checks, 533 automated tests, human playtesting |
| **Stack** | Python, Streamlit, Anthropic's Claude (Groq and Mistral also supported), Python `unittest` |

## Research question

> Does grounding LLM agents in psychological backstories, internal contradictions and character-specific behavioral guidance make them more distinguishable in a multi-agent social simulation?

We also study how individual experiences, evolving relationships and retrieval-augmented generation (RAG) support contextual behavior in a shared social world. The project pairs generative AI with a deterministic game engine, structured evaluation and human playtesting.

## How the game works

1. **Casting and interviews:** Design your pixel avatar, answer casting questions, share a fun fact and sit for a personalized interview with Caesar. Meet the AI contestants and privately name a preferred partner.
2. **Pairing:** Caesar forms permanent pairs from first impressions and everyone's private preferences. Partners share a goal but keep their own motives.
3. **Island Time:** The afternoon runs hour by hour (4 hours in Quick, 6 in Standard), and every hour has two stages.
   - **Turns:** everyone takes exactly one turn, in an order weighted by popularity: move to another spot, invite someone at your spot to a private chat, or stay put. Moves and invitations are limited for the whole round (one of each in Quick, two in Standard).
   - **Socializing:** private chats play out within the hour, and whoever is at the Fire Pit talks as a group, with up to two messages per contestant per hour. Fire Pit talk is heard by everyone sitting there; a private chat is heard only by the two people in it.
   - **The Island's Read:** while you're with others, up to two short hints show how the people near you seem to feel about you, in words rather than numbers, starting with whoever you're talking to. Right after each of your chats, that person's own one-line, AI-written take on you replaces their general hint for the rest of the round.
4. **Reflection and voting:** Contestants update their opinions of each other, make private guesses about who the human is, check in with their partners and vote to send a pair home. Standard mode gives one pair immunity in the first round.
5. **The final:** Eliminated contestants form the jury. The two remaining pairs pitch their case, and each juror votes to send one pair home; the other pair wins. A human finalist gets a private pitch suggestion from their AI partner and speaks for the pair; an eliminated human votes as a juror. While the rest of the game plays out, an eliminated human watches Island Time from the jury box: each hour they pick a room and hear everything said there, including private chats. Each round, they can also listen in on one pair's strategy chat and one pair's pre-vote check-in. Nobody on the island knows: the contestants' memories and prompts don't change, and the juror can't talk to anyone.
6. **The reveal:** Explore nine tabs showing hidden personalities, suspicions, relationship changes, missed conversations, whether the human's secret survived and why Caesar made his key decisions.

### Two ways to win

- **Pair victory:** Convince the jury that your pair deserves to win.
- **Secret human victory:** Stay unidentified in every official AI guess, including the final guesses. A secret victory overrides the pair result and still counts after elimination. Public accusations are not official guesses.

### Game modes

| Feature | Quick | Standard |
|---|---|---|
| Contestants | 6 | 8 |
| AI contestants | 5 | 7 |
| Starting pairs | 3 | 4 |
| Elimination rounds | 1 | 2 |
| Island Time | 12–4 PM | 12–6 PM |
| Moves per round | 1 | 2 |
| Private conversation invitations per round | 1 | 2 |
| Immunity | No | First round |

Both modes run on the same engine.

## AI design

### Psychological character modeling

The seven contestants are built around distinct psychological motivations rather than surface-level speaking styles.

| Archetype | Core motivation |
|---|---|
| Charmer | Belonging and approval |
| Villain | Power and control |
| Loyalist | Loyalty and devotion |
| Chaos Agent | Stimulation and entertainment |
| Paranoid | Security and self-preservation |
| Observer | Independence and autonomy |
| Strategist | Achievement and competence |

**A new cast every game.** The seven names (Abel, Selena, Dylan, Hailey, Justin, Zayn and Taylor) are dealt to the seven personalities at random when a game starts, so a returning player can't know who is who. Each name keeps its own face and pronoun. The secret roles are shown in the reveal. Every contestant also answers the player's three casting questions fresh each game, in character but with some chance, and their casting tape and opening fun fact come from those answers. That way the same personality doesn't tell the same story every game, and every tape, the human's included, is written the same way. Each game keeps its own cast, so two games on the same server never mix names. The evaluations below use a fixed cast (Abel the Charmer, Selena the Villain, Dylan the Loyalist, Hailey the Chaos Agent, Justin the Paranoid, Zayn the Observer, Taylor the Strategist) so their results stay comparable.

Each profile includes a backstory, desires, fears, contradictions and behavioral tendencies. Personality-weighted actions and relationship-dependent decisions let agents pursue different social strategies without scripting the outcome.

### Individual contestant memory

Each contestant remembers its own game, word for word. Before it speaks or decides, it rereads its complete authorized history across every round: the cast introductions, its own conversations, Fire Pit talk it was there to hear, and the moves and private-chat starts it saw happen, plus its private notes and its current opinions of everyone else. Nothing it wasn't present for is included.

- **Hidden conversations** (the ones the human can't hear) are written one line at a time, and each speaker works only from its own memory.
- **Current game state** is stated in every prompt: the round, how many votes have happened, who is still in, the pairs and who is immune, so nobody talks about a vote that hasn't happened or an immunity that has ended.
- **Fire Pit continuity:** at the Fire Pit, contestants also see the earlier Fire Pit talk from every hour and round so far, but only the lines they were there to hear.

This is not RAG: contestants work from their own scoped history and notes, not a shared retrieval store.

### Caesar's episodic RAG

Caesar retrieves relevant evidence from his interview notebook and the public game history. Retrieval uses TF-IDF and cosine similarity to pick the most relevant memories, passes their evidence IDs to the model, and checks that every ID Caesar cites was actually retrieved.

Retrieval grounds his announcements, elimination commentary and tie-break explanations; pairing reads the interview notebook directly. The human player has a notebook of public observations of their own.

Retrieval is meant to improve grounding, not guarantee accuracy. The citation check confirms that a reference points to a retrieved record; it does not prove that every generated claim is supported by that record.

## Technical architecture

Agent Island separates generative behavior from deterministic rules. LLMs write character dialogue, reflections and strategic choices; the engine controls legal actions, game state, scheduling, voting eligibility and progression.

```mermaid
flowchart TD
    UI["Streamlit app<br/>or terminal"] <--> E["Game engine<br/>(deterministic)"]
    E <--> A["AI adapters"]
    E --> S["Saved game<br/>records"]
    S --> V["Reveal and<br/>evaluation"]
    M["Each contestant's<br/>own history, notes<br/>and opinions"] --> C
    A <--> C["Contestant<br/>agents"]
    A <--> H["Caesar<br/>(host)"]
    R["Caesar's retrieval:<br/>public history and<br/>interview notebook"] --> H
    C <--> L["LLM provider<br/>layer"]
    H <--> L
```

| Component | Files | Responsibility |
|---|---|---|
| Contestant AI | `agents.py` | Psychological profiles, dialogue, reflections, memory and decisions |
| Host AI and retrieval | `host.py`, `caesar_memory.py`, `caesar_reasons.py` | Interviews, pairing, host decisions, episodic RAG and post-game explanations |
| Game engine | `game.py`, `round_flow.py`, `island.py`, `island_engine.py` | State, scheduling, rules and progression |
| Integration | `adapters.py` | Connects the AI functions to the engine |
| Social dynamics | `popularity.py` | Relationship-based turn order |
| Player interface | `app.py`, `human.py`, `show_words.py`, `casting_board.py`, `screen_extras.py`, `pixel_avatars.py`, `scenes.py` | Streamlit app, terminal play, casting board, player guidance, avatars and pixel-art scenery |
| Records and reveal | `notebook.py`, `reveal.py`, `reveal_screen.py`, `save.py` | Player notes, post-game analysis and saved games |
| Replays | `replay.py`, `make_replay.py`, `explain_caesar.py`, `replays/` | Step through recorded real AI games on the game's own screens |
| Model connection | `llm.py` | Provider calls, response handling and simulated replies |
| Live-AI tryouts | `try_interview.py`, `try_island.py`, `play_island.py` | Small, cheap runs of Caesar's interviews and Island Time with the real AI |
| Evaluation | `evaluate.py`, `blind_role_test.py`, `ml_baseline.py`, `judge_check.py`, `compare_memory.py` | Gameplay metrics, personality tests, ML baseline and grounding experiments |

### Information boundaries and reliability

- Contestants get restricted views, never the full game state.
- Private Island Time and partner conversations are visible only to their participants; being in the same room does not give access to someone else's private chat. The one exception is an eliminated human in the jury box, who can invisibly watch a room or listen in on a pair's chat; no contestant's view or memory changes.
- Fire Pit speech is heard by everyone present. Activity notices can show who is talking without exposing what was said.
- Engine actions run on private state snapshots and are committed only when they complete. Session and engine checks prevent overlapping actions and duplicate events.
- Votes exclude ineligible pairs, such as a contestant's own pair and immune pairs. Tied eliminations go to Caesar.
- Phase cards, Click Next navigation and a private pre-vote partner check-in help players understand each moment, without forcing partners to vote the same way.

## Getting started

### 1. Clone and install

```bash
git clone https://github.com/turanyavarri/agent-island.git
cd agent-island
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

On Windows PowerShell, activate the environment with `.venv\Scripts\Activate.ps1` instead.

### 2. Configure a model provider

```bash
cp .env.example .env
```

Set your own provider credentials in `.env`. The live game and every result reported here use Anthropic's Claude (Haiku 5.5 by default). The model layer also supports Groq and Mistral; see `.env.example` for provider and model configuration. Never commit API keys or local environment files.

### 3. Launch the Streamlit application

```bash
python -m streamlit run app.py
```

Choose Quick or Standard and follow the on-screen guide.

### Terminal gameplay

```bash
python game.py --mode quick
python game.py --mode standard
```

## Presenter and testing tools

The welcome screen includes a collapsed **Presenter settings** panel:

| Setting | Purpose |
|---|---|
| Simulated replies (no AI, no tokens) | Exercise the game mechanics without live model calls |
| Class demo: interview me first | Prioritize the human interview for short, interactive demonstrations |

After starting a game, open **Presenter tools** in the sidebar to enable **Producer view (hidden info)**. This exposes internal information for technical inspection and evaluation. Keep it disabled during normal play to avoid spoilers; the toggle is not an access-control mechanism.

For a live demonstration, select Standard, leave simulated replies off and enable the human-first interview. If the model provider is unavailable, start a new simulated game and clearly identify it as simulated. Simulated dialogue and guesses are not evidence of real AI behavior.

The environment-variable equivalents remain available:

```bash
FAKE_AI=1 python -m streamlit run app.py
FAKE_AI=1 python game.py --mode quick
AGENT_ISLAND_DEMO=1 python -m streamlit run app.py
```

Use separate application processes when simultaneously demonstrating different model or interview configurations, because these settings affect process-wide configuration.

## Interactive preview and replays

When no API key is configured, the app runs as an **interactive preview**: simulated replies are switched on and locked, so anyone can try the game at no cost, and a note explains that the dialogue is placeholder text. To show what the real AI actually said, the welcome screen also offers **Quick replay** and **Standard replay**.

A replay is a finished real-AI game you step through checkpoint by checkpoint, on the same screens as a live game, from the human player's point of view: the human's casting card, the interviews, the pairing, the partner strategy chat, **every hour of Island Time** (quiet ones included) with the island map as it was at the end of that hour, the player's notebook, the check-in and the player's ballot, the vote totals and elimination, and the final (pitches, jury, verdict). Previous/Next, a jump menu and the phase strip show where you are; the action buttons are replaced by what the player actually did. A toggle adds the private conversations the human never heard, marked as such, without moving you to another moment. Each checkpoint is an interactive snapshot: the casting board, Caesar's notebook and the player's notebook open from the top bar just as they were at that moment (no partners before the pairing, nobody out before their elimination, no notebook page before it was written). "Transcript" shows every line said so far, in order (moves are on each hour's own screen), and "Reveal (spoilers)" skips ahead. Each replay ends in the same nine-tab reveal as a live game, plus three tabs: the casting board, Caesar's notebook and the player's own notebook, shown in full.

Everything comes from the saved record: lines from the dialogue log, votes, immunity and eliminations from the round history, the jury's vote from `jury_votes`, and the map from the action notices (every move is saved with where the person came from). Both official replays saved the rooms at the end of every hour (`room_snapshots`), so their maps are the recorded ones; for a recording without them, the map is rebuilt from the move notices, and a room that was never recorded is marked as such instead of guessed. The Quick replay follows Julia as a finalist; in the Standard replay she goes out in the last elimination and joins the jury for the final vote. Playback uses the saved dialogue, decisions and explanations and makes no new model calls, so watching costs nothing.

## Post-game reveal

The final reveal separates the player-facing experience from technical inspection. Explore its nine tabs to discover:

- Official human-identity guesses and the secret victory outcome.
- Hidden contestant personalities.
- How contestants felt about the human, including colored relationship bars and descriptive labels.
- Private conversations the player missed.
- Popularity across rounds.
- Player impressions compared with actual contestant opinions.
- Player predictions compared with Caesar's.
- Original partner preferences and whether they were granted.
- **Behind the host's desk:** Discover why Caesar made key decisions throughout the game (the pairs, Standard's immunity pick, his secret bet on who would go home, each jury spokesperson), through post-game explanations grounded in the information available to him at each decision. They are kept apart from what Caesar actually said and decided on the show, which the replay and transcript show as it happened; for a tie-break, the explanation is the reason he gave on air.

The relationship views translate internal numerical scores into readable descriptions. Producer view retains technical information for analysis. Saved game records support further evaluation.

## Maintainer documentation

<details>
<summary><b>Making replays and deploying the preview</b></summary>

### Making a replay

To turn a finished real game into the replay for its mode:

```bash
python make_replay.py games/<game id>/game_2026-12-19_23-45-12.json
git add replays/
```

`make_replay.py` refuses unfinished games and simulated games, and leaves out debug-only fields (token counts, prompt checks, each agent's private copy of what it heard). A replay contains everything the human typed (name, bio, fun fact, chats and notebook answers), so only use a game you are happy to share.

Live games write Caesar's post-game explanations when they finish. For a recording that doesn't have them yet, add them before making the replay (this needs live AI and your API key; `--redo` rewrites explanations that are already there):

```bash
python explain_caesar.py games/<game id>/game_2026-12-19_23-45-12.json
```

### Deploying the preview

The public preview runs on [Streamlit Community Cloud](https://share.streamlit.io) from this repository: main file `app.py`, no API keys in its secrets, and `AGENT_ISLAND_PREVIEW = "1"` in its secrets (Streamlit passes top-level secrets to the app as environment variables). Either one keeps it in preview mode; the flag is also checked at every model call, so the deployed app can't make a paid request even if a key were added by mistake. Deploying requires admin access to the repository.

- **After pushing changes, reboot the app** (Manage app → ⋮ → Reboot). Streamlit reruns `app.py` after a push but can keep older copies of the other modules loaded, which shows up as a missing-function error until the reboot.
- **Shared settings.** The simulated-replies switch (`llm.FAKE_AI`) is one setting per server process. The preview forces it on, so every visitor gets simulated replies; when running locally, don't mix live and simulated games on one server. The class-demo "interview me first" option is saved on each game, not on the server.

</details>

## Testing and research evaluation

We distinguish deterministic system correctness, AI behavior and human usability. Simulated tests exercise mechanics without establishing the quality of live model behavior.

### Automated system testing

```bash
FAKE_AI=1 python -m unittest
```

The suite (533 tests at the time of writing) covers game progression, voting, conversation scheduling, information boundaries, response validation, Caesar's interviews and memory, avatars, saved records and Streamlit integration. The Streamlit tests play full Quick and Standard games through the app's real forms with simulated replies; they check that the system works, not the quality of live AI replies. Some integration tests need the UI dependencies installed.

### What each kind of validation shows

| Validation | What it establishes | What it does not |
|---|---|---|
| Automated tests | Specified software behavior works, including full games through the real app forms | The quality of live AI replies |
| Live-AI evaluations | How generated behavior performs under controlled conditions | Generality beyond the sampled scenarios and games |
| Human playtesting | Whether people understand and enjoy the game | Statistically controlled usability results |

### Gameplay evaluation

```bash
python evaluate.py games --output games/code-evaluation.json
```

The evaluator analyzes saved game records for relationships, voting, host prediction accuracy, private dialogue routing, potential disclosures, human guesses, undetected victories and valid completion. Lexical disclosure checks flag potential issues for manual review rather than proving information leakage.

### Personality distinguishability

`blind_role_test.py` asks an LLM judge to identify anonymized contestant dialogue among the seven personality archetypes.

> **When these were measured.** All live-AI results in this section (personality, in-character behavior and Caesar's memory) come from runs on December 7, 2026, with the prompts and profiles of that time. Later prompt changes, including contestants' full-history memory, were not re-evaluated, so the results describe that version of the system.

#### Results (December 2026 run)

Each version of the profiles generated six lines per contestant (one per fixed scenario: Fire Pit small talk, an open question, being accused, a private vote question, an emotional disclosure and a personal question) in three trials, with names masked. Claude Haiku 5.5, the project default, both generated and judged. The game uses the **+fields** version.

| Profiles | Single line (n = 126 per version) | Six lines together (n = 21) | Word-pattern ML baseline, single line (better classifier) |
|---|---:|---:|---:|
| Original | 67% | 76% | 53% |
| + everyday rewrites | 80% | 100% | 70% |
| **+ depth fields (game)** | **83%** | **100%** | **72%** |
| + shared guidelines (full) | 82% | 100% | 71% |

Random chance is 1 in 7 (~14.3%).

- **The rewrites made the characters substantially easier to tell apart.** Single-line accuracy rose from 67% to 83% (two-proportion z ≈ 3.0, p ≈ 0.002; approximate, since lines from the same character are not fully independent).
- **The rewrites fixed the characters that had blurred together.** With the original profiles, Taylor (Strategist) was identified only 28% of the time, usually mistaken for the Observer; with the game's profiles, 72%. Selena (Villain) rose from 44% to 83%.
- **The final guidelines added no further distinguishability** (82% vs 83%), which supports the game's use of the +fields version.

**Second-model judge.** Because Haiku both wrote and judged the lines, we re-judged the same 504 lines with Claude Sonnet 5.5 (a different model, but from the same family, so it may share some of Haiku's biases):

| Profiles | Haiku judge | Sonnet judge |
|---|---:|---:|
| Original | 67% | 75% |
| + everyday | 80% | 77% |
| + fields (game) | 83% | 83% |
| full | 82% | 84% |

A second model also scored the game's version at 83%. Sonnet is a stronger reader of the original profiles, so the improvement it measures is smaller (+8 points, 75% → 83%; p ≈ 0.09 on its own). Both judges found improvements in distinguishing the same characters: with Sonnet, Taylor rose from 22% to 72% and Selena from 56% to 94%.

**ML baseline.** `ml_baseline.py` trains two classic classifiers on word and character n-grams, in plain Python: nearest centroid on TF-IDF vectors, and multinomial Naive Bayes on raw counts. Both use leave-one-scenario-out splits so a test scenario is never seen in training. Both classifiers are reported:

| Profiles | Nearest centroid | Naive Bayes |
|---|---:|---:|
| Original | 53% | 48% |
| + everyday | 70% | 64% |
| + fields (game) | 72% | 72% |
| full | 70% | 71% |

The ML column in the first table is whichever classifier scored higher for that version; for the full version that is Naive Bayes (71%), while nearest centroid scored 70%.

The best classifier reaches 53% → 72%, well above chance (p < 10⁻¹⁸), so part of the improvement is in surface language: the rewritten characters have recognizable verbal habits. The LLM judge stays 10–14 points ahead in every version, which suggests contextual cues may contribute to distinguishability beyond word choice. For example, Zayn (Observer) is identified 94% of the time by the judge but only 17% by the classifier, while Justin (Paranoid) is 18/18 for the classifier thanks to distinctive verbal habits. The classifier most often confuses Dylan with Taylor; the judge most often mistakes Dylan for the Charmer and Taylor for the Observer, so the two methods rely on different signals. The two methods use different information (the judge reads personality descriptions; the classifier learns from roughly 105 example lines), so the gap is suggestive rather than conclusive.

These are LLM-judged results with fixed scenarios and a judge that may share a model family with the generator. Distinguishability does not establish grounding or gameplay quality. Every generated line and judgment is saved in `logs/` when you run the scripts; those raw logs stay on the machine that ran them and are not in this repository, so the commands below reproduce the procedure rather than our exact files.

```bash
python blind_role_test.py --trials 3
python blind_role_test.py --rejudge logs/blind_role_test_<run>.json
python ml_baseline.py logs/blind_role_test_<run>.json --output logs/ml_baseline.json
```

### In-character behavior and grounding

```bash
python judge_check.py games/eval --output logs/judge_report.json
```

This script samples actual contestant dialogue, asks an LLM judge to score personality fit on a 1–5 scale and checks for invented game events using the contestant's authorized history.

**Result (two real Standard games, 36 sampled lines):** average personality fit **3.89 / 5**, with 69% of lines scoring 4 or 5. Three lines (8.3%) were flagged for referring to an event the speaker had no record of: one factual mix-up (a contestant placed a private chat at the Fire Pit when it happened at the Beach) and two vague scene details ("the two who keep glancing at each other", "how they hold a glass"). The one-game pilot scored 3.94 / 5 with 1 of 18 lines flagged. With 4–8 lines per character, per-character averages are not meaningful yet.

These invented details come from the model filling a gap when it lacks a fact. Since this check, each contestant's memory has come to include the moves and private-chat starts it saw (who pulled whom aside, and where), but the check has not been rerun. A natural next step is to rerun it and to apply the same kind of code check used for Caesar's citations to contestant lines.

### Caesar's memory evaluation

```bash
python compare_memory.py --matched games/eval --repeats 2 --output logs/matched_memory.json
python compare_memory.py --games 2
```

The matched evaluation replays elimination announcements on identical historical input with retrieval enabled and disabled. It records callbacks, evidence identifiers, checked citations and grounded/invented verdicts. The judge is blinded to the condition; unmatched lines and unusable verdicts are reported separately. Paired summaries exclude comparisons with unusable verdicts.

The full-game comparison is exploratory: different games can evolve differently, so it is not a controlled ablation. Speaker-name callbacks are a proxy for attribution, not verified attribution. The judge receives a bounded public transcript and may miss relevant evidence in long games.

These experiments require real model calls.

**Result (two real Standard games, 4 elimination scenarios × 2 repeats, 8 matched pairs):**

| | Retrieval on | Retrieval off |
|---|---:|---:|
| Judged grounded in a real earlier event | 8/8 | 0/8 |
| Judged to invent an event | 0/8 | 0/8 |
| Citations that passed the code check | 8/8 | — |
| Automatic callback detector (4+ quoted words, strict proxy) | 2/8 | 0/8 |

In every matched pair, the retrieval-on announcement was grounded and the retrieval-off one was not; without retrieval, Caesar did not invent events but made no specific reference at all (8/8 judged "no reference"). Retrieval therefore added grounded specificity without adding invention. The automatic callback detector, which only counts four or more words in a row quoted from something a contestant said in public, caught 2 of the 8 grounded announcements: Caesar usually paraphrases, or refers to events rather than quoting them, so the detector is a strict lower bound and the judge's verdict is the better measure of grounding. Treating each of the 8 runs as a pair, a sign test gives p ≈ 0.004; but the runs reuse 4 scenarios, so the cautious scenario-level result is 4/4 (p = 0.06). The one-game pilot found the same pattern (4/4 vs 0/4). This is still a small study, and more games are needed before claiming a general effect.

### Human playtesting

Playtesting with friends and family drove much of the game's design, not just its interface. Watching people play changed:

| Area | What players ran into | What we changed |
|---|---|---|
| Conversation pacing | Private chats felt cut off across hours | Each private chat plays out within one hour |
| Island Time | Turns and remaining actions were confusing | One action per hour, with a status bar showing moves and chats left |
| Learning the rules | Too much to absorb up front | Rules taught when they matter (progressive disclosure): How to Play cards, phase cards and Caesar's helping hand |
| Elimination | Players didn't realize voted-out pairs become the jury | Jury explained up front, with juror-specific guidance |
| Staying invested | Elimination felt like the end | The secret human win still counts after elimination, and eliminated players vote as jurors |
| The jury box | As a juror, Island Time was a row of "Watch next hour" clicks with almost nothing to see | Jurors pick a room each hour and hear everything said there, and can listen in on one pair's strategy chat and one pair's check-in each round, all invisibly, so the jury vote rests on what they saw |
| Human–AI teamwork | Finalists weren't sure what to say; partners voted without talking | The AI partner privately suggests a pitch; a private pre-vote check-in |
| Telling characters apart | Hard to tell who's who at a glance | Pixel avatars for every character, plus your own at casting |
| Agents' picture of the game | Agents still treated a player as immune a round after her immunity ended, and talked about eliminated players | Every contestant gets a summary of the current game state (who is still in, who is on the jury, who is immune this round) before each line |
| The reveal | Numerical relationship scores were hard to read | Words and visuals instead of numbers, with navigation that points to every tab |

The guide we give playtesters, with what to try and the feedback questions, is in [docs/PLAYTESTING.md](docs/PLAYTESTING.md).

Human playtesting finds experience problems; the automated suite keeps fixes from breaking what already works. These are qualitative design improvements, not a controlled usability study.

## Limitations and future directions

| Limitation | Possible next step |
|---|---|
| Lexical retrieval can miss semantic matches | Embedding-based or hybrid retrieval |
| Citation checks confirm references, not every claim | Claim-level evidence verification |
| LLM judges may share biases with the generator (partly addressed: a second-model Sonnet re-judge also scored the game's profiles at 83%) | Human raters |
| Small samples (two real games for the memory and consistency checks) | More games and held-out scenarios |
| Full-history prompts grow with the game, raising context length, token cost and latency | Summarized or hierarchical long-term memory, or retrieval over each contestant's own history |
| Handcrafted action weights | Learned social strategies, for example reinforcement learning, rewarded for staying in character as well as winning |
| Live play depends on provider latency and cost | Caching, batching and model routing |
| Qualitative playtesting | Structured usability studies |

**Responsible use.** The seven archetypes are fictional behavioral models for a game, not clinical or psychological assessments. Deception and persuasion happen inside the game, between the simulated characters and with the human player, who knows it's a game. Saved games can contain players' own answers, so `games/` and `logs/` are kept out of the repository; the two replays in `replays/` are curated games published on purpose, with the player's consent.

## Contributors

Agent Island was built collaboratively by three Rutgers IEEE ML/AI Fellows. The three of us developed the concept together, with overlapping contributions across design, implementation, integration and testing.

| | **Primary areas** |
|---|---|
| **Turanya** | Island Time concept, Streamlit interface, model integration and core reveal views |
| **Julia** | Game design, multi-agent AI, experimental evaluation, playtest redesigns and public release |
| **Bella** | Game engine, state management, information boundaries, gameplay evaluation and automated testing |

### Turanya: Island Time concept, Streamlit interface and model integration

- Came up with the initial Island Time concept and contributed to the game design.
- Built the Streamlit application on top of the engine's step-by-step game loop: session-state-driven screens for the island map, player and producer views, the welcome flow, How to Play, one-at-a-time interviews, result cards and jury rooms, with Click Next pacing that reveals the feed one line at a time.
- Built the model layer (`llm.py`): one interface over Claude, Groq and Mistral (the live game runs on Claude); call timeouts and rate-limit backoff that honors provider retry hints; per-call-type output caps; recovery for empty or cut-off replies (retry with more room, then keep only whole sentences); per-function token logging; and an offline simulated-reply mode that runs the whole game with no API key.
- Built the reveal screen's core views: winners, secret roles, relationship bars, missed chats, popularity and the player-versus-Caesar comparison.
- Built the human player's actions and inputs (`human.py`) and saved game records (`save.py`).
- Ran playtests, including the recorded demo game used for the final evaluation.

### Julia: Game design, multi-agent AI, research and public release

- Expanded the shared game concept by developing its rules, phases and social mechanics, including Island Time's clock and per-round action limits, send-home voting, partner wishes, the jury, the final and the two complementary victory conditions.
- Built the contestant AI (`agents.py`): seven psychological profiles, personality-weighted behaviors, information-scoped prompts, complete word-for-word conversational memory, persistent personal notepads, evolving interpersonal opinions and validated reflection, voting and human-identification decisions.
- Built Caesar (`host.py`, `caesar_memory.py`): episodic RAG using plain-Python TF-IDF and cosine-similarity retrieval with code-checked evidence citations; personalized interviews, preference-weighted pairing, risk-ranked immunity, secret predictions and tie-break decisions.
- Designed and ran the personality and memory evaluations: blind seven-way classification (chance 14.3%, n = 126 lines per version; 67% → 83% single-line accuracy after iterative rewrites), traditional ML baselines with leave-one-scenario-out splits, LLM-judged consistency and invented-event checks, and a matched, judge-blinded retrieval ablation. Audited and corrected information leaks involving positional ordering, bio writing style and giveaway names.
- Ran playtests before and after Demo Day and implemented redesigns informed by both her own and Turanya's playtesting: one-hour private chats, partner pitch suggestions, pre-vote check-ins, phase guidance, descriptive reveal views and customizable pixel-art avatars.
- Extended gameplay after Demo Day with an interactive jury box, randomized casting, personalized contestant introductions and AI-decided private chat walkouts. Refined the interface with expressive stage headings, hour indicators, outcome-specific celebrations, expanded reveal views and a cohesive welcome-to-finale experience.
- Led the public release: developed chronological checkpoint replays with historical map reconstruction and paced transcripts and notebooks; recorded and curated two complete live-AI games; integrated the simulated preview; added API cost safeguards, improved session isolation, corrected edge cases and expanded regression and integration coverage.
- Wrote the original AI-to-engine adapters, player-facing wording, demo and presenter modes, and project documentation. Redesigned the README with visual branding, gameplay screenshots, research highlights and clearer evaluation, reproducibility and deployment documentation.

### Bella: Game engine and system engineering

- Built the deterministic game engine (`game.py`, `island.py`, `round_flow.py`, `island_engine.py`): game state, turn scheduling and phase progression as a resumable step loop that pauses for player input.
- Made AI-dependent steps transactional: actions run on a staged copy of the state and commit only on success, so a failed or retried model call never leaves a partial result, and retries reuse decisions already made.
- Implemented pairing, immunity, ballot validation, elimination, Caesar-decided ties and the jury final, plus partner wishes, human detection and per-round opinion snapshots that feed the reveal.
- Built popularity-weighted turn order (`popularity.py`): validated AI opinion scores become sampling weights, drawn without replacement so every contestant acts exactly once per beat.
- Enforced information boundaries in the engine: per-agent private views, participant-only private conversations and jury visibility rules; unified the AI adapters across terminal and Streamlit play.
- Built the gameplay evaluator (`evaluate.py`) and much of the automated regression suite, including isolating offline tests from live model calls.

All three of us shared integration, debugging, playtesting, testing and preparing the final demonstration. Agent Island is the result of these complementary and overlapping contributions, and the project depends on each of these areas.

## Project status

The integrated project includes playable Quick and Standard modes, a Streamlit interface, terminal gameplay, presenter tools, post-game analysis, evaluation scripts and a public preview with replays of real AI games. The team presented Agent Island at the IEEE ML/AI Demo Day in December 2026. The reported research findings are preliminary, and further live-model evaluation and human usability studies remain future work.
