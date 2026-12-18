# Agent Island v1.0 · playtesting guide

Thanks for playtesting! You play the one hidden human among AI contestants. Your two goals: reach the end with your partner and win the jury vote, and never be named as the human.

## How to play

| Option | How | AI replies |
|---|---|---|
| **Online preview** | Open [agent-island.streamlit.app](https://agent-island.streamlit.app) and choose **Play Quick** or **Play Standard** | Simulated (placeholder dialogue, no AI) |
| **Live game** | Run it locally with an API key ([Getting started](../README.md#getting-started)) | Real AI contestants |
| **Recorded replays** | **Quick replay** / **Standard replay** on the welcome screen | Real recorded games, read-only |

- **Quick:** 6 contestants, one elimination. **Standard:** 8 contestants, two eliminations, so it takes longer.
- Use a laptop or desktop browser at full window size. The game was checked at 1280×720 up to 1920×1080. On narrow screens the layout stacks, but that was checked much less.
- Each browser tab is its own game. **Don't refresh the page mid-game:** it goes back to the welcome screen and the game is lost.

## What we'd like you to try

1. Play one full game to the reveal without asking anyone for help.
2. During Island Time, try every kind of action at least once:
   - move to another room;
   - invite someone to a private chat;
   - stay where you are;
   - spend an hour at the Fire Pit and talk (or pass) when it's your turn to speak.
   Each hour is the same two steps: everyone takes a turn, then everyone talks. Your moves and
   invitations left are in the strip at the top; the **Round rules** board under the map explains the
   rules. On your turn, read **The Island's Read on You** and Caesar's helping hand, and open
   **Room history** (it's free). Open **Feed** too: it's your own record of the game, by phase and hour.
3. Open **Rules**, **Cast**, **Notebook** and **Feed** in the middle of typing a message, then close them.
4. Use Caesar's suggested prompts in a partner chat.
5. Afterwards, look through the reveal's discoveries.

## Please write down

- Any moment you didn't know what to do next, or what a button would do.
- Anything that looked broken: text cut off, overlapping, a button that did nothing, an error box.
- How long the game took, and which screen and window size you were on.
- If you can, a screenshot.

## Feedback questions

1. How clear were the goals (survive with your partner, stay hidden)? (1–5)
2. Was it clear what each Island Time action costs (your turn, a move, an invitation), and when you could talk? (1–5)
3. Did the AI contestants feel like distinct personalities? Which stood out?
4. Did anyone seem to suspect you? Did you change how you talked because of it?
5. Which part of the reveal was most interesting? Which part did you skip?
6. What was the most confusing moment?
7. Would you play again? Quick or Standard?

## Known issues in v1.0

- The online preview uses simulated replies, so contestants repeat stock lines. That is expected, and isn't the AI you'd meet in a live game.
- The two recorded replays come from before the Kitchen became the Hot Tub, so they show the Kitchen.
