# Agent Island

**One human hides among AI contestants on a reality show, and wins by charming the jury or by never getting caught.**

<!-- Screenshot goes here once the final screens are in. -->

Agent Island is an LLM-powered multi-agent social strategy game inspired by reality television. A human player enters an island alongside autonomous AI contestants, each with a distinct personality, motivations, psychological tendencies, and social strategy.

Hosted by Caesar, the game explores how personality, relationships, trust, and deception influence decision-making in a dynamic social environment.

## Project Overview

Agent Island combines interactive gameplay with an exploration of AI character development and emergent social behavior.

Our central research question is:

> Does incorporating psychological backstories, internal contradictions, and character-specific behavioral guidance improve the distinguishability of LLM-driven agents in a multi-agent social simulation?

The project examines character consistency, relationship-driven decision-making, social deduction, and the ability of autonomous agents to maintain distinct identities throughout an evolving game.

## Core Features

- Seven psychologically differentiated AI contestants
- An AI host responsible for interviews, pairing, announcements, and strategic decisions
- A host with memory: Caesar keeps a notebook from the interviews and searches it (plus what was said in public) before he pairs, eliminates or breaks a tie, so his callbacks are grounded in real moments. The human gets to peek at it, since they're outnumbered
- Dynamic relationships, individual memories, and evolving opinions
- Public discussions and private conversations
- Popularity-weighted turn ordering
- Strategic voting, immunity, and pair eliminations
- Human identity detection and an alternative secret victory condition
- Jury deliberation and final voting
- Post-game analytics and saved game records
- Interactive Streamlit interface and terminal gameplay

## Game Modes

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

Both modes use the same underlying game engine and core gameplay rules.

## Technical Architecture

Agent Island separates AI-generated behavior from deterministic game mechanics. The language model generates dialogue, reflections, and strategic decisions, while the engine enforces valid actions, voting eligibility, conversation limits, and game progression.

| Component | Files | Responsibility |
|---|---|---|
| AI contestants | `agents.py` | Personality design, dialogue, memory, and decision-making |
| AI host | `host.py` | Interviews, pairing, announcements, and host decisions |
| Game engine | `game.py`, `round_flow.py`, `island.py`, `island_engine.py` | Game state, scheduling, rules, and progression |
| Integration | `adapters.py` | Connects AI functions to the shared game engine |
| Social dynamics | `popularity.py` | Relationship-based turn ordering |
| Player interface | `app.py`, `human.py`, `show_words.py` | Streamlit, terminal interaction, and player-facing guidance |
| Records and analytics | `notebook.py`, `reveal.py`, `reveal_screen.py`, `save.py` | Private player notes, post-game analysis, and saved records |
| Model connection | `llm.py` | Language model communication and response handling |
| Evaluation | `evaluate.py`, `blind_role_test.py` | Gameplay metrics and character distinguishability |

### Information Boundaries

Contestants receive restricted views of the game rather than unrestricted access to its complete state. Private conversations, individual memories, opinions, and hidden decisions are separated from public information.

Structured game records support post-game analysis and evaluation of these information boundaries.

## Getting Started

### 1. Clone the repository

```bash
git clone https://github.com/turanyavarri/agent-island.git
cd agent-island
```

### 2. Create a virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
python -m pip install -r requirements.txt
```

### 4. Configure the environment

For live AI gameplay, create a local environment file:

```bash
cp .env.example .env
```

Configure the required model credentials using `.env.example` as a reference.

Never commit API keys or local environment files.

## Running the Game

### Streamlit Interface

```bash
python -m streamlit run app.py
```

### Terminal

Quick mode:

```bash
python game.py --mode quick
```

Standard mode:

```bash
python game.py --mode standard
```

### Offline Testing Mode

Agent Island supports simulated AI responses for development and testing without paid model calls.

```bash
FAKE_AI=1 python -m streamlit run app.py
```

Or:

```bash
FAKE_AI=1 python game.py --mode quick
```

## Testing and Evaluation

### Automated Testing

```bash
FAKE_AI=1 python -m unittest
```

The automated test suite covers game progression, voting rules, conversation scheduling, information boundaries, model-response validation, Caesar's interviews and memory, saved records, and Streamlit integration.

Tests use simulated model responses and do not require live API calls. The suite includes the actual Quick and Standard web forms and the reveal screen.

### Gameplay Evaluation

```bash
python evaluate.py games --output games/code-evaluation.json
```

The gameplay evaluator analyzes saved records for:

- Relationship scores and voting behavior
- Host prediction accuracy
- Private dialogue audience routing
- Potential information disclosures
- Differences between real and simulated model runs
- Correct structured human guesses, undetected wins, and valid game completion
- Recorded normalized pairing, ballot, and guess validity (after helper-owned retries)

Lexical disclosure checks are treated as indicators for manual review rather than definitive evidence of information leakage.

### Character Evaluation

`blind_role_test.py` evaluates whether AI contestants can be distinguished through anonymized dialogue across different levels of personality development.

**Results:** an AI judge read anonymized dialogue and guessed which of the 7 personalities said it.

| Dialogue shown to the judge | Rewritten characters | Original characters | Chance |
| --- | --- | --- | --- |
| One line at a time | 84% | 62% | 14% |
| Six lines together | 100% | | 14% |

Character distinguishability, gameplay behavior, and system correctness are evaluated separately.

### AI-judge checks and Caesar's memory

These use real AI calls, so run them on your own machine with your `.env` (never with `FAKE_AI=1`).

```bash
python judge_check.py games --output logs/judge_report.json   # in-character score and invented events
python compare_memory.py --games 2                             # exploratory: whole games with memory on vs off
python compare_memory.py --matched games/memory_on --repeats 2 # controlled: same moment, memory on vs off
```

`judge_check.py` samples lines each AI contestant really said and asks a judge AI how well each fits the personality (1 to 5) and whether it claims a game event that never happened, using only what that contestant had heard.

`compare_memory.py` measures Caesar's elimination and tie-break lines: how often he calls back to something a contestant really said in public, how often that callback also names the speaker (a proxy, not verified attribution), his checked citations, and a judge's grounded vs invented verdict.
- **Matched** (the headline result): for every elimination in saved real games, Caesar announces it twice on identical input (same transcript up to that moment, same notebook, same pair), once with retrieval on and once off. Only retrieval changes, and results are paired per scenario.
- **Full games** (exploratory): separate games with retrieval on and off. Each game goes its own way, so this compares whole games, not a controlled ablation. The pairing is reported separately, because it gets Caesar's notebook directly either way.

The judge only sees what was said in public before the line (interviews always included) and never knows which condition a line came from. Lines that can't be placed in the transcript are reported as unmatched, never judged. Unusable judge replies are counted separately, never guessed. Paired results leave out any pair where either judge reply was unusable, and say how many were left out. `--output` also saves every scenario (both announcements, verdicts, evidence ids, fallbacks) for reading examples. The judge sees at most 220 earlier public lines (the first 80 and the latest 140), so in a long game a callback to the middle can be judged without its source; the report counts how often that happened. These are small samples judged by a language model: evidence, not proof.


## Engine reliability and pre-vote chats

I advance each engine action on a private state snapshot and commit it only after the
whole action succeeds. Concurrent callbacks cannot enter the engine together. The web
runner also shares one session gate across Next, Skip, timers and full reruns. Failed
or interrupted actions leave the public state intact; a private completed pairing
draft is retained if only its announcement failed. Model retries do
not publish partial pairings or announcements. An optional revision check rejects
stale callers. A retry may generate a new model response, but it cannot duplicate a
committed question, pairing or elimination.

I show regular elimination results in this order: vote totals, tie notice if needed,
Caesar's tie-break reason if needed, Caesar's farewell, then ELIMINATED.

I reuse the four-line private pair chat for an optional pre-vote check-in (`vote_huddle`).
AI pairs participate too. The human can skip the whole exchange or stop the remaining
lines. The check-in costs no Island Time allowance, reaches only that pair, and never
forces matching ballots. It follows the AI confessionals and precedes the vote.

## Contributors

Agent Island was developed collaboratively by three AI Fellows in Rutgers University's IEEE ML/AI Club.

- **Bella** — Game engine architecture and development, gameplay mechanics, relationship and popularity systems, state management, information privacy, system reliability, automated testing, and gameplay evaluation.

- **Julia** — Multi-agent AI engineering, psychological character modeling, AI host development, LLM orchestration, experimental design and character evaluation, creative direction, collaborative gameplay and systems design, UX collaboration, primary playtesting, and technical integration.

- **Turanya** — Original game concept, collaborative gameplay design, Island Time concept, UI/UX design, Streamlit architecture and development, player interaction, model integration, and application integration.

## Project Status

Agent Island is currently in active development. Additional evaluation results, gameplay demonstrations, and technical documentation will be added following final integration and playtesting.
### Elimination tie and ballot regression

I added an exact 3-3 ordinary elimination regression. Every tied elimination now
requires Caesar's decision, including clients without the human-detection feature.
A missing host pauses without eliminating anyone. The count_votes convenience
function also rejects unresolved ties rather than choosing randomly.
Terminal single and ranked ballots display one-based pair numbers and translate
them back to the existing internal indices. Own and immune pairs remain excluded.
Public totals use names, for example `Pair 1 (Abel & Dylan): 2 votes`.

### Private partner wishes

I connected the human partner-wish choice after the interviews and before Caesar pairs
the contestants. The terminal accepts a numbered contestant or `skip`; the web form
offers named contestants and No preference. The choice is optional and saved in
`player_partner_wish`. Existing saved choices are reused. Julia's published AI wish
function collects the other choices, and Caesar can consider all of them without being
required to grant them. Wishes and reasons stay out of contestant views and the public
transcript. The final reveal has a Partner wishes tab showing each wish and whether it
was granted. This uses the documented end-of-game reveal; it adds no mid-game reveal
twist, re-pairing rule or extra announcement model call.


### Jury activity visibility

I aligned terminal activity notices with the casting board's existing visibility rule.
After elimination, the player sees notices from subsequent rounds; previously hidden
notices do not become available later. The map keeps all four rooms visible for jurors,
showing locations and who is talking, without exposing private dialogue or enabling
player actions. Casting board button and displayed-notice history remain screen-side
integration tasks.


### Demo navigation and casting board

I made Click Next the only playback mode and removed timed fragments, Skip and the
player-facing test/producer controls. Each guided phase pauses at a mandatory Caesar
card before the engine proceeds, including phases without public dialogue and the
Last Call checkpoint inside Island Time. Cards show the phase title, Your job and
the applicable rules. Caesar's Helping Hand uses the published public-information
helper, without another model call.

I moved Island Time dialogue beside the map and actions, removed empty input-phase
feed panels, and kept avatar colors tied to the original cast. The top-bar Casting
board shows paced cards and expandable profiles, with only revealed dialogue and
activity notices actually displayed to the player. Seen notices stay available after
scrolling or changing rounds. A committed step's feed is recovered after a rerun
without re-generating its announcement. Simulated Quick and Standard browser tests
acknowledge the major phase cards and finish through the actual forms; a human
playtest is still needed to assess clarity and real provider delays.


### Participant-only private conversations

I enforce participant-only Island Time conversations even when a legacy saved setting
says `private_visibility=room`. Being in the same private room never grants access
to another pair's words. Dialogue-context requests reject unauthorized listeners,
and partner/pre-vote chats restrict the audience to their two participants even if
a caller supplies a wider audience. Fire Pit room-wide speech remains public to
people present, and the map can show who is talking without exposing their dialogue.
Start a new game after updating; this cannot remove already leaked words from an
old game's memories or notes.
