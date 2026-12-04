
# Agent Island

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
| Game engine | `game.py`, `island.py`, `island_engine.py` | Game state, scheduling, rules, and progression |
| Integration | `adapters.py` | Connects AI functions to the shared game engine |
| Social dynamics | `popularity.py` | Relationship-based turn ordering |
| Player interface | `app.py`, `human.py`, `show_words.py` | Streamlit, terminal interaction, and player-facing guidance |
| Records and analytics | `notebook.py`, `reveal.py`, `save.py` | Private player notes, post-game analysis, and saved records |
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
python -m unittest discover -v
```

The automated test suite covers game progression, voting rules, conversation scheduling, information boundaries, model-response validation, saved records, and Streamlit integration.

Tests use simulated model responses and do not require live API calls.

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

Lexical disclosure checks are treated as indicators for manual review rather than definitive evidence of information leakage.

### Character Evaluation

`blind_role_test.py` evaluates whether AI contestants can be distinguished through anonymized dialogue across different levels of personality development.

Character distinguishability, gameplay behavior, and system correctness are evaluated separately.


## Contributors

Agent Island was developed collaboratively by three AI Fellows in Rutgers University's IEEE ML/AI Club.

- **Bella** — Game engine architecture and development, gameplay mechanics, relationship and popularity systems, state management, information privacy, system reliability, automated testing, and gameplay evaluation.

- **Julia** — Multi-agent AI engineering, psychological character modeling, AI host development, LLM orchestration, experimental design and character evaluation, creative direction, collaborative gameplay and systems design, UX collaboration, primary playtesting, and technical integration.

- **Turanya** — Original game concept, collaborative gameplay design, Island Time concept, UI/UX design, Streamlit architecture and development, player interaction, model integration, and application integration.

## Project Status

Agent Island is currently in active development. Additional evaluation results, gameplay demonstrations, and technical documentation will be added following final integration and playtesting.