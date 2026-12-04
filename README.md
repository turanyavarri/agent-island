# Agent Island

A reality-show game with a human player, AI contestants, and Caesar as host.
Quick uses six contestants; Standard uses eight.

## Official terminal entry point

```bash
python game.py --help
```

`python game.py` starts Quick Island Hour using the confirmed team rules:
private conversations are audible only to their participants, and only the
initiator spends a conversation allowance. No policy flags are required.

- `--mode quick` or `--mode standard` selects Island Hour and the matching roster.
- `--private-visibility participants` is the confirmed default.
- `--private-visibility room` remains blocked until the team aligns dialogue prompts.
- `--quota-policy starter` is the confirmed default; only the initiator pays.
- `--quota-policy both` remains an explicit alternative for controlled testing;
  it is not the team's selected gameplay rule.

For a no-cost manual playthrough with simulated model replies:

```bash
FAKE_AI=1 python game.py
```

For Standard, add `--mode standard`. Remove `FAKE_AI=1` only for an intended
live-model playtest with locally configured credentials. Never commit `.env`.
If using the project's virtual environment, replace `python` with `.venv/bin/python`.

The previous terminal flow is an explicit fallback:

```bash
FAKE_AI=1 python game.py --mode classic
```

## Shared setup for Streamlit

The interface can use exactly the same configuration as the terminal:

```python
from game import load_services, new_game, startup_config, step

options = startup_config(mode=selected_mode)
state = new_game(**options)
services = load_services()
```

The shared setup supplies the same participants/starter defaults as the terminal.
Create and retain one state per game, rather than recreating it on every UI rerun.
Call `step(state, services)` until the engine requests human input; pass that input
on the next call. Render only the intended events/player view, never the whole
state, which contains private notes, votes, dialogue and predictions.

Both entry points load Julia's consolidated `adapters.py` through
`game.load_services()` once. `team_adapters.py` has been removed. Do not overlay
a second adapter set in the interface. Host decisions are kept in each game
state; adapters do not maintain a shared prediction cache.

## Dependencies

Install the declared dependencies in the project's virtual environment:

```bash
python -m pip install -r requirements.txt
```

## Verification

```bash
python -m unittest discover -v
```

The offline suite uses simulated model replies, including tests that exercise
the actual published teammate functions and the official Quick/Standard launcher.
It does not require an API key or call a real model. Live-model quality, rate
limits, token usage and the web interface require separate playtesting.

The suite contains 156 checks. The Streamlit forms check runs when `streamlit`
and `pandas` are installed; otherwise it is explicitly skipped. With the full
requirements installed, both Quick and Standard are exercised through the
actual Streamlit forms to a winner and a saved record. No browser rendering
or live-model dialogue quality is asserted by this headless forms test.

Adapter ownership and behavior:
- Julia's functions, personality weights, and original pair numbers are kept.
- Voting passes immunity directly to `agent_vote`; invalid ballots retry once
  before failing explicitly. The engine still performs final validation.
- Reflection/voting use the actor's last 40 heard lines and only its own data.
- A valid hidden batch uses one call. An incomplete batch is filled in order
  with additional individual line calls, so this fallback can increase usage.
- Quick uses the prediction-only host helper. Standard obtains immunity and
  prediction together, validated and stored by the engine per game.

## Tier 1 engine update (latest game rundown)

Quick now uses you, Abel, Selena, Dylan, Hailey and Justin. Standard adds Zayn
and Taylor. Classic retains its earlier roster as a fallback. The names are
fictional show labels; no celebrity biography was added to prompts.

Movement, pull-aside, departure and conversation-end notices now originate in
the engine. The terminal feed and Streamlit history use the same records.
Visibility follows the existing observation rule: participants and people in
the relevant room can see the activity; movement can be seen from either the
origin or destination. Nobody receives remote private dialogue through notices.
These notices are not additional spoken lines and do not use model calls.

### Code-only evaluation

After playing and saving games:

```bash
python evaluate.py games --output games/code-evaluation.json
```

The report stays inside the ignored games folder. It contains counts and event
references rather than dialogue text. Input errors are listed and return exit
code 1; successfully evaluated files still appear in the report.

- Votes: AI first choices are compared with the lowest sum of the two targets'
  relationship scores in that round's snapshot. Own/immune pairs are excluded.
  Forced choices and all-equal scores are separated from informative decisions;
  tied minima have a matching uniform-choice baseline. Missing scores are not
  replaced with zeros. Correlation is not proof of causal influence.
- Predictions: Caesar's predicted pair is compared with that round's eliminated
  pair. Duplicate predictions and rounds without an elimination are excluded.
- Spoilers: role words in Caesar's lines are flagged for manual review, not
  automatically classified as definite disclosures.
- Privacy: new saves have a chronological dialogue/audience log. It checks private
  audience routing and flags five-word phrases later repeated at the Fire Pit
  by someone who had not heard them. This is a heuristic: common language can
  create false positives, paraphrases can be missed, and no semantic proof is
  claimed. Old saves without that log are marked unavailable for privacy checks.
- The report separates real, fake and unknown model modes. Simulated games are
  useful for testing the evaluator, not evidence of real agent quality.

### Opening interviews: connected

The intro phase now uses Julia's published interview functions. Turanya's
existing casting form stores up to three optional phrase choices in
`state["player_picks"]`. The engine builds public bios using
`agents.interview_bio(name, player_picks)` and calls
`host.host_interview_questions(players, bios)` once. Only roster keys and public
bios are passed to that callback; private notes, opinions, confessionals and
personality prompts are never passed by the engine.

Each question is published as a Caesar line in its own engine step. AI answers
come from `agents.agent_interview_answer(name, question)`; the human answers in
the existing intro input. The answer replaces the old introduction, then the
engine proceeds to pairing. The answer card displays the human's actual question.
The published host helper fills missing questions with its existing backups,
and the AI-answer helper falls back to its existing introduction only if needed.

Saved fields are `player_picks`, `player_bio`, `interview_bios`,
`interview_questions`, `interview_asked`, and `intro_answers`. Cached questions
and published-question tracking prevent repeated calls or duplicate questions
while waiting for input. Skipped picks (including the current terminal flow)
use the published mystery bio; no extra mandatory screen was introduced.
`connect_team=False` keeps legacy rule tests and explicit offline integrations
on their old intro callback. A partially supplied interview interface blocks
rather than silently pretending an interview occurred.

### Tier 2 engine update

Island Hour now uses popularity-weighted action ordering on normal beats.
The final beat is a **freeze / wrap-up beat**: no movement, new conversations,
leaving, public speeches or action-input prompts. Existing conversations finish
before reflection. A private one-to-one delivers two alternating lines per beat,
four lines total, so a conversation started on the penultimate beat finishes on
time. Quick freezes on beat 4; Standard freezes on beat 6. Fire Pit still supports
public speeches on earlier beats, but cannot host one-to-one conversations.

Notebook storage and post-game popularity/read/prediction comparison helpers
are implemented; the optional notebook UI and reveal rendering are not connected.
Caesar-selected pairing is now connected through the published host_pick_pairs function.
See [TIER_TWO_HANDOFF.md](TIER_TWO_HANDOFF.md) for the adjustable popularity formula,
helper APIs, integration boundaries and remaining work.

### Final engine check

I connected `host.host_pick_pairs` through the shared adapter set. The picker
receives only active role keys, public transcript and public casting picks.
I validate complete, unique roster coverage and reuse its public announcement;
invalid output falls back to random pairs and the existing announcement helper.
I retain the selected pairs if announcing them needs a retry, so they do not
change between retries. `pairing_status` records which route was used.

I now compute `state["reveal_data"]` after the game reaches `finished`, and the
existing save helper includes it in the record. It contains per-round popularity,
notebook comparisons and both prediction scoreboards. The notebook form/sidebar
and reveal rendering remain Turanya's integration work. I also aligned the rules
cards with the confirmed freeze beat and initiator-only conversation allowance.
See BELLA_FINAL_CHECK.txt for the final ownership-based checklist.
