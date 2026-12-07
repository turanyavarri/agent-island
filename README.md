# Agent Island

**Seven AI contestants. One human. Can you fool them all?**

Agent Island is an LLM-powered multi-agent social strategy game inspired by reality television. A human player competes alongside autonomous AI contestants with distinct personalities, motivations, memories and social strategies. Hosted by Caesar, the game combines alliances, deception, relationship-driven decisions and jury voting with an investigation of AI character development and contextual memory.

Developed by three AI Fellows in Rutgers University's IEEE ML/AI Club.

## Project overview

Our central research question is:

> Does incorporating psychological backstories, internal contradictions and character-specific behavioral guidance improve the distinguishability of LLM-driven agents in a multi-agent social simulation?

We also investigate how individualized experiences, evolving relationships and retrieval-augmented generation (RAG) support contextual behavior in a shared social environment. The project combines generative AI with deterministic game orchestration, structured evaluation and human playtesting.

## Gameplay

1. **Casting and interviews:** Answer casting questions, share a fun fact and participate in a personalized interview with Caesar. Meet the AI contestants and privately express a partner preference.
2. **Pairing:** Caesar forms permanent pairs using initial impressions and preferences. Partners share a goal but retain individual motivations.
3. **Island Time:** Navigate the island, form alliances, observe public interactions and initiate private conversations. Each contestant receives one turn per hour; movement and private conversation allowances apply across the round. A move uses a turn, and a full private chat normally consists of four alternating lines within one hour.
4. **Reflection and voting:** Contestants update their opinions, make private human-identity guesses, consult their partners and vote to eliminate a pair. Standard mode includes first-round immunity.
5. **The final:** Eliminated contestants join the jury. The remaining two pairs pitch their case, and individual jurors vote to send one pair home; the other pair wins. A human finalist can receive a private pitch suggestion from their AI partner; an eliminated human participates as a juror.
6. **The reveal:** Discover hidden personalities, suspicions, relationship changes, missed conversations and the outcome of the secret human mission.

### Two paths to victory

- **Pair victory:** Convince the jury that your pair deserves to win.
- **Secret human victory:** Remain unidentified in every official AI guess, including final guesses. A successful secret victory overrides the pair outcome and can be achieved even after elimination. Public accusations alone do not count as official guesses.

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

Both modes use the same underlying engine.

## AI design

### Psychological character modeling

The seven Standard-mode contestants are designed around distinct psychological motivations rather than superficial speaking styles.

| Contestant | Archetype | Central motivation |
|---|---|---|
| Abel | Charmer | Belonging and approval |
| Selena | Villain | Power and control |
| Dylan | Loyalist | Loyalty and devotion |
| Hailey | Chaos Agent | Stimulation and entertainment |
| Justin | Paranoid | Security and self-preservation |
| Zayn | Observer | Independence and autonomy |
| Taylor | Strategist | Achievement and competence |

Character profiles incorporate backstories, desires, fears, contradictions and behavioral tendencies. Personality-weighted action selection and relationship-dependent decisions help agents pursue different social strategies without scripting a fixed outcome.

### Individualized contestant memory

Each contestant receives an information-scoped view of the game, including interactions they were authorized to hear, personal reflections and evolving relationship opinions. Dialogue prompts preserve cast introductions and a bounded window of recent experiences. Agents can use these experiences when speaking, forming strategies and advising their partners.

Contestant memory is distinct from Caesar's retrieval system: contestants use their own scoped history and notes rather than a shared global RAG store.

### Caesar's episodic RAG

Caesar retrieves relevant evidence from his interview notebook and public game history. The retrieval layer uses TF-IDF and cosine similarity to select relevant memories, supplies evidence identifiers to the model and checks returned citation identifiers against the retrieved set.

This supports contextual announcements, elimination commentary and tie-break explanations. Pairing also uses the interview notebook directly. The human can consult a notebook of public observations to help navigate the social environment.

Retrieval is intended to improve grounding, not guarantee factual accuracy. Citation identifier checks do not independently establish that every generated claim is supported by its cited evidence.

## Technical architecture

Agent Island separates generative behavior from deterministic rules. LLMs generate character dialogue, reflections and strategic responses; the engine manages legal actions, game state, scheduling, voting eligibility and progression.

```mermaid
flowchart TD
    UI[Streamlit or terminal interface] <--> E[Deterministic game engine]
    E <--> A[AI adapters]
    A <--> C[Contestant agents]
    A <--> H[Caesar host]
    M[Individual histories, notes and opinions] --> C
    R[Public episodic retrieval and interview notebook] --> H
    C <--> L[LLM provider layer]
    H <--> L
    E --> S[Saved game records]
    S --> V[Reveal and evaluation]
```

| Component | Files | Responsibility |
|---|---|---|
| Contestant AI | `agents.py` | Psychological profiles, dialogue, reflections, memory and decisions |
| Host AI and retrieval | `host.py`, `caesar_memory.py` | Interviews, pairing, host decisions and episodic RAG |
| Game engine | `game.py`, `round_flow.py`, `island.py`, `island_engine.py` | State, scheduling, rules and progression |
| Integration | `adapters.py` | Connects AI functions to engine hooks |
| Social dynamics | `popularity.py` | Relationship-based turn ordering |
| Player interface | `app.py`, `human.py`, `show_words.py`, `casting_board.py`, `screen_extras.py` | Streamlit, terminal interaction, casting board and player guidance |
| Records and reveal | `notebook.py`, `reveal.py`, `reveal_screen.py`, `save.py` | Player notes, post-game analysis and saved records |
| Model connection | `llm.py` | Provider communication, response handling and simulated replies |
| Evaluation | `evaluate.py`, `blind_role_test.py`, `judge_check.py`, `compare_memory.py` | Gameplay metrics, personality evaluation and grounding experiments |

### Information boundaries and reliability

- Contestants receive restricted views instead of unrestricted access to the complete game state.
- Private Island Time and partner conversations are restricted to their participants; sharing a room does not grant access to another private conversation.
- Fire Pit speech is available to people present. Activity notices can reveal who is interacting without exposing private dialogue.
- Engine actions are staged on private state snapshots and committed after successful completion. Session and engine gates help prevent overlapping actions and duplicate committed events.
- Voting excludes ineligible pairs, including a contestant's own pair and immune pairs. Tied eliminations require Caesar's decision.
- Guided phase cards, Click Next navigation and a private pre-vote partner check-in help players understand their role without forcing partners to vote identically.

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

Set your own provider credentials in `.env`. The project supports Anthropic, Groq and Mistral; see `.env.example` for provider and model configuration. Never commit API keys or local environment files.

### 3. Launch the Streamlit application

```bash
python -m streamlit run app.py
```

Select Quick or Standard and follow the guided instructions.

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

## Post-game reveal

The final reveal separates the player-facing experience from technical inspection. Explore its eight tabs to discover:

- Official human-identity guesses and the secret victory outcome.
- Hidden contestant personalities.
- How contestants felt about the human, including colored relationship bars and descriptive labels.
- Private conversations the player missed.
- Popularity across rounds.
- Player impressions compared with actual contestant opinions.
- Player predictions compared with Caesar's.
- Original partner preferences and whether they were granted.

The relationship views translate internal numerical scores into readable descriptions. Producer view retains technical information for analysis. Saved game records support further evaluation.

## Testing and research evaluation

We distinguish deterministic system correctness, AI behavior and human usability. Simulated tests exercise mechanics without establishing the quality of live model behavior.

### Automated system testing

```bash
FAKE_AI=1 python -m unittest
```

The suite covers game progression, voting, conversation scheduling, information boundaries, response validation, Caesar's interviews and memory, saved records and Streamlit integration. Streamlit app tests play Quick and Standard games through the real forms using simulated replies. Some integration tests require the installed UI dependencies.

### Gameplay evaluation

```bash
python evaluate.py games --output games/code-evaluation.json
```

The evaluator analyzes saved game records for relationships, voting, host prediction accuracy, private dialogue routing, potential disclosures, human guesses, undetected victories and valid completion. Lexical disclosure checks flag potential issues for manual review rather than proving information leakage.

### Personality distinguishability

`blind_role_test.py` asks an LLM judge to identify anonymized contestant dialogue among the seven personality archetypes.

#### Earlier reported results (not re-verified)

| Dialogue shown to judge | Original profiles | Rewritten profiles | Random chance |
|---|---:|---:|---:|
| One line | 62% | 84% | ~14.3% |
| Six lines together | Not reported | 100% | ~14.3% |

The reported single-line result represents a **22-percentage-point improvement**. These are preliminary project-reported results from an earlier LLM-judged evaluation, not re-verified. The supporting logs and sample sizes are not included in the repository; both the single-line and six-line results should be treated as unverified until the original logs are recovered or the experiment is rerun. Character distinguishability does not establish overall intelligence, grounding or gameplay effectiveness. The results should be interpreted in light of sample size, iterative profile tuning and possible judge bias.

```bash
python blind_role_test.py --trials 3
```

### In-character behavior and grounding

```bash
python judge_check.py games --output logs/judge_report.json
```

This script samples actual contestant dialogue, asks an LLM judge to score personality fit on a 1–5 scale and checks for invented game events using the contestant's authorized history.

### Caesar's memory evaluation

```bash
python compare_memory.py --matched games --repeats 2 --output logs/matched_memory.json
python compare_memory.py --games 2
```

The matched evaluation replays elimination announcements on identical historical input with retrieval enabled and disabled. It records callbacks, evidence identifiers, checked citations and grounded/invented verdicts. The judge is blinded to the condition; unmatched lines and unusable verdicts are reported separately. Paired summaries exclude comparisons with unusable verdicts.

The full-game comparison is exploratory: different games can evolve differently, so it is not a controlled ablation. Speaker-name callbacks are a proxy for attribution, not verified attribution. The judge receives a bounded public transcript and may miss relevant evidence in long games.

These experiments require real model calls. The matched comparison has not yet been completed using real saved games. No quantitative RAG improvement is claimed here without verified comparative results.

### Human playtesting

Human playtesting informed clearer phase instructions, Island Time action guidance, jury onboarding, private pitch assistance and more readable post-game relationship feedback. These are qualitative design improvements, not a controlled usability study.

## Limitations and future directions

- LLMs can produce hallucinations, inconsistent behavior or imperfectly grounded explanations.
- Contestant memory and judge context are bounded; lexical retrieval can miss semantic matches.
- Live gameplay depends on provider availability, latency and token costs.
- Preliminary LLM-judged experiments need larger samples, held-out scenarios and independent human evaluation.
- Future work includes stronger retrieval and grounding, more sophisticated relationship modeling and broader usability studies.

## Contributors

Agent Island was developed collaboratively by three Rutgers IEEE ML/AI Fellows. Contributions overlap across design, implementation, integration and testing; the following describes each member's primary areas of ownership.

- **Turanya — Original concept, interface and model integration.** Originated Agent Island and the Island Time concept; developed the Streamlit application and player interaction layer, integrated LLM providers, and contributed to collaborative gameplay design and application integration.
- **Julia — Game design, multi-agent AI and research.** Expanded the game structure, rules, phases and social mechanics, including the jury and final experience; developed psychological character profiles, contestant dialogue and decision-making, individualized memory, AI host behavior and Caesar's episodic RAG; designed and implemented AI evaluation and validation workflows; led human playtesting, player guidance and UX refinements, and contributed to technical integration.
- **Bella — Game engine and system engineering.** Developed the deterministic engine, state management, turn scheduling and phase progression; implemented pairing, immunity, voting, elimination and jury mechanics, relationship/popularity systems, information boundaries and reliability safeguards; contributed automated regression tests and code-level system verification.

## Project status

The integrated project includes playable Quick and Standard modes, a Streamlit interface, terminal gameplay, presenter tools, post-game analysis and evaluation scripts. The team is preparing its final demonstration. The reported research findings are preliminary, and further live-model evaluation and human usability studies remain future work.
