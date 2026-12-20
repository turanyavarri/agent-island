"""Caesar's interviews: 4 lines in every mode (self-intro, question, answer, reaction),
and his notebook (Julia's feature)."""
import unittest
from unittest.mock import patch

import agents
import game
import host
import test_interview


def services_with_caesar(answers, asked=None):
    state, services, _ = test_interview.fixture()
    asked = [] if asked is None else asked
    def answer(person, question, earlier=None):
        answers.append((person, earlier))
        return "I don't enjoy carrying people, honestly."
    def self_intro(person, bio, fun_fact=None, picks=None):
        if person == "You":
            return agents.player_self_intro(fun_fact, picks)
        return f"Hi, I'm {person}, and I alphabetize my spice rack."
    def question(person, intro):
        asked.append((person, intro))
        return f"{person}, what does that say about you?"
    services.update(
        interview_answer=answer,
        interview_self_intro=self_intro,
        interview_question=question,
        interview_close=lambda person, lines, said: {
            "reaction": "What a start, darling!",
            "entry": {"observation": "Sets the bar high.", "quote": said[-1],
                      "storyline": "Could clash with a slower partner.", "aside": "Watch this one."}},
    )
    return state, services


def run_interviews(mode, fun_fact=None):
    answers, asked, human_prompts = [], [], []
    state, services = services_with_caesar(answers, asked)
    state["island_mode"] = mode
    if fun_fact:
        state["player_fun_fact"] = fun_fact
    for _ in range(80):
        if state["phase"] == "pairing":
            break
        if state["waiting_for"] == "intro":
            human_prompts.append(state.get("interview_current_question"))
            game.step(state, services, "My human answer.")
        else:
            game.step(state, services)
    else:
        raise AssertionError("Interviews did not finish.")
    return state, answers, asked, human_prompts


class CaesarInterviewTests(unittest.TestCase):
    def test_every_mode_is_four_lines_and_the_human_types_once(self):
        for mode in ("quick", "standard"):
            state, answers, _, human_prompts = run_interviews(mode)
            self.assertEqual(host.interview_length(mode), 4)
            self.assertTrue(all(len(lines) == 4 for lines in state["interview_log"].values()), mode)
            self.assertEqual(len(human_prompts), 1)
            for person, lines in state["interview_log"].items():
                speaker = lines[0].split(": ")[0]
                self.assertIn("Hi, I'm", lines[0])
                self.assertTrue(lines[1].startswith("Caesar: "))
                self.assertTrue(lines[2].startswith(speaker + ": "))
                self.assertEqual(lines[3], "Caesar: What a start, darling!")

    def test_caesar_asks_about_the_intro_and_answers_see_it(self):
        state, answers, asked, _ = run_interviews("quick")
        self.assertEqual({person for person, _ in asked}, set(state["players"]))
        for person, intro in asked:
            self.assertEqual(intro, state["interview_self_intros"][person])
            self.assertEqual(state["interview_questions"][person], f"{person}, what does that say about you?")
        for person, earlier in answers:  # each contestant answers knowing what they just said
            self.assertEqual(earlier, [state["interview_log"][person][0]])

    def test_human_intro_comes_from_their_fun_fact_without_typing(self):
        state, _, _, _ = run_interviews("quick", fun_fact="I once won a pie-eating contest")
        self.assertTrue(state["interview_self_intros"]["You"].endswith(", and I once won a pie-eating contest."))
        self.assertEqual(state["intro_answers"]["You"], "My human answer.")

    def test_notebook_has_an_entry_per_contestant_with_metadata(self):
        state, _, _, _ = run_interviews("quick")
        notebook = state["caesar_notebook"]
        self.assertEqual(set(notebook), set(state["players"]))
        entry = next(iter(notebook.values()))
        self.assertEqual(entry["phase"], "interview")
        self.assertTrue(entry["id"].startswith("interview_"))
        self.assertIn("Caesar: What a start, darling!", entry["source_lines"])

    def test_no_close_service_keeps_the_old_two_line_interview(self):
        state, services, _ = test_interview.fixture()
        test_interview.finish_intro(state, services)
        self.assertTrue(all(len(lines) == 2 for lines in state["interview_log"].values()))
        self.assertFalse(state.get("caesar_notebook"))


class SelfIntroTests(unittest.TestCase):
    def test_human_and_contestant_intros_share_one_shape(self):
        with patch.dict(agents.SHOW_NAMES, {"You": "Bella"}):
            self.assertEqual(agents.player_self_intro("Once won a pie-eating contest"),
                             "Hi, I'm Bella, and once won a pie-eating contest.")
            self.assertEqual(agents.player_self_intro("I knit."), "Hi, I'm Bella, and I knit.")
            self.assertEqual(agents.player_self_intro(None, ["funny", "a planner"]),
                             "Hi, I'm Bella, and people say I'm funny and a planner.")
            self.assertEqual(agents.player_self_intro(), "Hi, I'm Bella.")
        with patch.object(agents, "ask_ai", return_value="I collect snow globes."):
            line = agents.agent_self_intro("Villain")
        self.assertTrue(line.startswith("Hi, I'm " + agents.SHOW_NAMES["Villain"]))

    def test_caesar_question_falls_back_when_it_forgets_the_name(self):
        with patch.object(host, "ask_ai", return_value="What is love?"):
            text = host.host_interview_question("Villain", "Hi, I'm Selena, and I run marathons.")
        self.assertIn(host.host_name("Villain"), text)


class NoCutOffTests(unittest.TestCase):
    def test_fit_never_stops_mid_sentence(self):
        self.assertEqual(host._fit("Short and sweet.", 12), "Short and sweet.")
        self.assertEqual(host._fit("Values competence and prefers being in control, especially when "
                                   "others hesitate to take the lead on anything", 12),
                         "Values competence and prefers being in control.")
        self.assertEqual(host._fit("one two three four five six seven eight nine ten", 5), "")

    def test_caesars_question_is_never_cut_into_a_statement(self):
        """Julia's game: "Hailey, you set a towel on fire and still demanded clean plates. Be honest:
        when things go up in flames out here." The question had been cut at a comma."""
        who = host.host_name("Loyalist")
        long = (f"{who}, you set a towel on fire and still demanded clean plates. Be honest: when things go up "
                "in flames out here, are you the one grabbing the extinguisher, or the one handing out plates and "
                "pretending nothing's burning at all, darling?")
        with patch.object(host, "ask_ai", return_value=long):
            text = host.host_interview_question("Loyalist", "Hi, I'm Hailey.")
        self.assertTrue(text.startswith(who) and text.endswith("?"), text)
        self.assertNotIn("out here.", text)
        with patch.object(host, "ask_ai", return_value=f"{who}, two sentences? Then a third that runs on, " + "and on " * 30):
            text = host.host_interview_question("Loyalist", "Hi, I'm Hailey.")
        self.assertEqual(text, f"{who}, two sentences?")  # cut after the last whole question
        self.assertEqual(host._fit_question("Short, sweet?", 40), "Short, sweet?")

    def test_an_everyday_word_no_longer_costs_abel_his_own_question(self):
        """Julia's game: Abel got the stock question, most likely for "paranoid about the eggs"."""
        who = host.host_name("Chaos Agent")
        asked = f"{who}, narrating your groceries and paranoid about the eggs? Who on this island gets the documentary voice?"
        with patch.object(host, "ask_ai", return_value=asked):
            self.assertEqual(host.host_interview_question("Chaos Agent", "Hi."), asked)
        with patch.object(host, "ask_ai", return_value=f"{who}, are you secretly an AI?"):
            self.assertNotIn(" AI", host.host_interview_question("Chaos Agent", "Hi."))  # still never that
        self.assertEqual(host._fit_question(f'"{who}, eggs or cameras?" *leans in*', 40), f"{who}, eggs or cameras?")

    def test_after_a_tie_break_caesar_says_goodbye_once_without_fresh_suspense(self):
        """Julia's game: a 3-3 vote; Caesar's tie-break ended with "your island vacation is over",
        then his announcement rebuilt the suspense ("the votes are counted... let the silence hang")."""
        import llm
        a, b = host.host_name("Chaos Agent"), host.host_name("Villain")
        seen = []
        def capture(instructions, question, **kwargs):
            seen.append(question)
            return {"pair_number": 1, "reason": f"{a} and {b} pressed hardest.", "announcement": f"Goodbye, {a} and {b}."}
        with patch.object(host, "ask_ai_json", side_effect=capture), patch.object(llm, "FAKE_AI", False):
            host.host_break_tie(["Caesar: Last call!"], [["You", "Charmer"], ["Chaos Agent", "Villain"]], [0, 1], "eliminate")
            host.host_announce_elimination(["Chaos Agent", "Villain"], [f"Caesar: {a} and {b} pressed hardest."])
            host.host_announce_elimination(["Chaos Agent", "Villain"], ["Caesar: Last call, islanders!"])
        self.assertIn("don't say goodbye", seen[0])
        self.assertIn("skip the vote-count suspense", seen[1])  # straight after his tie-break
        self.assertIn("suspense first", seen[2])  # a normal vote: suspense as always

    def test_long_notebook_fields_are_cut_cleanly(self):
        long = ("Sets a high bar for everyone, then quietly watches who can keep up "
                "with her pace across the whole first night")
        with patch("llm.FAKE_AI", False, create=True), patch.object(host, "ask_ai_json", return_value={
                "reaction": "Bold!", "observation": long, "quote": "x",
                "storyline": "Could clash.", "aside": "Hm."}):
            entry = host.host_interview_close("Villain", ["Caesar: Q?"], ["I run things."])["entry"]
        self.assertEqual(entry["observation"], "Sets a high bar for everyone.")  # cut at a clean break


class NotebookEntryTests(unittest.TestCase):
    def close(self, reply):
        with patch.object(host, "ask_ai_json", return_value=reply), patch("llm.FAKE_AI", False, create=True):
            return host.host_interview_close("Villain", ["Caesar: Q?", "Selena: A."],
                                             ["I don't enjoy carrying people. Not at all."])

    def test_spoiler_words_are_dropped(self):
        result = self.close({"reaction": "Our resident villain!", "observation": "Classic villain energy.",
                             "quote": "x", "storyline": "Might be the human.", "aside": "Fun."})
        self.assertNotIn("villain", result["reaction"].lower())
        self.assertIsNone(result["entry"])  # observation and storyline both dropped

    def test_quote_must_be_something_they_really_said(self):
        result = self.close({"reaction": "Bold!", "observation": "Sets the bar high.",
                             "quote": "I love everyone here", "storyline": "Could clash.", "aside": "Hm."})
        self.assertEqual(result["entry"]["quote"], "I don't enjoy carrying people.")
        real = self.close({"reaction": "Bold!", "observation": "Sets the bar high.",
                           "quote": "carrying people", "storyline": "Could clash.", "aside": "Hm."})
        self.assertEqual(real["entry"]["quote"], "I don't enjoy carrying people.")  # too short: real clip

    def test_quote_cannot_span_two_answers_and_keeps_original_wording(self):
        with patch("llm.FAKE_AI", False, create=True), patch.object(host, "ask_ai_json", return_value={
                "reaction": "Bold!", "observation": "Sets the bar high.", "quote": "people never mind",
                "storyline": "Could clash.", "aside": "Hm."}):
            result = host.host_interview_close("Villain", ["Caesar: Q?"], ["I hate carrying people.", "Never mind."])
        self.assertEqual(result["entry"]["quote"], "I hate carrying people.")  # spanned answers: real clip instead
        with patch("llm.FAKE_AI", False, create=True), patch.object(host, "ask_ai_json", return_value={
                "reaction": "Bold!", "observation": "Sets the bar high.", "quote": "HATE carrying people",
                "storyline": "Could clash.", "aside": "Hm."}):
            result = host.host_interview_close("Villain", ["Caesar: Q?"], ["I hate carrying people."])
        self.assertEqual(result["entry"]["quote"], "hate carrying people")  # their wording, not Caesar's

    def test_broken_reply_still_gives_a_reaction(self):
        result = self.close(None)
        self.assertTrue(result["reaction"])
        self.assertIsNone(result["entry"])


class PairCardTests(unittest.TestCase):
    PLAYERS = ["You", "Charmer", "Villain", "Loyalist"]

    def pick(self, reply):
        with patch.object(host, "ask_ai_json", return_value=reply):
            return host.host_pick_pairs(self.PLAYERS[:], [], ["funny"])

    def test_one_line_per_pair_in_pair_order(self):
        a, b, c = (host.host_name(r) for r in ("Charmer", "Villain", "Loyalist"))
        result = self.pick({"pairs": [{"names": [a, "You"], "line": f"{a} and you, a sweet start."},
                                      {"names": [b, c], "line": f"{b} and {c}. Someone will crack."}],
                            "send_off": "Good luck, darlings!", "used": []})
        self.assertEqual(result["pairs"], [("Charmer", "You"), ("Villain", "Loyalist")])
        self.assertEqual(result["pair_lines"], [f"{a} and you, a sweet start.", f"{b} and {c}. Someone will crack."])
        self.assertEqual(result["send_off"], "Good luck, darlings!")
        self.assertTrue(result["announcement"].endswith("Good luck, darlings!"))

    def test_game_keeps_the_lines_with_the_pairs(self):
        state = game.new_game()
        state["players"] = self.PLAYERS[:]
        services = {"names": {r: r for r in self.PLAYERS}, "choose_pairs": lambda view: {
            "pairs": [["Charmer", "You"], ["Villain", "Loyalist"]], "announcement": "Here they are!",
            "pair_lines": ["Line one.", "Line two."], "send_off": "Go!"}}
        game.prepare_pairing(state, services)
        self.assertEqual(state["pairing_lines"], ["Line one.", "Line two."])
        self.assertEqual(state["pairing_send_off"], "Go!")

    def test_random_pairs_have_no_lines(self):
        state = game.new_game()
        state["players"] = self.PLAYERS[:]
        game.prepare_pairing(state, {"names": {r: r for r in self.PLAYERS}, "choose_pairs": lambda view: None})
        self.assertIsNone(state["pairing_lines"])


class PhaseWordsTests(unittest.TestCase):
    def test_every_phase_line_has_a_your_job_instruction(self):
        import show_words
        self.assertEqual(set(show_words.PHASE_INTROS), set(show_words.YOUR_JOB))
        for phase, key in show_words.PHASE_WORDS_KEY.items():
            self.assertTrue(key is None or key in show_words.YOUR_JOB, phase)

    def test_phase_guide_fits_the_players_status(self):
        import show_words
        guide = show_words.phase_guide
        self.assertEqual(guide("intro")["key"], "interviews")
        self.assertEqual(guide("island_hour", last_call=True)["key"], "last_call")
        self.assertEqual(guide("vote", voted_out=True)["key"], "jury_box")
        self.assertEqual(guide("jury_vote", finalist=True)["label"], "What's happening")
        self.assertIn("PAIR HOME", guide("jury_vote")["text"])
        self.assertEqual(guide("confessionals")["label"], "What's happening")
        self.assertEqual(guide("vote")["label"], "Your job")
        self.assertIsNone(guide("opening"))

    def test_rules_are_mode_specific_and_start_with_how_to_play(self):
        import show_words
        quick = show_words.rules_for(set(), standard=False)
        standard = show_words.rules_for({"island_time"}, standard=True)
        self.assertEqual(quick[0]["cards"], "how_to_play")
        island = next(t for t in standard if t["key"] == "island_time")["lines"]
        self.assertTrue(any("noon to 6 pm" in line for line in island))
        self.assertFalse(any("noon to 4 pm" in line for line in island))
        self.assertIn("SEND ONE PAIR HOME", show_words.YOUR_JOB["vote"])
        self.assertIn("PAIR HOME", show_words.YOUR_JOB["jury_vote"])  # every vote sends a pair home

    def test_opening_is_fixed_and_says_noon(self):
        line = host.host_open(["Charmer", "Villain"])
        self.assertIn("noon", line)
        self.assertIn(host.host_name("Charmer") + " and " + host.host_name("Villain"), line)


class PartnerWishTests(unittest.TestCase):
    PLAYERS = ["You", "Charmer", "Villain", "Loyalist"]

    def state(self):
        state = game.new_game()
        state["players"] = self.PLAYERS[:]
        state["transcript"] = ["Caesar: Hello!", "Abel: Hi, I'm Abel, and I bake."]
        return state

    def services(self, wishes, pairs):
        seen = []
        def choose(view):
            seen.append(view["wishes"])
            return {"pairs": pairs, "announcement": "Pairs!"}
        return {"names": {r: r for r in self.PLAYERS}, "choose_pairs": choose,
                "partner_wish": lambda name, heard, cast: {"wisher": name, "wish": wishes[name], "why": "Gut feeling."}}, seen

    def test_wishes_reach_caesar_and_granted_ones_are_marked(self):
        state = self.state()
        services, seen = self.services({"Charmer": "You", "Villain": "Charmer", "Loyalist": "Villain"},
                                       [["Charmer", "You"], ["Villain", "Loyalist"]])
        game.prepare_pairing(state, services)
        self.assertEqual({w["wisher"]: w["wish"] for w in seen[0]}, {"Charmer": "You", "Villain": "Charmer", "Loyalist": "Villain"})
        granted = {w["wisher"]: w["granted"] for w in state["partner_wishes"]}
        self.assertEqual(granted, {"Charmer": True, "Villain": False, "Loyalist": True})

    def test_bad_wishes_are_kept_as_no_answer(self):
        state = self.state()
        services, _ = self.services({"Charmer": "Charmer", "Villain": "Nobody", "Loyalist": "You"},
                                    [["Charmer", "You"], ["Villain", "Loyalist"]])
        game.prepare_pairing(state, services)
        wishes = {w["wisher"]: w["wish"] for w in state["partner_wishes"]}
        self.assertEqual(wishes, {"Charmer": None, "Villain": None, "Loyalist": "You"})

    def test_human_wish_counts_once_the_screen_offers_it(self):
        state = self.state()
        state["player_partner_wish"] = "Villain"
        services, seen = self.services({"Charmer": "You", "Villain": "You", "Loyalist": "You"},
                                       [["Charmer", "You"], ["Villain", "Loyalist"]])
        game.prepare_pairing(state, services)
        self.assertIn({"wisher": "You", "wish": "Villain", "why": "", "granted": False}, state["partner_wishes"])

    def test_wishes_go_into_caesars_prompt_but_never_who_wished_in_public(self):
        prompt = host._wishes_text([{"wisher": "Villain", "wish": "Charmer", "why": "He's useful."},
                                    {"wisher": "Loyalist", "wish": None, "why": ""}])
        self.assertIn(host.host_name("Villain") + " wants " + host.host_name("Charmer"), prompt)
        self.assertIn("never say who wished for whom", prompt)
        self.assertEqual(host._wishes_text([]), "")

    def test_contestant_wish_needs_the_tag_and_a_real_name(self):
        with patch.object(agents, "ask_ai", return_value="He seems steady. PARTNER: " + agents.SHOW_NAMES["Loyalist"]), \
                patch("llm.FAKE_AI", False):
            row = agents.agent_partner_wish("Villain", ["Caesar: Hi"], self.PLAYERS)
        self.assertEqual(row["wish"], "Loyalist")
        with patch.object(agents, "ask_ai", return_value="Nobody, really."), patch("llm.FAKE_AI", False):
            self.assertIsNone(agents.agent_partner_wish("Villain", [], self.PLAYERS)["wish"])


class LoadingWordsTests(unittest.TestCase):
    def test_every_engine_phase_has_a_waiting_line(self):
        import show_words
        for phase in show_words.PHASE_WORDS_KEY:
            status, quip = show_words.loading_for(phase)
            self.assertTrue(status and quip, phase)
        self.assertNotIn("island is talking", repr(show_words.LOADING).lower())



class InterviewOrderTests(unittest.TestCase):
    def test_caesar_sees_only_the_interviews_he_has_actually_heard(self):
        from unittest.mock import patch
        import llm
        seen = []
        reply = {"reaction": "Bold start.", "observation": "Confident.", "storyline": "Watch them.",
                 "quote": "I run things.", "aside": "Hm."}
        with patch.object(llm, "FAKE_AI", False), \
                patch.object(host, "ask_ai_json", side_effect=lambda i, q, **k: seen.append(q) or reply):
            host.host_interview_close("Villain", ["Caesar: Q?"], ["I run things."], earlier=[])
            host.host_interview_close("Villain", ["Caesar: Q?"], ["I run things."],
                                      earlier=["Abel: Hi, I'm Abel.", "Caesar: Welcome, Abel."])
        self.assertNotIn("Earlier interviews", seen[0])  # the first one: nothing to compare to
        self.assertIn("Earlier interviews today:\nAbel: Hi, I'm Abel.", seen[1])
        self.assertTrue(all("only mention other contestants or interviews shown above" in q for q in seen))

    def test_the_engine_hands_caesar_the_interviews_before_this_one(self):
        heard = []
        def close(person, lines, said, earlier=None):
            heard.append((person, list(earlier)))
            return {"reaction": "Thanks.", "entry": None}
        state, services = services_with_caesar([])
        services["interview_close"] = close
        state["island_mode"] = "quick"
        for _ in range(80):
            if state["phase"] == "pairing":
                break
            game.step(state, services, "My human answer." if state["waiting_for"] == "intro" else game.NO_INPUT)
        order = state["interview_order"]
        self.assertEqual(heard[0], (order[0], []))  # the first interview: nothing heard yet
        for n, (person, earlier) in enumerate(heard):
            self.assertEqual(person, order[n])
            self.assertEqual(earlier, [l for r in order[:n] for l in state["interview_log"][r]])


class GroundedOpeningDayTests(unittest.TestCase):
    def test_contestants_answer_having_heard_the_interviews_before_theirs(self):
        heard = []
        state, services = services_with_caesar([])
        def answer(person, question, earlier=None, before=None):
            heard.append((person, list(before or [])))
            return "Fair question."
        services["interview_answer"] = answer
        state["island_mode"] = "quick"
        for _ in range(80):
            if state["phase"] == "pairing":
                break
            game.step(state, services, "My human answer." if state["waiting_for"] == "intro" else game.NO_INPUT)
        order = state["interview_order"]
        for person, before in heard:
            n = order.index(person)
            self.assertEqual(before, [l for r in order[:n] for l in state["interview_log"][r]])

    def test_the_interviews_are_opening_day_because_the_show_opens_at_noon(self):
        from unittest.mock import patch
        import llm
        seen = []
        with patch.object(llm, "FAKE_AI", False), \
                patch.object(agents, "ask_ai", side_effect=lambda i, q, **k: seen.append(q) or "Sure."), \
                patch.object(host, "ask_ai", side_effect=lambda i, q, **k: seen.append(q) or "Selena, why?"):
            agents.agent_interview_answer("Villain", "Why?", ["Selena: Hi."], before=["Abel: Hi, I'm Abel."])
            host.host_interview_question("Villain", "Hi, I'm Selena.")
        self.assertTrue(all("opening night" not in q.lower() for q in seen))
        self.assertIn("The interviews before yours:\nAbel: Hi, I'm Abel.", seen[0])


class CastingPickTests(unittest.TestCase):
    def test_contestants_answer_the_casting_questions_fresh_each_game(self):
        import random
        import show_words
        allowed = [{first, second} for _, _, first, second in show_words.CASTING_PICKS]
        seen = set()
        for seed in range(30):
            picks = agents.agent_casting_picks("Villain", random.Random(seed))
            self.assertEqual(len(picks), 3)
            self.assertTrue(all(pick in options for pick, options in zip(picks, allowed)))
            seen.add(tuple(picks))
        self.assertGreater(len(seen), 1)  # not the same tape every game

    def test_every_tape_in_a_game_is_built_the_same_way_from_its_own_picks(self):
        state, services = services_with_caesar([])
        services["interview_bio"] = agents.interview_bio
        services["casting_picks"] = lambda name: ["serious", "a planner", "a little suspicious"]
        state["player_picks"] = ["funny", "someone who wings it", "trusting"]
        state["island_mode"] = "quick"
        game.step(state, services)
        bios = state["interview_bios"]
        self.assertEqual(bios["You"], "Comes across as funny, someone who wings it and trusting.")
        for role in state["players"]:
            if role != "You":
                self.assertEqual(bios[role], "Comes across as serious, a planner and a little suspicious.")
                self.assertEqual(state["cast_picks"][role], ["serious", "a planner", "a little suspicious"])

    def test_the_fun_fact_topic_changes_and_follows_the_tape(self):
        from unittest.mock import patch
        import random
        import llm
        seen = []
        with patch.object(llm, "FAKE_AI", False), \
                patch.object(agents, "ask_ai", side_effect=lambda i, q, **k: seen.append(q) or "Hi, I'm Selena, and I juggle."):
            for seed in range(6):
                agents.agent_self_intro("Villain", "Comes across as serious.", rng=random.Random(seed))
        self.assertTrue(all("Comes across as serious." in q for q in seen))
        topics = {t for q in seen for t in agents.FUN_FACT_TOPICS if f"about {t}." in q}
        self.assertGreater(len(topics), 1)

    def test_caesar_pairs_from_this_games_tapes(self):
        from unittest.mock import patch
        seen = []
        with patch.object(host, "ask_ai_json", side_effect=lambda i, q, **k: seen.append(q) or None):
            host.host_pick_pairs(["Villain", "You"], ["Caesar: Hi."], bios={
                "Villain": "Comes across as funny, a planner and trusting.",
                "You": "Comes across as serious, someone who wings it and a little suspicious."})
        self.assertIn("Comes across as funny, a planner and trusting.", seen[0])
        self.assertNotIn("Says she", seen[0])

if __name__ == "__main__":
    unittest.main()