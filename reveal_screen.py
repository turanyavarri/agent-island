"""Post-game reveal screen. Nothing from this renderer enters contestant prompts."""


def render(state, names):
    if state.get("phase") != "finished":
        raise ValueError("The reveal is available only after the game finishes.")
    import pandas as pd
    import streamlit as st
    import show_words as words
    from reveal import build_reveal
    data = state.get("reveal_data") or build_reveal(state)
    label = lambda person: names.get(person, person)
    st.header("The reveal")
    st.write(words.PHASE_INTROS["reveal"])
    st.success("Winner" + ("s" if len(state.get("winner") or []) > 1 else "") + ": " +
               " & ".join(label(p) for p in state.get("winner") or []))
    if state.get("jury_winner"):
        st.caption("Jury choice: " + " & ".join(label(p) for p in state["jury_winner"]))
    headings = words.REVEAL_HEADINGS
    tabs = st.tabs([headings["roles"], headings["missed_chats"], headings["relationships"],
                    headings["popularity"], "Your reads", headings["vs_caesar"], headings["fooled"],
                    headings["wishes"]])
    with tabs[0]:
        st.dataframe(pd.DataFrame([{"Contestant": label(p), "Secret role": "Human" if p == "You" else p}
                                   for p in state["cast"]]), hide_index=True, width="stretch")
    with tabs[1]:
        rows = state.get("private_log", []) + state.get("pair_chats", [])
        missed = [c for c in rows if "You" not in c.get("listeners", c.get("people", []))
                  and not c.get("visible_to_player", False)]
        if not missed:
            st.info("There are no recorded conversations you missed.")
        for i, convo in enumerate(missed):
            title = f"Round {convo.get('round', '—')} · " + " & ".join(label(p) for p in convo["people"])
            with st.expander(title):
                for line in convo["lines"]:
                    st.text(line)
    with tabs[2]:
        history = state.get("opinion_history", [])
        if not history:
            st.info("No relationship snapshots were recorded for this game.")
        for row in history:
            st.subheader(f"Round {row['round']}")
            table = {label(a): {label(b): words.relationship_word(score) for b, score in values.items()}
                     for a, values in row["opinions"].items()}
            st.dataframe(pd.DataFrame(table).T.fillna("—"), width="stretch")
    with tabs[3]:
        for row in data["popularity"]:
            st.subheader(f"Round {row['round']}")
            if row["available"]:
                st.dataframe(pd.DataFrame([{"Rank": item["rank"], "Contestant": label(item["player"]),
                                            "Popularity": item["score"]} for item in row["ranking"]]), hide_index=True)
            else:
                st.info("This round has no complete popularity snapshot.")
    with tabs[4]:
        if not data["reads_vs_reality"]:
            st.info("You did not save any notebook reads for this game.")
        for row in data["reads_vs_reality"]:
            st.subheader(f"Round {row['round']}")
            if row["skipped"]:
                st.caption("Notebook skipped.")
                continue
            st.dataframe(pd.DataFrame([{"Question": item["field"].replace("_", " ").title(),
                                        "Your answer": label(item["answer"]) if isinstance(item["answer"], str) else str(item["answer"] or "—"),
                                        "Contestant": label(item["target"]) if item["target"] else "—",
                                        "Their feeling toward you": words.relationship_word(item["feeling_toward_player"])}
                                       for item in row["comparisons"]]), hide_index=True)
    with tabs[5]:
        for person, results in data["predictions"].items():
            st.write(f"{'You' if person == 'player' else 'Caesar'}: {results['correct']} correct out of {results['assessed']} predictions")
        for round_number, ranking in state.get("caesar_rankings", {}).items():
            st.subheader(f"Caesar's round {round_number} ranking")
            pairs = ranking["pairs"]
            for rank, pair_index in enumerate(ranking["ranking"], 1):
                if type(pair_index) is int and 0 <= pair_index < len(pairs):
                    st.write(f"{rank}. " + " & ".join(label(p) for p in pairs[pair_index]))
    with tabs[6]:
        guesses = state.get("human_guesses", [])
        if not state.get("features", {}).get("detection"):
            st.info("Human detection was not enabled in this game.")
        else:
            named = {row["guesser"] for row in guesses if row.get("guess") == "You"}
            st.metric(headings["named_count"], len(named))
            result = state.get("human_named")
            st.write(headings["secret_win_yes"] if result is False else
                     headings["secret_win_no"] if result is True else headings["secret_win_unknown"])
            st.dataframe(pd.DataFrame([{"Round": "Final" if row["kind"] == "final" else str(row["round"]),
                                        "Guesser": label(row["guesser"]), "Guess": label(row["guess"]) if row["guess"] else "Invalid",
                                        "Reason": row["why"]} for row in guesses]), hide_index=True, width="stretch")
    with tabs[7]:
        wishes = data.get("partner_wishes") or state.get("partner_wishes") or []
        if not wishes:
            st.info(headings["wishes_none"])
        else:
            st.write(headings["wishes_intro"])
            st.dataframe(pd.DataFrame([{"Contestant": label(row["wisher"]),
                                        "Wanted": label(row["wish"]) if row.get("wish") else "No answer",
                                        "Why": row.get("why") or "—",
                                        "Granted?": "Yes" if row.get("granted") else "No"}
                                       for row in wishes]), hide_index=True, width="stretch")
