"""
casting_board.py - the data behind the casting board (Julia's data, Turanya's screen).

Three uses of the same data, so nothing is fetched twice and no AI call is made:
  - During the interviews: one big DOOR per contestant, revealed one at a time
    ("Coming up" doors are blank: no name until they walk on stage).
  - After the interviews: the CASTING BOARD, one compact card per contestant that the
    player can scan in seconds: name, partner, status, Caesar's one-line read, latest activity.
  - The little door icon on each card opens the PROFILE: their whole interview, Caesar's full
    notebook card, what you've seen them do around the island (by round), and any private
    lines between them and you.

    cards = casting_board(state, names, shown=lines_on_screen)
    # names: services["names"]. shown (required): every line on screen so far, in order, feed
    # lines and Island Time notices. Pass casting_board.EVERYTHING only where nothing is paced.

Positions never move: cards follow the interview order, fixed for the whole game, and
eliminated contestants stay on the board with their original partner.

What the board never carries: secret roles (not even as keys), scores, confessionals,
guesses, partner wishes, Caesar's predictions or immunity reasoning, or private chats the
player wasn't in. It's an allowlisted projection of player-facing data; the words inside
(dialogue, Caesar's notes) are still covered by the game's usual output checks.
"""

from game import HUMAN_NAME, PUBLIC_CAESAR_MOMENTS, format_pairs, show

STATUS_TEXT = {
    "coming_up": "Coming up", "on_stage": "On stage", "introduced": "Introduced",
    "you": "That's you", "your_partner": "Your partner", "active": "Still in",
    "immune": "Immune this round", "finalist": "Finalist", "on_jury": "On the jury",
}
FINAL_PHASES = {"final_pitches", "jury_deliberation", "jury_vote", "final_result", "final_guesses", "finished"}


def human_out_since(state):
    """The round the human was voted out in, or None if they're still playing."""
    for past in state.get("round_history") or []:
        if HUMAN_NAME in (past.get("eliminated") or []):
            return past.get("round")
    return None


def human_can_see(state, notice):
    """One rule for the feed and the board, judged AT THE TIME of each notice: the human saw it
    if they were there, or if they were already in the jury box (which sees every notice from the
    round after their elimination on). Becoming a juror never unlocks what they missed earlier.
    Team decision (Sat): jurors see every notice (who moved, who started talking), never chat contents."""
    if HUMAN_NAME in (notice.get("visible_to") or []):
        return True
    out_since = human_out_since(state)
    return out_since is not None and (notice.get("round") or 0) > out_since


def _partners(state):
    """Everyone's partner for the whole game: current pairs plus pairs already voted out."""
    pairs = list(state.get("pairs") or [])
    for past in state.get("round_history") or []:
        pairs.extend(past.get("pairs") or [])
    return {a: b for pair in pairs if len(pair) == 2 for a, b in (tuple(pair), tuple(pair)[::-1])}


def _clock(state, notice):
    hour = 12 + int(notice.get("clock") or 0)
    return f"{hour - 12 if hour > 12 else hour} pm"


EVERYTHING = "everything"  # casting_board(..., shown=EVERYTHING): no pacing (tests, terminal game)


def _norm(line):
    return " ".join(str(line).split())


class _Reader:
    """What the player has actually read. Two tests for everything on the board:
    AUTHORIZED (were they allowed to witness it?) and REVEALED (has it reached their screen?).

    Lines are matched WHOLE ("Selena: I agree." never matches inside "Abel: I agree with Selena.")
    and counted by occurrence: the 2nd time a line was said is only revealed once it's on screen
    twice. The screen shows lines strictly in order, so that's enough without event IDs."""

    def __init__(self, shown):
        if shown is EVERYTHING:
            self.lines = None
        elif isinstance(shown, (list, tuple)):
            self.lines = [_norm(line) for line in shown]
        else:
            raise ValueError("Pass shown= the lines on screen so far, or casting_board.EVERYTHING.")

    def read(self, line, nth=1):
        """Has the nth occurrence of this exact line reached the screen?"""
        if self.lines is None:
            return True
        if not line:
            return False
        return self.lines.count(_norm(line)) >= nth

    def read_inside(self, text, nth=1):
        """Only for text EMBEDDED in a longer line (a pair's line inside Caesar's pairing announcement)."""
        if self.lines is None:
            return True
        if not text:
            return False
        text = _norm(text)
        return sum(text in line for line in self.lines) >= nth


def _pair_label(pair, names):
    return f"{show(pair[0], names)} & {show(pair[1], names)}"


def _partner_revealed(state, role, partner_of, names, reader):
    """A partnership shows once ITS pairing is on screen: the combined announcement, or that
    pair's own card line (Turanya shows one card per pair from state["pairing_lines"])."""
    partner = partner_of.get(role)
    if partner is None:
        return False
    # pairing_lines and the numbered pair list follow the ORIGINAL pair order; state["pairs"]
    # shrinks at each elimination, so use round 1's pairs once they're recorded
    history = state.get("round_history") or []
    pairs = [tuple(p) for p in (history[0].get("pairs") if history else None) or state.get("pairs") or []]
    announcement = state.get("pairing_announcement")
    if (announcement and reader.read("Caesar: " + announcement)) or (pairs and reader.read(format_pairs(pairs, names))):
        return True
    lines = state.get("pairing_lines") or []
    for i, pair in enumerate(pairs):
        if role in pair and i < len(lines) and reader.read_inside(lines[i], lines[:i + 1].count(lines[i])):
            return True
    return False


def _eliminated_revealed(state, role, names, reader):
    """Voted out AND that pair's own "ELIMINATED: A & B" line has been read. Tracked per pair,
    so round 2's elimination can't show early just because round 1's line is on screen."""
    for past in state.get("round_history") or []:
        pair = past.get("eliminated") or []
        if role in pair and len(pair) == 2:
            return reader.read(_eliminated_line(pair, names))
    return False


def _eliminated_line(pair, names):
    return "ELIMINATED: " + _pair_label(pair, names)  # the engine's own feed line, exactly


def _immune_revealed(state, role, names, reader):
    """Immune from the moment "Game: IMMUNITY: A & B" is on screen until THAT round's
    elimination is on screen, even though the engine clears immune_pairs earlier."""
    rounds = [(past.get("pairs") or [], past.get("immune_pairs") or [], past.get("eliminated"))
              for past in state.get("round_history") or []]
    rounds.append((state.get("pairs") or [], state.get("immune_pairs") or [], None))
    for pairs, immune, out in rounds:
        for i in immune:
            if type(i) is int and 0 <= i < len(pairs) and role in pairs[i]:
                if not reader.read("Game: IMMUNITY: " + _pair_label(pairs[i], names)):
                    continue
                if out and len(out) == 2 and reader.read(_eliminated_line(out, names)):
                    continue  # that round is over on screen too
                return True
    return False


def _activity(state, role, names, reader):
    """What the player saw this contestant do, oldest first: [{"round", "time", "text"}].
    Authorized (they could see it at the time) and revealed (its notice reached the screen)."""
    import screen_extras
    rows, seen_count = [], {}
    for notice in state.get("action_notices") or []:
        if not human_can_see(state, notice):
            continue
        text = screen_extras.notice_line(notice, names)
        seen_count[text] = seen_count.get(text, 0) + 1  # which occurrence of this exact notice
        if role not in (notice.get("people") or []):
            continue
        if reader.read(text, seen_count[text]):
            rows.append({"round": notice.get("round"), "time": _clock(state, notice), "text": text})
    return rows


def _card_read(entry, name):
    """Caesar's one line for the board. His observation; if the role-word filter took that out,
    his storyline; if nothing of his note survived, say so rather than leave the card blank."""
    entry = entry if isinstance(entry, dict) else {}
    return entry.get("observation") or entry.get("storyline") or f"Caesar is keeping his read on {name} to himself."


def _interview_lines(state):
    """Each contestant's interview lines with the occurrence number of each line, counted in
    interview order across everyone, so a repeated line knows it's the 2nd one said."""
    logs, counts, out = state.get("interview_log") or {}, {}, {}
    for role in state.get("interview_order") or []:
        out[role] = []
        for line in logs.get(role, []):
            counts[line] = counts.get(line, 0) + 1
            out[role].append((line, counts[line]))
    return out


def interview_on_stage(order, logs, seen):
    """For the interview screen: (who's on stage, how many of their lines are shown), or None.
    It's the latest contestant whose FIRST line (their "Hi, I'm <name>", unique because it has
    their name) is on screen; their lines are then counted in order from that point. Matching
    Caesar's reaction instead picked the wrong person when he said the same thing twice."""
    seen = [str(line) for line in seen or []]
    started = [role for role in order if logs.get(role) and logs[role][0] in seen]
    if not started:
        return None
    current, log = started[-1], logs[started[-1]]
    start = max(i for i, line in enumerate(seen) if line == log[0])
    count = 0
    for line in seen[start:]:
        if count < len(log) and line == log[count]:
            count += 1
    return current, count


def _gameplay_status(state, role, names, reader, lines):
    """The game status alone. Relationships (you, your partner) are separate fields.
    A door stays closed until its first interview line is ON SCREEN, whatever phase the
    engine has already reached."""
    first = (lines.get(role) or [None])[0]
    if first is None or not reader.read(*first):
        return "coming_up"
    if state.get("phase") in ("name", "opening", "intro"):
        order = state.get("interview_order") or []
        current = state.get("turn_index", 0)
        return "on_stage" if order.index(role) == current and state.get("phase") == "intro" else "introduced"
    if role in (state.get("eliminated") or []) and _eliminated_revealed(state, role, names, reader):
        return "on_jury"
    if (state.get("phase") in FINAL_PHASES and role not in (state.get("eliminated") or [])
            and all(reader.read(_eliminated_line(past["eliminated"], names))
                    for past in state.get("round_history") or [] if len(past.get("eliminated") or []) == 2)):
        return "finalist"  # only once the last elimination is on screen, not when the engine gets there
    return "active"


def casting_board(state, names, shown):
    """One card per contestant, in the fixed interview order. [] before the interviews start.
    shown (required): every line on the player's screen so far, IN ORDER (feed lines and the
    Island Time notices), as plain strings; or EVERYTHING for no pacing. Nothing appears on a
    card before its line has been shown, counted occurrence by occurrence."""
    order = list(state.get("interview_order") or [])
    reader = _Reader(shown)
    partner_of = _partners(state)
    lines = _interview_lines(state)
    cards = []
    for role in order:
        status = _gameplay_status(state, role, names, reader, lines)
        hidden = status == "coming_up"
        name = show(role, names)
        intro = (state.get("interview_self_intros") or {}).get(role)
        log = [line for line, nth in lines.get(role, []) if reader.read(line, nth)]
        card = (state.get("caesar_notebook") or {}).get(role)
        mine = lines.get(role) or []
        # Caesar's card is saved with his reaction, the last line of the interview
        interview_read = bool(mine) and len(log) == len(mine)
        reaction_read = isinstance(card, dict) and interview_read
        noted = interview_read and role in (state.get("caesar_notebook") or {})
        partner = partner_of.get(role) if _partner_revealed(state, role, partner_of, names, reader) else None
        immune = status == "active" and _immune_revealed(state, role, names, reader)
        activity = _activity(state, role, names, reader)
        latest = activity[-1] if activity else None
        after_interviews = state.get("phase") not in ("name", "opening", "intro")
        cards.append({
            # no "role" key: the internal keys ARE the secret roles ("Villain")
            "name": None if hidden else name,
            "initial": None if hidden else name[:1],
            # relationships and game status are separate, so "your partner" can also be immune
            "is_you": role == HUMAN_NAME and not hidden,  # closed doors all look the same
            "your_partner": partner == HUMAN_NAME,
            "partner": show(partner, names) if partner else None,
            "status": "immune" if immune else status,
            "status_text": STATUS_TEXT["immune" if immune else status],
            "immune": immune,
            "finalist": status == "finalist",
            "on_jury": status == "on_jury",
            # the glance: one line from Caesar, one line of what you last saw them do
            "read": _card_read(card, name) if noted and not hidden else None,
            "latest": (f"Round {latest['round']} · {latest['time']} · {latest['text']}" if latest
                       else ("No recent sightings" if after_interviews and not hidden else None)),
            # the profile, behind the little door icon
            "profile": None if hidden else {
                "intro": intro if intro and log and log[0].endswith(intro) else None,
                "interview": log,  # the four lines, as far as the player has read them
                "caesar": ({k: card[k] for k in ("observation", "storyline", "aside") if card.get(k)}
                           if reaction_read else None),  # never the saved quote
                "activity": _by_round(activity),
                "with_you": _with_you(state, role, names, reader) if role != HUMAN_NAME else [],
            },
        })
    return cards


def _by_round(activity):
    rounds = []
    for row in activity:
        if not rounds or rounds[-1]["round"] != row["round"]:
            rounds.append({"round": row["round"], "items": []})
        rounds[-1]["items"].append({"time": row["time"], "text": row["text"]})
    return list(reversed(rounds))  # newest round first


def _with_you(state, role, names, reader, limit=12):
    """Private lines the player and this contestant shared (partner chat, private chats),
    only the ones that have reached the player's screen."""
    them, you = show(role, names), show(HUMAN_NAME, names)
    lines, said = [], {}
    for row in state.get("dialogue_log") or []:
        listeners = row.get("listeners") or []
        if HUMAN_NAME not in listeners:
            continue
        line = f"{row['speaker']}: {row['text']}"  # the whole line, speaker and all, as the feed shows it
        said[line] = said.get(line, 0) + 1  # which occurrence the player heard
        if row.get("scope") == "private" and role in listeners and row.get("speaker") in (them, you):
            if reader.read(line, said[line]):
                lines.append(line)
    return lines[-limit:]  # the screen should call this "Recent conversations": it's the latest few

def notebook_cards(state, names, shown):
    """Caesar's notebook panel, with the SAME pacing as the board, newest card first.
    A card appears once that contestant's whole interview (ending with Caesar's reaction) is on
    screen, counted occurrence by occurrence, so a reused reaction can't open a later card.
    "referenced" marks the cards behind Caesar's latest public decision ON SCREEN (pairing,
    elimination, tie-break), not the latest one the engine has generated.
        [{"name", "is_you", "keeping_quiet", "observation", "storyline", "aside", "referenced"}]"""
    reader = _Reader(shown)
    notebook = state.get("caesar_notebook") or {}
    lines = _interview_lines(state)
    used = set(_referenced_ids(state, reader))
    cards = []
    for role in state.get("interview_order") or []:
        if role not in notebook:
            continue
        mine = lines.get(role) or []
        if not mine or not all(reader.read(line, nth) for line, nth in mine):
            continue
        entry = notebook[role] or {}
        cards.append({
            "name": show(role, names),  # never the hidden role
            "is_you": role == HUMAN_NAME,
            "keeping_quiet": not entry,
            **{k: entry.get(k) for k in ("observation", "storyline", "aside")},  # never the saved quote
            "referenced": bool(entry) and entry.get("id") in used,
        })
    return list(reversed(cards))


def _referenced_ids(state, reader):
    """The notebook ids cited by the latest public Caesar decision whose line is on screen."""
    said, latest = {}, []
    by_line = {}
    for trace in state.get("caesar_trace") or []:
        if trace.get("moment") in PUBLIC_CAESAR_MOMENTS and trace.get("line"):
            by_line.setdefault(_norm("Caesar: " + trace["line"]), []).append(trace.get("cited") or [])
    if reader.lines is None:  # nothing paced: the latest public decision, in the order it happened
        public = [t.get("cited") or [] for t in state.get("caesar_trace") or []
                  if t.get("moment") in PUBLIC_CAESAR_MOMENTS and t.get("line")]
        return public[-1] if public else []
    for line in reader.lines:
        if line in by_line:
            said[line] = said.get(line, 0) + 1
            cited = by_line[line]
            latest = cited[min(said[line], len(cited)) - 1]
    return latest


# ---------- Caesar's helping hand: one line of help for wherever the player is ----------

def _names_list(names_):
    names_ = list(names_)
    return names_[0] if len(names_) == 1 else ", ".join(names_[:-1]) + " and " + names_[-1]


def helping_hand(state, names, idea_index=0):
    """One line of help from Caesar for the screen the player is on, from PUBLIC information only:
    the map (rooms and who's talking), the player's own moves and chats, the pairs and the ballot.
    Never secret roles, opinion scores, guesses, confessionals or private chats. No AI call.
    Show it when it's the player's turn or a phase card is open, so it matches the screen.
    idea_index: which partner-chat question to suggest (rotate it). Returns a string, or None."""
    from show_words import HELPING_HAND_TIPS as TIPS, PARTNER_COACHING, is_last_call
    phase = state.get("phase")
    me = HUMAN_NAME
    nm = lambda role: show(role, names)
    partner = next((b for a, b in (tuple(p) for p in (state.get("pairs") or [])) if a == me), None) or \
        next((a for a, b in (tuple(p) for p in (state.get("pairs") or [])) if b == me), None)
    partner_name = nm(partner) if partner else "your partner"
    voted_out = me in (state.get("eliminated") or [])
    finalist = not voted_out and phase in FINAL_PHASES

    if phase in ("name", "opening", "intro"):
        return TIPS["interviews_yours"] if state.get("waiting_for") == "intro" else TIPS["interviews"]
    if phase == "pairing":
        return TIPS["pairing_unknown"]  # never name the partner before the announcement is on screen
    if phase == "partner_chat":
        return TIPS["partner_chat"].format(partner=partner_name,
                                           idea=PARTNER_COACHING[idea_index % len(PARTNER_COACHING)])
    if phase in ("island_hour", "talk"):
        if voted_out:
            return TIPS["jury_box"]
        return _island_help(state, names, partner, TIPS, is_last_call)
    if phase == "notebook":
        return TIPS["notebook"]
    if phase == "confessionals":
        return TIPS["confessionals"].format(partner=partner_name) if not voted_out else TIPS["jury_box"]
    if phase == "vote_huddle":
        return TIPS["partner_huddle"].format(partner=partner_name)
    if phase == "vote":
        if voted_out:
            return TIPS["jury_box"]
        pairs = [tuple(p) for p in state.get("pairs") or []]
        immune = {i for i in state.get("immune_pairs") or [] if type(i) is int}
        options = [f"Pair {i + 1} ({nm(a)} & {nm(b)})" for i, (a, b) in enumerate(pairs)
                   if me not in (a, b) and i not in immune]
        listed = options[0] if len(options) == 1 else ", ".join(options[:-1]) + " or " + options[-1] if options else "no one"
        return TIPS["vote"].format(options=listed, partner=partner_name)
    if phase in ("elimination", "round_end"):
        return TIPS["vote_results"]
    if phase == "final_pitches":
        return TIPS["final_pitches"] if finalist and partner else TIPS["final_pitches_juror"]
    if phase == "jury_deliberation":
        return TIPS["deliberation"] if voted_out else TIPS["deliberation_finalist"]
    if phase == "jury_vote":
        return TIPS["jury_vote"] if voted_out else TIPS["jury_vote_finalist"]
    if phase in ("final_result", "final_guesses", "finished"):
        return TIPS["end"]
    return None


def _island_help(state, names, partner, TIPS, is_last_call):
    me = HUMAN_NAME
    nm = lambda role: show(role, names)
    beats = (state.get("settings") or {}).get("beats", 4)
    rooms = state.get("rooms") or {}
    room = next((r for r, people in rooms.items() if me in people), None)
    convo = next((c for c in state.get("convos") or [] if me in (c.get("people") or [])), None)
    if convo and convo.get("status") == "pending":  # an invitation, not a chat yet (even in the final hour)
        if convo["people"][0] == me:
            return TIPS["you_invited"].format(other=nm(convo["people"][1]))
        return TIPS["invited"].format(other=nm(convo["people"][0]))
    if is_last_call(min(state.get("clock", 0), beats - 1), beats):
        return TIPS["last_call"]
    if convo:
        others = [nm(p) for p in convo["people"] if p != me]
        return TIPS["in_chat"].format(other=_names_list(others))
    here = [p for p in rooms.get(room, []) if p != me]
    moves = (state.get("moves_left") or {}).get(me, 0)
    chats = (state.get("convos_left") or {}).get(me, 0)
    move_text = f"{moves} move{'s' if moves != 1 else ''}"
    partner_room = next((r for r, people in rooms.items() if partner in people), None) if partner else None
    after = (" " + TIPS["partner_where"].format(partner=nm(partner), room=partner_room)
             if partner_room and partner_room != room else "")
    seats = (state.get("settings") or {}).get("fire_pit_seats")
    # only rooms you could actually walk to now: not here, and not a full Fire Pit
    open_rooms = [(r, len(p)) for r, p in rooms.items() if r != room
                  and not (r == "Fire Pit" and seats is not None and len(p) >= seats)]
    busiest = max(open_rooms, key=lambda x: x[1], default=(None, 0))
    if not moves:
        where = TIPS["no_moves"]
    elif busiest[1]:
        where = TIPS["busiest"].format(room=busiest[0], count=busiest[1], moves=move_text)
    else:
        where = TIPS["moves_left"].format(moves=move_text)
    if room == "Fire Pit":
        quiet = not any(row.get("room") == "Fire Pit" and row.get("round") == state.get("round")
                        and row.get("clock") == state.get("clock") for row in state.get("dialogue_log") or [])
        if here and quiet:  # the contestants here chose not to speak this hour: help the player open
            return TIPS["fire_pit_quiet"].format(people=_names_list(nm(p) for p in here)) + after
        if here:
            return TIPS["fire_pit_people"].format(people=_names_list(nm(p) for p in here)) + after
        return TIPS["fire_pit_alone"].format(where=where) + after
    busy = {p for c in state.get("convos") or [] for p in c.get("people") or [] if me not in (c.get("people") or [])}
    free = [p for p in here if p not in busy]
    taken = [p for p in here if p in busy]
    # who you could invite: the engine's own rule (island.can_invite), the same one behind the buttons,
    # so the tip and the Your Turn box can't disagree (one chat per pair per round, reservations...)
    if "_island" in state and "players" in state:
        import island
        invitable = [p for p in here if island.can_invite(state, me, p, leaving=True)]
    else:  # a bare test state with no engine schedule
        invitable = free if chats else []
    if invitable:
        return TIPS["can_chat"].format(people=_names_list(nm(p) for p in invitable),
                                       verb="is" if len(invitable) == 1 else "are",
                                       chats=f"{chats} invitation{'s' if chats != 1 else ''}") + after
    if not moves and not chats:
        return TIPS["nothing_left"]
    if free and not chats:  # company, but no invitations left
        return TIPS["here_no_invites"].format(people=_names_list(nm(p) for p in free),
                                              verb="is" if len(free) == 1 else "are", where=where) + after
    if free:  # company you can't invite (you've had your chat with them this round)
        return TIPS["here_met"].format(people=_names_list(nm(p) for p in free),
                                       verb="is" if len(free) == 1 else "are", where=where) + after
    if taken:  # company, but they're already paired up
        return TIPS["here_busy"].format(people=_names_list(nm(p) for p in taken),
                                        verb="is" if len(taken) == 1 else "are", where=where) + after
    return TIPS["alone_can_move"].format(room=room, where=where) + after
