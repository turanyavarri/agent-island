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

The suite contains 94 checks. The Streamlit forms check runs when `streamlit`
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
