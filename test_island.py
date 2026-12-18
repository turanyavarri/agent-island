"""Island Time rules: Take your turn, then Socialize, every hour.

Pins the agreed model: one turn per contestant per hour (stay, move, or start a private chat),
invitations pending until the talking starts (answered by the invitee, refunded if turned down),
a Fire Pit with limited seats and two speaking passes, two messages per contestant per hour,
no special final hour, and the existing privacy, opinion and reflection rules.
"""

from copy import deepcopy
import unittest

import game
import island


NAMES = {"Charmer": "Abel", "Villain": "Selena", "Loyalist": "Dylan",
         "Observer": "Zayn", "Chaos Agent": "Hailey", "Paranoid": "Taylor",
         "Strategist": "Justin"}


def fixture(mode="standard", visibility="participants", quota="starter"):
    state = game.new_game()
    state.update(round=1, pairs=[("You", "Charmer"), ("Villain", "Loyalist"),
                                 ("Observer", "Chaos Agent")])
    island.prepare(state, mode, private_visibility=visibility, quota_policy=quota)
    return state


def place(state, **rooms):
    """Put people in rooms directly (no move used), everyone else at the Beach."""
    for room in island.ROOMS:
        state["rooms"][room] = []
    placed = {person for people in rooms.values() for person in people}
    for room, people in rooms.items():
        state["rooms"][room.replace("_", " ")] = list(people)
    state["rooms"]["Beach"] += [p for p in state["players"] if p not in placed]
    return state


def order(state, *first):
    """Fix this hour's turn order: the named people first, then everyone else."""
    rest = [p for p in state["players"] if p not in first]
    state["_island"]["action_order"] = list(first) + rest


def turn(state, actor, action):
    """Take actor's turn through the scheduler, after everyone before them stays."""
    while True:
        request = island.next_request(state)
        if request["kind"] == "last_call":
            island.announce_last_call(state)
            continue
        if request == {"kind": "action", "actor": actor}:
            island.submit_action(state, actor, action, NAMES)
            return
        if request["kind"] != "action":
            raise AssertionError(f"{actor}'s turn never came: {request}")
        island.submit_action(state, request["actor"], {"kind": "stay"}, NAMES)


def play_hour(state, line=lambda actor, convo: "A line.", answer=True):
    """Finish the current hour: everyone left stays, invitations get `answer`, every
    speaking opportunity gets line(actor, convo) (a message, island.PASS or island.END)."""
    clock = state["clock"]
    while state["clock"] == clock and state["_island"]["stage"] not in ("reflections", "done"):
        request = island.next_request(state)
        if state["clock"] != clock:
            break  # the hour is over: leave the next hour's first request alone
        kind = request["kind"]
        if kind == "last_call":
            island.announce_last_call(state)
            continue
        if kind == "action":
            island.submit_action(state, request["actor"], {"kind": "stay"}, NAMES)
        elif kind == "answer":
            island.submit_answer(state, request["actor"], answer)
        elif kind == "line":
            convo = next(c for c in state["convos"] if c["id"] == request["convo_id"])
            island.submit_line(state, request["actor"], line(request["actor"], convo), NAMES)
        else:
            break


def finish_turns(state):
    """Everyone who hasn't acted stays; stop as soon as the talking would begin."""
    while True:
        request = island.next_request(state)
        if request["kind"] == "last_call":
            island.announce_last_call(state)
            continue
        if request["kind"] != "action":
            return request
        island.submit_action(state, request["actor"], {"kind": "stay"}, NAMES)


# Helpers other test files use: a private chat under way at the Beach, an hour played out, and
# the Fire Pit's conversation for whoever sits there once the turns are done.
def private_fixture(**kwargs):
    """The test roster, everyone at the Beach (no moves used)."""
    return place(fixture(**kwargs))


def beach_conversation(visibility="participants"):
    """Selena invited Dylan at the Beach; everyone took their turn; the chat is under way."""
    state = private_fixture(visibility=visibility)
    order(state, "Villain")
    turn(state, "Villain", {"kind": "start", "target": "Loyalist"})
    finish_turns(state)
    return state, island.private_of(state, "Villain")


def next_beat(state):
    play_hour(state)


def fire_pit_conversation(state):
    """Finish the turns; return the Fire Pit conversation for whoever is sitting there."""
    finish_turns(state)
    return next(c for c in state["convos"] if c["kind"] == "group")


class RulesAndScaleTests(unittest.TestCase):
    def test_quick_and_standard_use_the_same_rules_at_their_own_scale(self):
        expected = {"quick": (4, 1, 1, 3, "4 pm"), "standard": (6, 2, 2, 4, "6 pm")}
        for mode, (hours, moves, invites, seats, end) in expected.items():
            state = fixture(mode)
            settings = state["settings"]
            self.assertEqual((settings["beats"], settings["max_moves"], settings["max_convos"],
                              settings["fire_pit_seats"], settings["messages"]), (hours, moves, invites, seats, 2))
            self.assertEqual(island.clock_text(state), "12 pm")
            self.assertNotIn("cooldown", state)
            for _ in range(hours):
                play_hour(state)
            self.assertEqual(island.clock_text(state), end)
            with self.assertRaises(ValueError):
                island.stay(state, "You")
        with self.assertRaises(ValueError):
            fixture("long")

    def test_all_four_rooms_and_partner_opinions(self):
        state = fixture()
        self.assertEqual(tuple(state["rooms"]), island.ROOMS)
        self.assertCountEqual(state["rooms"]["Fire Pit"], state["players"])  # shuffled order
        self.assertEqual(state["opinions"]["Charmer"]["You"], 2)
        self.assertEqual(state["opinions"]["Charmer"]["Villain"], 0)
        self.assertNotIn("You", state["opinions"])

    def test_every_hour_gives_every_contestant_exactly_one_turn_including_the_last(self):
        state = fixture("quick")
        turns = {}
        while True:
            request = island.next_request(state)
            if request["kind"] == "last_call":
                island.announce_last_call(state)
            elif request["kind"] == "action":
                turns.setdefault(state["clock"], []).append(request["actor"])
                island.submit_action(state, request["actor"], {"kind": "stay"}, NAMES)
            elif request["kind"] == "line":
                island.submit_line(state, request["actor"], "Hi.", NAMES)
            else:
                break
        self.assertEqual(sorted(turns), [0, 1, 2, 3])
        for clock, actors in turns.items():
            self.assertCountEqual(actors, state["players"], f"hour {clock}")
        self.assertEqual(state["clock"], 4)

    def test_one_turn_per_person_per_hour(self):
        state = fixture()
        island.stay(state, "You")
        before = deepcopy(state)
        with self.assertRaises(ValueError):
            island.move(state, "You", "Beach")
        self.assertEqual(state, before)


class MoveTests(unittest.TestCase):
    def test_a_move_uses_one_move_and_the_turn_but_no_messages(self):
        state = place(fixture("quick"), Hot_Tub=["You"])
        order(state, "You")
        turn(state, "You", {"kind": "move", "room": "Beach"})
        self.assertEqual(island.room_of(state, "You"), "Beach")
        self.assertEqual(state["moves_left"]["You"], 0)
        self.assertEqual(island.messages_left(state, "You"), 2)
        self.assertIn("You", state["_island"]["actions"])
        play_hour(state)
        for destination in ("Hot Tub", "Not a room", "Beach"):
            with self.assertRaises(ValueError):
                island.move(state, "You", destination)

    def test_the_fire_pit_seats_only_so_many_first_come_first_served(self):
        state = place(fixture("quick"), Fire_Pit=["Villain", "Loyalist", "Observer"])  # Quick seats 3
        order(state, "You", "Observer")
        self.assertEqual(island.seats_left(state), 0)
        self.assertNotIn("Fire Pit", island.action_options(state, "You")["move_to"])
        before = deepcopy(state)
        with self.assertRaisesRegex(ValueError, "full"):
            island.move(state, "You", "Fire Pit")
        self.assertEqual(state, before)
        state["_island"]["action_order"] = ["Observer", "You"] + [p for p in state["players"] if p not in ("Observer", "You")]
        turn(state, "Observer", {"kind": "move", "room": "Hot Tub"})  # someone leaves: a seat opens for a later turn
        self.assertIn("Fire Pit", island.action_options(state, "You")["move_to"])
        turn(state, "You", {"kind": "move", "room": "Fire Pit"})
        self.assertIn("You", state["rooms"]["Fire Pit"])

    def test_people_may_start_at_the_fire_pit_and_nobody_is_pushed_out(self):
        state = fixture("standard")  # without starting rooms everyone begins at the Fire Pit
        self.assertEqual(len(state["rooms"]["Fire Pit"]), len(state["players"]))
        island.stay(state, "You")
        self.assertIn("You", state["rooms"]["Fire Pit"])


class InvitationTests(unittest.TestCase):
    def setUp(self):
        self.state = place(fixture(), Hammocks=["You", "Villain", "Observer"])

    def test_inviting_uses_the_turn_and_reserves_only_the_inviters_invitation(self):
        state = self.state
        order(state, "Villain")
        turn(state, "Villain", {"kind": "start", "target": "You"})
        convo = island.private_of(state, "You")
        self.assertEqual(convo["status"], "pending")
        self.assertEqual(state["convos_left"]["Villain"], 1)
        self.assertEqual(state["convos_left"]["You"], 2)
        self.assertEqual(state["opinions"]["Villain"]["You"], 0)
        self.assertEqual(convo["lines"], [])
        self.assertNotIn("You", state["_island"]["actions"])  # being invited takes nobody's turn

    def test_the_invited_contestant_keeps_their_turn_with_contextual_choices(self):
        state = self.state
        order(state, "Villain", "You")
        turn(state, "Villain", {"kind": "start", "target": "You"})
        options = island.action_options(state, "You")
        self.assertEqual(options["invited_by"], "Villain")
        self.assertTrue(options["stay"] and options["leave"])
        self.assertEqual(options["start_with"], ["Observer"])  # never the inviter again
        self.assertIn("Beach", options["move_to"])

    def test_stay_in_conversation(self):
        state = self.state
        order(state, "Villain", "You")
        turn(state, "Villain", {"kind": "start", "target": "You"})
        turn(state, "You", {"kind": "stay"})
        self.assertIn("You", island.private_of(state, "You")["accepted"])
        request = finish_turns(state)
        self.assertEqual(request["kind"], "line")  # no answer needed: already accepted on their turn
        self.assertEqual(request["actor"], "Villain")  # the inviter opens
        self.assertEqual(state["convos_left"]["Villain"], 1)

    def test_leave_and_stay(self):
        state = self.state
        order(state, "Villain", "You")
        turn(state, "Villain", {"kind": "start", "target": "You"})
        turn(state, "You", {"kind": "stay", "leave": True})
        self.assertIsNone(island.private_of(state, "You"))
        self.assertEqual(state["convos_left"]["Villain"], 2)  # the invitation comes back...
        self.assertIn("Villain", state["_island"]["actions"])  # ...but not the turn
        self.assertEqual(island.room_of(state, "You"), "Hammocks")
        self.assertEqual(state["opinions"]["Villain"]["You"], -1)
        self.assertEqual(state["private_log"], [])
        self.assertEqual(state.get("dialogue_log", []), [])

    def test_leave_and_move(self):
        state = self.state
        order(state, "Villain", "You")
        turn(state, "Villain", {"kind": "start", "target": "You"})
        turn(state, "You", {"kind": "move", "room": "Beach"})
        self.assertIsNone(island.private_of(state, "Villain"))
        self.assertEqual(state["convos_left"]["Villain"], 2)
        self.assertEqual(state["moves_left"]["You"], 1)
        self.assertEqual(island.room_of(state, "You"), "Beach")

    def test_leave_and_start_a_private_chat_uses_your_own_invitation(self):
        state = self.state
        order(state, "Villain", "You")
        turn(state, "Villain", {"kind": "start", "target": "You"})
        turn(state, "You", {"kind": "start", "target": "Observer"})
        self.assertIsNone(island.private_of(state, "Villain"))
        self.assertEqual(state["convos_left"]["Villain"], 2)
        self.assertEqual(state["convos_left"]["You"], 1)
        self.assertEqual(island.private_of(state, "Observer")["people"], ["You", "Observer"])

    def test_an_invitation_after_your_turn_is_answered_when_the_talking_starts(self):
        for accept in (True, False):
            state = place(fixture(), Hammocks=["You", "Villain", "Observer"])
            order(state, "You", "Villain")
            turn(state, "You", {"kind": "stay"})
            turn(state, "Villain", {"kind": "start", "target": "You"})
            self.assertIsNone(island.action_options(state, "You")["invited_by"])  # no second turn
            request = finish_turns(state)
            self.assertEqual(request["kind"], "answer")
            self.assertEqual(request["actor"], "You")
            with self.assertRaises(ValueError):
                island.submit_answer(state, "Observer", True)
            island.submit_answer(state, "You", accept)
            self.assertEqual(state["convos_left"]["You"], 2)  # answering never uses your invitation
            self.assertEqual(state["convos_left"]["Villain"], 1 if accept else 2)
            following = island.next_request(state)
            if accept:
                self.assertEqual(following, {"kind": "line", "actor": "Villain",
                                             "convo_id": island.private_of(state, "You")["id"]})
            else:
                self.assertIsNone(island.private_of(state, "You"))
                self.assertEqual(state["private_log"], [])

    def test_only_a_chat_that_happens_earns_the_invitation_bonus(self):
        state = place(fixture("standard"), Hammocks=["Observer", "Villain"])
        start = state["opinions"]["Villain"]["Observer"]
        for hour in range(2):  # invited twice, turned down twice
            order(state, "Observer", "Villain")
            turn(state, "Observer", {"kind": "start", "target": "Villain"})
            turn(state, "Villain", {"kind": "stay", "leave": True})
            play_hour(state)
        self.assertEqual(state["opinions"]["Villain"]["Observer"], start)  # no bonus for trying
        self.assertEqual(state["opinions"]["Observer"]["Villain"], -2)    # rejection stings, each time
        self.assertEqual(state["convos_left"]["Observer"], 2)            # both invitations came back
        order(state, "Observer", "Villain")
        turn(state, "Observer", {"kind": "start", "target": "Villain"})
        turn(state, "Villain", {"kind": "stay"})
        finish_turns(state)
        self.assertEqual(state["opinions"]["Villain"]["Observer"], start + 1)  # the chat began

    def test_competing_invitations_are_prevented(self):
        state = place(fixture(), Hammocks=["You", "Villain", "Observer", "Loyalist"])
        order(state, "Villain", "Observer")
        turn(state, "Villain", {"kind": "start", "target": "You"})
        self.assertNotIn("You", island.action_options(state, "Observer")["start_with"])
        self.assertNotIn("Villain", island.action_options(state, "Observer")["start_with"])
        with self.assertRaises(ValueError):
            island.start(state, "Observer", "You")
        self.assertEqual(island.action_options(state, "Observer")["start_with"], ["Loyalist"])

    def test_someone_free_again_can_be_invited_later_in_the_same_hour(self):
        state = place(fixture(), Hammocks=["You", "Villain", "Observer"])
        order(state, "Villain", "You", "Observer")
        turn(state, "Villain", {"kind": "start", "target": "You"})
        turn(state, "You", {"kind": "stay", "leave": True})
        self.assertIn("Villain", island.action_options(state, "Observer")["start_with"])
        self.assertIn("You", island.action_options(state, "Observer")["start_with"])

    def test_eligibility_rules(self):
        state = fixture()  # everyone at the Fire Pit: no private chats there
        self.assertEqual(island.action_options(state, "Villain")["start_with"], [])
        before = deepcopy(state)
        with self.assertRaisesRegex(ValueError, "private rooms"):
            island.start(state, "Villain", "Loyalist")
        self.assertEqual(state, before)
        state = place(fixture("quick"), Hammocks=["You", "Villain"], Beach=["Observer"])
        self.assertEqual(island.action_options(state, "You")["start_with"], ["Villain"])  # same room only
        order(state, "You")
        turn(state, "You", {"kind": "start", "target": "Villain"})
        play_hour(state)
        self.assertEqual(state["convos_left"]["You"], 0)
        self.assertEqual(island.action_options(state, "You")["start_with"], [])  # no invitations left
        self.assertNotIn("You", island.action_options(state, "Villain")["start_with"])  # once per pair

    def test_unresolved_quota_is_not_guessed_and_the_legacy_variant_charges_both(self):
        state = place(fixture(quota=None), Hammocks=["You", "Villain"])
        before = deepcopy(state)
        with self.assertRaises(island.MissingAgreement):
            island.start(state, "You", "Villain")
        self.assertEqual(state, before)
        for policy, invitee_left in (("both", 1), ("starter", 2)):
            state = place(fixture(quota=policy), Hammocks=["You", "Villain"])
            island.start(state, "You", "Villain")
            self.assertEqual(state["convos_left"]["You"], 1)
            self.assertEqual(state["convos_left"]["Villain"], invitee_left)
            self.assertEqual(state["opinions"]["Villain"]["You"], 0)  # +1 only once the chat happens


class ConversationTests(unittest.TestCase):
    def chat(self, mode="standard"):
        state = place(fixture(mode), Hammocks=["Villain", "Loyalist"])
        order(state, "Villain")
        turn(state, "Villain", {"kind": "start", "target": "Loyalist"})
        finish_turns(state)
        return state, island.private_of(state, "Villain")

    def test_a_private_chat_alternates_and_each_person_sends_at_most_two_messages(self):
        state, convo = self.chat()
        self.assertEqual(convo["slots"], ["Villain", "Loyalist", "Villain", "Loyalist"])
        island.conversation_line(state, convo, "Villain", "One.", NAMES)
        with self.assertRaises(ValueError):
            island.conversation_line(state, convo, "Villain", "Out of turn.", NAMES)
        island.conversation_line(state, convo, "Loyalist", "Two.", NAMES)
        island.conversation_line(state, convo, "Villain", "Three.", NAMES)
        self.assertEqual(island.messages_left(state, "Villain"), 0)
        island.conversation_line(state, convo, "Loyalist", "Four.", NAMES)
        self.assertNotIn(convo, state["convos"])
        self.assertEqual(state["private_log"][-1]["lines"], ["Selena: One.", "Dylan: Two.", "Selena: Three.", "Dylan: Four."])

    def test_passing_costs_nothing_and_ending_early_closes_without_refund(self):
        state, convo = self.chat()
        island.conversation_line(state, convo, "Villain", "Hi.", NAMES)
        island.conversation_line(state, convo, "Loyalist", island.PASS, NAMES)
        self.assertEqual(island.messages_left(state, "Loyalist"), 2)
        self.assertEqual(island.next_speaker(convo), "Villain")
        island.conversation_line(state, convo, "Villain", island.END, NAMES)
        self.assertNotIn(convo, state["convos"])
        self.assertEqual(state["convos_left"]["Villain"], 1)  # the chat happened: no refund
        self.assertEqual(state["opinions"]["Loyalist"]["Villain"], 2)  # partners (+2), +1 invited, -1 walked out

        self.assertEqual(state["action_notices"][-1]["kind"], "leave")
        self.assertEqual(state["private_log"][-1]["lines"], ["Selena: Hi."])
        self.assertEqual(island.room_of(state, "Villain"), "Hammocks")  # nobody moves while socializing
        self.assertEqual(island.next_request(state)["kind"], "action")  # nobody at the Fire Pit: next hour

    def test_messages_left_counts_the_whole_hour_even_after_the_chat_closes(self):
        state, convo = self.chat()
        island.conversation_line(state, convo, "Villain", "Hi.", NAMES)
        island.conversation_line(state, convo, "Loyalist", "Hey.", NAMES)
        island.conversation_line(state, convo, "Villain", island.END, NAMES)
        self.assertNotIn(convo, state["convos"])
        self.assertEqual(island.messages_left(state, "Villain"), 1)  # not back to 2 until the next hour
        self.assertEqual(island.messages_left(state, "Loyalist"), 1)
        play_hour(state)
        self.assertEqual(island.messages_left(state, "Villain"), 2)

    def test_turns_are_over_once_the_talking_starts(self):
        state, convo = self.chat()
        before = deepcopy(state)
        for action in (lambda: island.move(state, "Loyalist", "Beach"),
                       lambda: island.start(state, "Observer", "Paranoid"),
                       lambda: island.stay(state, "You")):
            with self.assertRaises(ValueError):
                action()
            self.assertEqual(state, before)  # a rejected action changes nothing

    def test_the_fire_pit_talks_in_two_passes_among_whoever_sits_there_after_the_turns(self):
        state = place(fixture(), Fire_Pit=["Villain", "Observer", "You"], Hot_Tub=["Loyalist"])
        order(state, "Villain", "Loyalist", "Observer", "You")
        turn(state, "Villain", {"kind": "move", "room": "Beach"})       # leaves before the talking
        turn(state, "Loyalist", {"kind": "move", "room": "Fire Pit"})   # arrives in time for it
        finish_turns(state)
        fire = next(c for c in state["convos"] if c["kind"] == "group")
        self.assertEqual(fire["people"], ["Loyalist", "Observer", "You"])
        self.assertEqual(fire["slots"], ["Loyalist", "Observer", "You"] * 2)
        self.assertTrue(fire["visible_to_player"])
        for speaker in fire["slots"][:3]:
            island.conversation_line(state, fire, speaker, f"{speaker} speaks.", NAMES)
        heard = "Dylan: Loyalist speaks."
        self.assertIn(heard, state["transcript"])
        self.assertIn(heard, state["_heard"]["Observer"])
        self.assertIn(heard, state["_heard"]["You"])
        self.assertNotIn(heard, state["_heard"]["Villain"])  # left the Fire Pit: hears nothing
        self.assertEqual(state["dialogue_log"][-1]["listeners"], ["Loyalist", "Observer", "You"])
        with self.assertRaisesRegex(ValueError, "private chat"):
            island.conversation_line(state, fire, "Loyalist", island.END, NAMES)

    def test_a_lone_contestant_at_the_fire_pit_talks_to_nobody_and_the_hour_still_ends(self):
        state = place(fixture("quick"), Fire_Pit=["You"])
        play_hour(state)
        self.assertEqual(state["clock"], 1)
        self.assertEqual(state.get("dialogue_log", []), [])

    def test_silence_everywhere_cannot_deadlock_the_hour(self):
        state = place(fixture(), Fire_Pit=["You", "Villain", "Observer"], Hammocks=["Loyalist", "Chaos Agent"])
        order(state, "Loyalist")
        turn(state, "Loyalist", {"kind": "start", "target": "Chaos Agent"})
        play_hour(state, line=lambda actor, convo: island.PASS)
        self.assertEqual(state["clock"], 1)
        self.assertEqual(state["convos"], [])
        self.assertEqual(state.get("dialogue_log", []), [])

    def test_messages_reset_every_hour_and_allowances_every_island_time(self):
        state = place(fixture("quick"), Hammocks=["You", "Villain"])
        order(state, "You")
        turn(state, "You", {"kind": "start", "target": "Villain"})
        finish_turns(state)
        convo = island.private_of(state, "You")
        island.conversation_line(state, convo, "You", "Hi.", NAMES)
        self.assertEqual(island.messages_left(state, "You"), 1)
        play_hour(state)
        self.assertEqual(island.messages_left(state, "You"), 2)
        self.assertEqual(state["convos_left"]["You"], 0)  # invitations don't come back next hour
        island.prepare(state, "quick", private_visibility="participants", quota_policy="starter")
        self.assertEqual((state["convos_left"]["You"], state["moves_left"]["You"]), (1, 1))

    def test_duplicate_submissions_are_rejected(self):
        state, convo = self.chat()
        with self.assertRaises(ValueError):
            island.submit_line(state, "Loyalist", "Not my turn.", NAMES)
        island.submit_line(state, "Villain", "Once.", NAMES)
        with self.assertRaises(ValueError):
            island.submit_line(state, "Villain", "Once.", NAMES)
        state = fixture()
        request = island.next_request(state)
        island.submit_action(state, request["actor"], {"kind": "stay"}, NAMES)
        with self.assertRaises(ValueError):
            island.submit_action(state, request["actor"], {"kind": "stay"}, NAMES)
        with self.assertRaises(ValueError):
            island.submit_action(state, island.next_request(state)["actor"], {"kind": "speak", "text": "Hi"}, NAMES)

    def test_the_hour_cannot_end_while_turns_or_talk_are_unfinished(self):
        state, convo = self.chat()
        island.conversation_line(state, convo, "Villain", "A line.", NAMES)
        with self.assertRaises(ValueError):
            island.advance_beat(state)
        state = fixture()
        with self.assertRaises(ValueError):
            island.advance_beat(state)


class FinalHourTests(unittest.TestCase):
    def test_the_last_hour_is_a_normal_hour_announced_once(self):
        state = place(fixture("quick"), Hammocks=["You", "Villain"])
        for _ in range(3):
            play_hour(state)
        self.assertTrue(island.is_last_hour(state))
        self.assertEqual(island.next_request(state), {"kind": "last_call"})
        options = island.action_options(state, "You")
        self.assertTrue(options["stay"])
        self.assertEqual(options["start_with"], ["Villain"])  # chats can still start...
        self.assertTrue(options["move_to"])                   # ...and people can still move
        self.assertEqual(island.next_request(state), {"kind": "last_call"})  # asking twice never loses it
        island.announce_last_call(state)
        self.assertEqual(island.next_request(state)["kind"], "action")  # announced only once
        order(state, "You")
        turn(state, "You", {"kind": "start", "target": "Villain"})
        play_hour(state)
        self.assertEqual(state["clock"], 4)
        self.assertEqual(len(state["private_log"][-1]["lines"]), 4)
        self.assertEqual(island.next_request(state)["kind"], "reflection")


class PrivacyTests(unittest.TestCase):
    def private_chat(self, visibility="participants"):
        state = place(fixture(visibility=visibility), Beach=["You", "Villain", "Loyalist"])
        order(state, "Villain")
        turn(state, "Villain", {"kind": "start", "target": "Loyalist"})
        finish_turns(state)
        return state, island.private_of(state, "Villain")

    def test_unresolved_visibility_does_not_write_or_leak(self):
        state, convo = self.private_chat(None)
        before = deepcopy(state)
        with self.assertRaises(island.MissingAgreement):
            island.conversation_line(state, convo, "Villain", "SECRET", NAMES)
        self.assertEqual(state, before)
        self.assertEqual(island.agent_view(state, "You")["convos"], [])

    def test_participants_only_privacy(self):
        state, convo = self.private_chat()
        island.conversation_line(state, convo, "Villain", "SECRET", NAMES)
        self.assertNotIn("Selena: SECRET", state["transcript"])
        self.assertNotIn("Selena: SECRET", island.agent_view(state, "You")["transcript"])
        self.assertIn("Selena: SECRET", island.agent_view(state, "Loyalist")["transcript"])
        self.assertFalse(convo["visible_to_player"])

    def test_legacy_room_setting_cannot_enable_eavesdropping(self):
        state, convo = self.private_chat("room")
        island.conversation_line(state, convo, "Villain", "ROOM-SECRET", NAMES)
        self.assertNotIn("Selena: ROOM-SECRET", island.agent_view(state, "You")["transcript"])
        self.assertNotIn("Selena: ROOM-SECRET", island.agent_view(state, "Observer")["transcript"])
        self.assertFalse(convo["visible_to_player"])

    def test_a_later_arrival_never_hears_an_earlier_fire_pit_conversation(self):
        state = place(fixture(), Fire_Pit=["Villain", "Observer"], Hot_Tub=["You"])
        play_hour(state, line=lambda actor, convo: f"{NAMES[actor]} said this at noon.")
        order(state, "You")
        turn(state, "You", {"kind": "move", "room": "Fire Pit"})
        self.assertFalse(any("at noon" in line for line in island.agent_view(state, "You")["transcript"]))
        self.assertTrue(any("at noon" in line for line in island.agent_view(state, "Villain")["transcript"]))

    def test_agent_view_contains_only_own_private_data_and_is_a_copy(self):
        state = fixture()
        state["notes"] = {"Villain": ["OWN"], "Observer": ["OTHER"]}
        state["confessionals"] = {"Villain": "OWN-CONFESSION", "Observer": "OTHER-CONFESSION"}
        view = island.agent_view(state, "Villain")
        self.assertEqual(set(view["opinions"]), {"Villain"})
        self.assertEqual(view["notes"], {"Villain": ["OWN"]})
        self.assertEqual(view["confessionals"], {"Villain": "OWN-CONFESSION"})
        self.assertEqual(view["messages_left"], {"Villain": 2})
        self.assertNotIn("cooldown", view)
        view["notes"]["Villain"].append("MUTATION")
        self.assertEqual(state["notes"]["Villain"], ["OWN"])

    def test_line_context_is_short_and_does_not_include_other_private_history(self):
        state = place(fixture(), Beach=["Villain", "Loyalist"])
        state["notes"]["Villain"] = ["Old note.", "Recent one.", "Recent two."]
        state["_heard"]["Villain"].extend(["Old private exchange."] * 20)
        order(state, "Villain")
        turn(state, "Villain", {"kind": "start", "target": "Loyalist"})
        finish_turns(state)
        convo = island.private_of(state, "Villain")
        island.conversation_line(state, convo, "Villain", "Current conversation.", NAMES)
        view = island.dialogue_view(state, "Loyalist", convo)
        self.assertEqual(view["transcript"], ["Selena: Current conversation."])
        own_view = island.dialogue_view(state, "Villain", convo)
        self.assertEqual(own_view["notes"]["Villain"], ["Recent one.", "Recent two."])

    def test_private_conversations_are_archived_at_hour_end_and_never_public(self):
        state, convo = self.private_chat()
        play_hour(state, line=lambda actor, c: "PRIVATE-LINE" if c["kind"] == "private" else "Hi.")
        self.assertEqual(state["convos"], [])
        self.assertEqual(len(state["private_log"]), 1)
        self.assertNotIn("PRIVATE-LINE", "\n".join(state["transcript"]))
        self.assertEqual(state["room_snapshots"][-1]["clock"], 0)

    def test_eliminated_human_does_not_break_later_conversations(self):
        state = fixture()
        state["players"] = [name for name in state["players"] if name not in ("You", "Charmer")]
        state["pairs"] = state["pairs"][1:]
        island.prepare(state, "standard", private_visibility="participants", quota_policy="starter")
        place(state, Beach=["Villain", "Loyalist"])
        order(state, "Villain")
        turn(state, "Villain", {"kind": "start", "target": "Loyalist"})
        self.assertFalse(island.private_of(state, "Villain")["visible_to_player"])
        play_hour(state)
        self.assertEqual(state["clock"], 1)


class ReflectionTests(unittest.TestCase):
    def ended(self):
        state = fixture("quick")
        for _ in range(4):
            play_hour(state)
        return state

    def test_opinions_clamp_and_valid_reflection_is_limited(self):
        state = fixture("quick")
        island.nudge(state, "Villain", "You", 100, "test")
        self.assertEqual(state["opinions"]["Villain"]["You"], 5)
        island.nudge(state, "Villain", "You", -100, "test")
        self.assertEqual(state["opinions"]["Villain"]["You"], -5)
        for _ in range(4):
            play_hour(state)
        island.apply_reflection(state, "Villain", {"opinions": {"You": 99}, "note": "Remember this."})
        self.assertEqual(state["opinions"]["Villain"]["You"], -3)
        self.assertEqual(state["notes"]["Villain"], ["Remember this."])
        with self.assertRaises(ValueError):
            island.apply_reflection(state, "Villain", {"opinions": {}, "note": "Again."})

    def test_bad_reflection_is_atomic(self):
        state = self.ended()
        before = deepcopy(state)
        for result in ({"opinions": {"You": True}, "note": "Bad."},
                       {"opinions": {"Nobody": 1}, "note": "Bad."},
                       {"opinions": {"You": 1}, "note": ""}, "not JSON"):
            with self.assertRaises(ValueError):
                island.apply_reflection(state, "Villain", result)
            self.assertEqual(state, before)

    def test_snapshot_is_independent_and_cannot_duplicate_round(self):
        state = self.ended()
        island.snapshot_opinions(state)
        original = state["opinion_history"][0]["opinions"]["Villain"]["You"]
        island.nudge(state, "Villain", "You", 1, "test")
        self.assertEqual(state["opinion_history"][0]["opinions"]["Villain"]["You"], original)
        with self.assertRaises(ValueError):
            island.snapshot_opinions(state)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class FirePitContinuityTests(unittest.TestCase):
    """Whoever stays at the Fire Pit carries its earlier talk this afternoon into the next hour;
    a newcomer doesn't, and private chats never come along."""

    def test_continuity_from_a_real_hour_at_the_fire_pit(self):
        """Through the engine itself (the old test wrote records by hand with a scope the engine
        never used, so the real game passed nothing on): talk at the Fire Pit at noon, everyone stays,
        and at 1 pm each of them is given the noon talk; someone who wasn't there isn't."""
        state = place(fixture(), Fire_Pit=["Villain", "Loyalist", "Charmer"])
        play_hour(state, line=lambda actor, convo: f"{NAMES.get(actor, actor)} at noon.")
        self.assertEqual(state["clock"], 1)
        finish_turns(state)  # 1 pm: they're still there, so the Fire Pit talks again
        fire = next(c for c in state["convos"] if c["kind"] == "group")
        speaker = island.speaking_order(fire)["current"]
        earlier = island.dialogue_view(state, speaker, fire)["earlier_here"]
        self.assertIn("Selena at noon.", [row["text"] for row in earlier])
        self.assertTrue(all(row["clock"] == 0 for row in earlier))
        newcomer = island.earlier_room_talk(state, dict(fire, people=["Observer"]))
        self.assertEqual(newcomer, [])  # Zayn wasn't at the Fire Pit at noon

    def test_earlier_fire_pit_talk_goes_only_to_those_who_heard_it(self):
        state = fixture()
        state["clock"] = 2
        log = state.setdefault("dialogue_log", [])
        log += [{"round": 1, "clock": 0, "speaker": "Villain", "text": "Noon talk.", "scope": "public",
                 "listeners": ["Villain", "Loyalist"], "room": "Fire Pit"},
                {"round": 1, "clock": 1, "speaker": "Loyalist", "text": "One o'clock talk.", "scope": "public",
                 "listeners": ["Loyalist", "Charmer"], "room": "Fire Pit"},
                {"round": 1, "clock": 1, "speaker": "Villain", "text": "A secret.", "scope": "private",
                 "listeners": ["Villain", "Observer"], "room": "Beach"},
                {"round": 1, "clock": 2, "speaker": "Villain", "text": "Now.", "scope": "public",
                 "listeners": ["Villain", "Loyalist"], "room": "Fire Pit"}]
        convo = {"kind": "group", "room": "Fire Pit", "people": ["Villain", "Loyalist", "Paranoid"], "lines": []}
        rows = island.earlier_room_talk(state, convo)
        self.assertEqual([(r["text"], r["heard_by"]) for r in rows],
                         [("Noon talk.", ["Villain", "Loyalist"]), ("One o'clock talk.", ["Loyalist"])])
        self.assertEqual(island.earlier_room_talk(state, dict(convo, kind="private")), [])  # Fire Pit only
        import agents
        text = agents.earlier_here_text(rows, everyone=True)
        self.assertIn("[heard by: Dylan]", text)
        self.assertNotIn("A secret.", text)
        self.assertNotIn("Now.", text)  # this hour's lines are the conversation itself
