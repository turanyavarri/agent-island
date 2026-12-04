# Tier 2 engine update

This branch starts from `add4535` on `bella/tier-one-engine`. It does not
include an automatic commit, push, or merge.

## Popularity-weighted action order: connected

At the start of every normal Island Hour beat, sum each target's incoming opinions
from the other **currently active AI contestants**. Exclude eliminated AIs,
self-opinions, and human-authored ratings. Include the human as a target.
These are totals, not averages; this follows the current outline.

For each target:

```
score = sum(other_active_ai_opinions_about_target)
weight = minimum_weight + popularity_scale * (score - lowest_score)
```

Defaults in `game.new_game()`:

```python
state["popularity_policy"] = {
    "minimum_weight": 1.0,
    "popularity_scale": 1.0,
}
```

For scores -4, -3, and 2, weights are 1, 2, and 7. The first pick's chances
are 10%, 20%, and 70%. Remove that pick and sample the remaining contestants
with their original weights until everyone has a turn. All-equal scores give
a uniform order. Increasing `minimum_weight` makes the distribution flatter;
increasing `popularity_scale` favors higher scores. A zero scale is uniform.
The minimum must be positive and the scale nonnegative; both must be finite.

An order is sampled once per normal beat, retained while waiting for human input,
and resampled for the next normal beat. No order or actions are requested in
the final freeze beat. Neither the cast nor the active roster is
reordered. The private `_island.action_order` and the popularity policy are
excluded from contestant views. No extra AI calls are required.

## Confirmed conversation timing and freeze beat: connected

The team confirmed this rule in the uploaded meeting recordings: the last beat
is a freeze / wrap-up beat, regardless of game length. Quick has three normal
beats then freeze beat 4; Standard has five normal beats then freeze beat 6.
The clock still reaches 9:00 pm at the existing scheduled deadline.

- No contestant actions in the final beat: no move, start, leave, public speech,
  or stay prompt. The scheduler skips action selection entirely, including AI
  action callbacks and human action menus. Direct rule calls reject these too.
- Existing private conversations continue. Four alternating lines are delivered
  in two beats, exactly two lines per beat, equally for human and AI participants.
  Human dialogue input is still requested when it is their turn to speak.
- A chat started in the penultimate beat completes its last two lines in the
  freeze beat. The engine finishes all active chats before reflection. There is
  no after-hours extension or automatic truncation of a newly started chat.
- One-to-ones may start only in Beach, Kitchen, or Hammocks. Fire Pit supports
  public speeches on normal beats; its menu never offers one-to-one partners.
- Official visibility and quotas remain participants-only and initiator-only.
  Two lines means two total utterances, not two lines from each participant.

## Notebook storage: helper complete, UI connection pending

`notebook.save_player_notebook(state, answers)` is an **engine-owned proposed
API**, not a claim that a teammate's external API has been agreed. Call at
`phase == "confessionals"`, `turn_index == 0`, after Island Hour's scheduler
reaches `done`, before processing the first confessional. Only an active human
can submit. The UI must pause at this boundary if it displays the form.
There is currently no new mandatory input phase or automatic UI form.

```python
from notebook import save_player_notebook, player_notebook

save_player_notebook(state, {
    "partner_trust": 4,       # Integer 1..5
    "trust_most": "Villain", # Internal active role key, not a show name
    "trust_least": "Loyalist",
    "meet_next": "Paranoid",
    "prediction": 1,          # Current non-immune pair index
})
my_notes = player_notebook(state)
```

Pass `None` to skip the whole form, or `None` in individual fields. A prediction
may include the human's own pair, because this is a prediction, not a ballot.
Resubmission at the same boundary replaces that round's entry. Original pairs
and partner are snapshotted to prevent index drift. Existing full-state saving
includes `player_notebook`. These answers never enter AI views or public events.
Turanya still needs to build/connect the optional untimed form and sidebar.

## Reveal calculations: helper complete, rendering pending

`reveal.build_reveal(state)` rejects unfinished games. It returns:

- `popularity`: each round's totals and competition ranks (ties: 1, 1, 3).
  The active roster is reconstructed from that round's pre-elimination pairs,
  so retained opinion rows from previously eliminated AIs do not count.
- `reads_vs_reality`: the human's saved answers beside each selected AI's
  actual opinion toward the human at the same round's final snapshot.
  Human trust 1..5 and AI feelings -5..5 keep their original scales; there is
  no invented numerical accuracy metric between these different scales.
- `predictions.player` and `predictions.caesar`: correct/assessed counts and
  per-round outcomes, matched to the original pair snapshot. Missing, pending,
  skipped, or duplicate predictions do not inflate the denominator.

Legacy games without opinion snapshots are marked unavailable, not neutral.
Internal role keys are returned; the renderer should map these to show names.
Turanya still owns the reveal screen. Existing private conversation records
remain stored; this helper does not expose them before the end of the game.

## Still pending; do not present as implemented

- Caesar-selected pairing is connected in the final engine follow-up below.
- Interviews/casting bios: now connected; see the interview follow-up below.
- Spotlight and private feelings in shared hidden-dialogue prompts are not
  enabled. The latter still requires a privacy design decision.

Automated tests use local fake services, not paid/live model calls. The team
owns group playtesting; this update does not ask Bella to perform a playthrough.

## Files in this Tier 2 update

Modified: game.py, island.py, island_engine.py, test_island.py, README.md,
BELLA_HANDOFF.txt. Added: popularity.py, notebook.py, reveal.py,
test_popularity.py, test_notebook_reveal.py, test_wrap_up.py, TIER_TWO_HANDOFF.md.
The standalone apply_tier_two_update.py installer is not project source and
should not be committed. No teammate character/host/model source was changed.

Verification: 135 automated tests passed, including actual headless Streamlit
forms for Quick and Standard with simulated model services. No live AI was
called. Eight dedicated wrap-up regressions cover both game lengths, all action
rejections, human replies, simultaneous chats, and exact four-line completion.

## Interview follow-up (base 678bf02)

Published functions are now wired to the intro phase. The existing web picks
screen supplies player_picks, and the answer card displays the actual question.
The engine calls host_interview_questions(players, bios) once using only
interview_bio(name, player_picks) outputs. It publishes each Caesar question
once, then the corresponding human or agent_interview_answer response. There
is no second introduction. Public questions, answers and casting bios are saved.
The terminal uses its existing human input with an empty-picks mystery bio.
Nine interview tests plus all previous tests pass: 144 total. The optional
notebook form/reveal screens remain separate UI work; the pairing follow-up is
now complete below.

## Final engine follow-up

I connected Julia's host_pick_pairs(players, transcript, player_picks) function,
published in c688f53. The shared choose_pairs adapter receives only public data.
I validate the pairs before assigning them and reuse the returned announcement
without another host call. Invalid output uses the existing random fallback.
I store pairing_status and keep the assigned pairs stable during retries.

I also compute reveal_data automatically after the winner is decided and the
phase is finished. The existing save path includes these computed results.
I keep private reads and rankings out of all in-game agent views.

My final check adds test_final_audit.py. The suite now contains 156 checks.
The notebook form/sidebar and reveal screens remain Turanya's work; the data
and validation functions they need are implemented.
