# Agent Island

A reality-show game with a human player, AI contestants, and Caesar as host.
Quick uses six contestants; Standard uses eight.

## Official terminal entry point

```bash
python game.py --help
```

`python game.py` now selects Quick Island Hour, rather than silently starting
Classic. Two unresolved policies must be explicitly configured before the game
starts. Missing policies produce `SETUP REQUIRED` and exit code 2 before AI setup.

- `--mode quick` or `--mode standard` selects Island Hour and the matching roster.
- `--private-visibility participants` limits private dialogue to its participants.
- `--private-visibility room` remains blocked until the team aligns dialogue prompts.
- `--quota-policy starter` charges only the conversation initiator.
- `--quota-policy both` charges both participants.

Use the team's agreed policies. No default policy is selected. The following
is an example configuration, not a statement that the team approved those rules:

```bash
FAKE_AI=1 python game.py --mode quick --private-visibility participants --quota-policy starter
```

For Standard, change `quick` to `standard`. Remove `FAKE_AI=1` only for an intended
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

options = startup_config(
    mode=selected_mode,
    private_visibility=selected_visibility,
    quota_policy=selected_quota,
)
state = new_game(**options)
services = load_services()
```

Create and retain one state per game, rather than recreating it on every UI rerun.
Call `step(state, services)` until the engine requests human input; pass that input
on the next call. Render only the intended events/player view, never the whole
state, which contains private notes, votes, dialogue and predictions.

The current loader uses `team_adapters.py`. Julia's `adapters.py` also exists;
consolidation is still pending. Do not layer an additional `island_hooks()` call
onto this setup without reviewing which callbacks it overrides.

## Verification

```bash
python -m unittest discover -v
```

The offline suite uses simulated model replies, including tests that exercise
the actual published teammate functions and the official Quick/Standard launcher.
It does not require an API key or call a real model. Live-model quality, rate
limits, token usage and the web interface require separate playtesting.
