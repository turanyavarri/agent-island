"""Shared steps for the Streamlit tests (not a test file itself).

The welcome screen is two steps now: pick Quick or Standard, then read How to Play
and press "Let's play!". Every UI test starts a game the way a player does."""


def start_from_welcome(at, mode="quick"):
    """From a fresh AppTest page to the name form of a new game."""
    next(b for b in at.button if b.key == f"pick_{mode}").click().run()
    for _ in range(10):
        done = next((b for b in at.button if b.key == "welcome_page_done"), None)
        if done is not None:
            done.click().run()
            return at
        next(b for b in at.button if b.key == "welcome_page_next").click().run()
    raise AssertionError("How to Play never reached Let's play!")