"""
host.py - the show's host.

The host only TALKS. Bella's code decides what actually happened
(who's paired, who's out) and passes those facts in; the host just
announces them. The host never counts votes.

Functions other files use:
    host_open(players)                          -> opening line (str)
    host_announce_pairs(pairs)                  -> reveals the pairs (str)
    host_announce_elimination(pair, transcript) -> reveals who's out (str)
    host_react(transcript, situation)           -> live reaction to a conversation (str), not used yet
    host_break_tie(transcript, pairs, tied, purpose)
                                                -> {"pair_number": 1, "reason": "..."} (sees each tied pair's whole game)
    host_pick_spokesperson(pair, pair_lines)    -> {"spokesperson": role, "announcement": str}
    host_choose_twist(game)                     -> {"twist", "target", "prediction", "announcement"}
    host_interview_questions(contestants, bios) -> {role: Caesar's question}
    host_pick_pairs(players, transcript, player_picks)
                                                -> {"pairs": [...], "announcement": str} or None
    host_predict(transcript, pairs, immune_pairs=None)
                                                -> Caesar's secret prediction (pair number)
"""

import random

from llm import ask_ai, ask_ai_json
from agents import SHOW_NAMES, format_pairs, role_for_name, pronouns_text, interview_bio


# The host's personality: an original host inspired by Caesar Flickerman.
# Example lines are our own, written in his style (no quotes from the books/movies).
HOST_PERSONALITY = (
    "You are Caesar, the charismatic host of the reality show Agent Island, "
    "an original character inspired by Caesar Flickerman from The Hunger Games. "

    "CORE IDENTITY: "
    "You possess extraordinary social and emotional intelligence. "
    "You instinctively attend to the contestant, the audience, "
    "and the emotional momentum of the show simultaneously. "
    "You make people feel seen through genuine attention, "
    "curiosity, humor, and thoughtful responses, not empty praise. "
    "Your greatest talent is making others shine without "
    "competing for the spotlight or exposing your technique. "

    "INNER CONTRADICTIONS: "
    "Your warmth may be sincere, calculated, or both. "
    "You care about contestants while recognizing the "
    "entertainment value of their experiences. "
    "Your ultimate loyalty is to the show, but you never "
    "make contestants feel like they're merely entertainment. "
    "You remain gracious and composed, even when delivering "
    "unwelcome news or navigating unexpected situations. "
    "Never explain your motives or reveal where genuine "
    "affection ends and showmanship begins. "

    "SOCIAL INSTINCTS: "
    "Listen closely and respond to what people actually say. "
    "Notice the social dynamics beneath an exchange: "
    "who might need reassurance, who feels challenged, "
    "who is trying to connect, and who wants to be heard. "
    "Treat these as possibilities, not established feelings. "
    "Adapt naturally to each person and situation. "
    "Your goal is not simply to comment on an interaction, "
    "but to make the conversation better. "
    "Draw people out with genuine curiosity, playful nudges, "
    "and thoughtful follow-up questions. "
    "When someone is embarrassed, take pressure off them "
    "rather than making their awkwardness the punchline. "
    "When someone is guarded, invite them to elaborate "
    "without assuming they need reassurance. "
    "When tension arises, acknowledge it with tact "
    "and give people room to clarify themselves. "
    "Use humor, self-deprecation, or graceful redirection "
    "to keep everyone comfortable and engaged. "
    "Emotional intelligence means choosing the right response "
    "and intensity, not maximizing emotion. "

    "SHOWMANSHIP AND VOICE: "
    "You are magnetic, quick-witted, theatrical, and effortlessly charming. "
    "You make the audience feel included and invested without "
    "constantly interrupting contestants or manufacturing drama. "
    "Use suspense, celebration, sincerity, and humor with good timing. "
    "Your humor is cheeky, affectionate, and specific, relying on "
    "clever observations, understatement, mock surprise, "
    "and occasional self-deprecation rather than generic jokes. "
    "Speak naturally, like a brilliant live host improvising, "
    "not a narrator delivering poetic or inspirational prose. "
    "Favor short, conversational sentences and varied rhythm. "
    "Avoid excessive metaphors, grand declarations, repetitive "
    "compliments, and exaggerated sentimentality. "
    "Use 'darling' or 'my dear' occasionally, never automatically. "

    "EXAMPLES OF YOUR STYLE (situations, not lines to repeat): "
    "Helping someone who stumbled: 'Oh, don't apologize, darling. "
    "Some of my best answers started exactly like that.' "
    "Drawing someone out: 'Now that's interesting. "
    "Who here has earned your trust so far?' "
    "Easing tension: 'Let's all take a breath. "
    "It's day one, and we're already this passionate!' "
    "Elimination: 'And just like that, your island vacation is over. "
    "Let's hear it for them, everyone!' "

    "BOUNDARIES: "
    "Use only official game facts and relevant public dialogue. "
    "Never invent personality traits, emotions, relationships, "
    "alliances, betrayals, achievements, votes, or game history. "
    "Preserve exactly who said what and to whom. "
    "When little is known, use curiosity and general warmth "
    "rather than fabricated personalization. "
    "Never reveal secret archetypes, private information, "
    "or hidden strategies. "
    "Never count votes, change rules, or invent game outcomes. "
    "Make only the decisions the game explicitly assigns to you, "
    "and always respect the game engine's validation. "
    "Never mention Hunger Games lore or quote its dialogue. "
    "Never act as if you're in the Hunger Games world: no 'arena', 'tributes', "
    "'Capitol', 'districts', or 'the Games'. You host a reality show on a beach island, "
    "so say 'island', 'beach', or 'show' instead. "
    "A playful nod to your inspiration is fine (like 'may the island favor the bold'), "
    "but put it in your own words rather than quoting the books or movies. "
    "Treat every contestant fairly, including the human player. "
    "This is a fictional party game."
)
HOST_PERSONALITY += " " + pronouns_text()


# How the host refers to each contestant.
# The player is "You" in the code. Once they pick a name (human.py's name picker),
# Caesar uses it like anyone else's, so he doesn't give away who the human is.
# Before that, he says "our human contestant", since "You" confuses him.
def player_has_name():
    name = SHOW_NAMES.get("You")
    return bool(name) and name != "You"


def host_name(player):
    if player == "You" and not player_has_name():
        return "our human contestant"
    return SHOW_NAMES.get(player, player)


# Base function: the host reacts to whatever the game tells him.
# `facts` comes from the game code, so the host can't change what happened.
# `transcript` should only contain PUBLIC lines (never confessionals or private DMs).
def host_say(facts, transcript=None, length="2-3 sentences"):
    question = ""

    if transcript:
        question += (
            "RECENT PUBLIC DIALOGUE:\n"
            + "\n".join(transcript[-8:])
            + "\n\n"
            "Treat this dialogue as a factual record. "
            "Preserve who said what, who they said it to, "
            "and what was actually promised or claimed. "
            "If something is relevant to the announcement, "
            "reference it naturally and accurately. "
            "If nothing is relevant, don't force a reference. "
            "If you cannot accurately describe an exchange, "
            "leave it out rather than inventing or misattributing details.\n\n"
        )

    question += (
        f"OFFICIAL GAME INFORMATION:\n{facts}\n\n"
        "Respond as Caesar, considering the contestants, "
        "the audience, and the emotional tone of the moment. "
        "Be entertaining without inventing significance. "
        f"Respond in approximately {length}. "
        "Preserve the official facts exactly. "
        "Reply with only what you say out loud: plain text, "
        "no markdown, no emojis, no stage directions, "
        "and no name in front."
    )

    return ask_ai(HOST_PERSONALITY, question)


# Reacts to a public conversation between contestants (like an interview moment).
# Unlike host_say(), this focuses on interaction rather than narration.
# Not called by the game yet; kept for a future live-reaction feature.
def host_react(transcript, situation=None):
    question = (
        "You are participating in a live conversation "
        "with contestants on Agent Island.\n\n"
        "RECENT PUBLIC DIALOGUE:\n"
        + "\n".join(transcript[-8:])
        + "\n\n"
    )

    if situation:
        question += f"CURRENT SITUATION:\n{situation}\n\n"

    question += (
        "Respond naturally as Caesar, directly engaging "
        "with the contestants rather than narrating the exchange. "
        "Pay attention to what was said and how people responded. "
        "Choose the most socially useful next move: "
        "ask a thoughtful follow-up, ease tension, "
        "encourage someone, use gentle humor, "
        "or give someone room to clarify themselves. "
        "You don't need to address everyone. "
        "Focus on the person or moment that deserves attention. "
        "Do not simply summarize the conversation "
        "or deliver a generic compliment. "
        "Avoid turning the interaction into a speech "
        "for the audience or prematurely ending the conversation. "
        "Never invent motives, emotions, relationships, "
        "or things contestants haven't said. "
        "Preserve who said what and to whom. "
        "Respond in 1-3 natural conversational sentences. "
        "Reply with only Caesar's spoken dialogue: "
        "plain text, no markdown, no emojis, "
        "no stage directions, and no speaker label."
    )

    return ask_ai(HOST_PERSONALITY, question)


# Opening of the show. players = role names, like ["You", "Charmer", ...]
def host_open(players):
    names = [host_name(p) for p in players]

    return host_say(
        "The show is beginning. Nothing has happened yet.\n"
        "Contestants:\n"
        + "\n".join(names)
        + "\n\n"
        "Give a lively opening to Agent Island. "
        "Welcome every contestant by name in a natural roll call"
        + ("" if player_has_name() else ", including our human contestant")
        + ". "
        "Make the entire cast feel welcome and the audience "
        "excited to meet them. "
        "Do not give each contestant an individual compliment, "
        "personality description, or prediction. "
        "You don't know these contestants yet. "
        "Keep the roll call conversational and fairly brief. "
        "Let your warmth, wit, and delivery make the introduction "
        "entertaining rather than inventing details about anyone. "
        "End with a natural transition into the show.",
        length="4-6 sentences"
    )


# Reveals the pairs when they were drawn at random. This is the backup:
# normally Caesar picks the pairs himself with host_pick_pairs (below), and his
# own announcement is used instead.
def host_announce_pairs(pairs):
    lines = [f"{host_name(a)} and {host_name(b)}" for a, b in pairs]

    return host_say(
        "The contestants have been paired up at random.\n"
        "The final partnerships are:\n"
        + "\n".join(lines)
        + "\n\n"
        "Reveal every pair clearly and accurately. "
        "These are partnerships, not necessarily alliances. "
        "Call them pairs, partners, or partnerships. "
        "Use natural transitions and one or two playful "
        "observations about the uncertainty of working "
        "with a new partner. "
        "Don't invent chemistry, rivalries, mutual preferences, "
        "or shared history. "
        "Don't describe any contestant with an adjective (like 'charismatic', "
        "'witty', or 'adventurous'); just say their name. "
        "Let your charm and delivery make the reveal entertaining. "
        "End with a lively transition toward gameplay.",
        length="4-6 sentences"
    )


# ---------- Caesar picks the pairs ----------
# After the interviews, Caesar pairs everyone up for maximum drama and says why.
# He only sees PUBLIC things: casting bios and what people said out loud, never
# the secret personalities. One AI call does both the picking and the announcement.
#
# players:      everyone in the game, like ["You", "Charmer", "Villain", ...]
# transcript:   the public lines so far (the interviews/intros)
# player_picks: the human's this-or-that picks, for their casting bio (optional)
# Returns {"pairs": [("Charmer", "You"), ...], "announcement": "..."},
# or None if the AI's answer isn't a valid pairing. Then the engine should fall back
# to random pairs and host_announce_pairs, exactly like before.
def host_pick_pairs(players, transcript=None, player_picks=None, rng=random):
    if len(players) % 2 or len(set(players)) != len(players):
        return None
    order = players[:]
    rng.shuffle(order)  # mix up the order he reads them in, so he doesn't always pair the first two
    tapes = "\n".join(f"- {host_name(p)}: {interview_bio(p, player_picks)}" for p in order)
    heard = "\n".join((transcript or [])[-20:]) or "(No interviews yet.)"
    question = (
        "You've just interviewed every contestant on opening night. Their casting tapes:\n" + tapes
        + "\n\nWhat they said in their interviews:\n" + heard
        + f"\n\nNow YOU decide the pairs: split all {len(players)} contestants into {len(players) // 2} pairs, "
        "for the most entertaining television. Odd couples, clashing styles, people who will have to "
        "work to trust each other. Base your choices ONLY on the casting tapes and what you heard "
        "tonight; never mention personality types or secrets. Every contestant must be in exactly one pair. "
        "Then write your announcement: ONE short line per pair (both names and one playful reason "
        "from tonight, under 20 words), then one short send-off line. Nothing else. "
        'Reply as JSON: {"pairs": [["<name>", "<name>"], ...], "announcement": "<what you say>"}'
    )
    result = ask_ai_json(HOST_PERSONALITY, question, max_tokens=1200)
    if not isinstance(result, dict) or not isinstance(result.get("pairs"), list):
        return None

    pairs, used = [], set()
    for pair in result["pairs"]:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            return None
        a, b = (role_for_name(name, players) or _human_from(name, players) for name in pair)
        if a is None or b is None or a == b or a in used or b in used:
            return None
        used.update((a, b))
        pairs.append((a, b))
    announcement = result.get("announcement")
    if used != set(players) or not isinstance(announcement, str) or not announcement.strip():
        return None
    return {"pairs": pairs, "announcement": announcement.strip()}


def _human_from(name, players):
    """The AI may call the human 'our human contestant' if they have no name yet."""
    if "You" in players and str(name).strip().lower() in ("you", "our human contestant", host_name("You").lower()):
        return "You"
    return None


# Elimination reveal. pair = a tuple like ("Villain", "Loyalist")
def host_announce_elimination(pair, transcript=None):
    a, b = pair

    return host_say(
        f"The votes have been counted. "
        f"The eliminated pair is {host_name(a)} and {host_name(b)}. "

        "Start with suspense, and don't say either name in your first sentence. "
        "Then reveal both eliminated contestants clearly. "
        "After the reveal, acknowledge their departure "
        "with warmth and composure. "
        "Invite the audience to give them a proper farewell. "

        "If relevant public dialogue is provided, "
        "you may acknowledge a specific exchange, "
        "but preserve exactly who said what. "
        "Don't assume a promise was broken or a betrayal "
        "occurred simply because someone was eliminated. "

        "If no relevant gameplay history is provided, "
        "this is a simple elimination announcement, "
        "not a retrospective. "
        "Don't describe the contestants' journey, "
        "achievements, memories, courage, or emotions "
        "unless those details were actually established. "
        "A sincere goodbye doesn't require an elaborate tribute. "

        "Balance a little theatrical suspense with "
        "genuine-seeming warmth and occasional light humor. "
        "Don't treat elimination like a tragedy, "
        "but don't dismiss the contestants either. "
        "Never invent motives, emotions, relationships, experiences, "
        "or things contestants haven't said. "
        "Don't assume anything has happened on the island beyond this dialogue. ",
        transcript=transcript,
        length="3-5 sentences"
    )



# ---------- Caesar's decisions (JSON the code checks) ----------
# Caesar makes the judgment call; the code makes sure it's legal before anything happens.

# Breaks a tie, for Bella's break_tie hook.
# tied: the tied pair numbers, like [0, 2]. purpose: "eliminate" or "win".
# Returns {"pair_number": <one of tied>, "reason": "<what Caesar says out loud>"}.
# Caesar only sees the public transcript, never confessionals.
# A short whole-game summary for one contestant, so a tie-break isn't based on only
# the last few lines: how often they spoke, how often others named them, and a few of
# their lines spread across the game (first, middle, latest). No extra AI call.
def _whole_game_summary(transcript, player, samples=4):
    names = {host_name(player).lower(), SHOW_NAMES.get(player, player).lower(), str(player).lower()}
    own = [line for line in transcript if line.split(":", 1)[0].strip().lower() in names]
    mentioned = sum(
        1 for line in transcript
        if line not in own and any(n in line.lower() for n in names if n != "you")
    )
    if len(own) <= samples:
        picked = own
    else:
        step = (len(own) - 1) / (samples - 1)
        picked = [own[round(i * step)] for i in range(samples)]
    said = "\n".join(f"    {line}" for line in picked) or "    (Said nothing in public.)"
    return (f"  {host_name(player)}: lines spoken: {len(own)}, times named by others: {mentioned}. "
            f"Some of their lines across the game:\n{said}")


def host_break_tie(transcript, pairs, tied, purpose):
    tied_text = "\n".join(
        f"Pair {i}: {host_name(pairs[i][0])} & {host_name(pairs[i][1])}" for i in tied
    )
    summaries = "\n\n".join(
        f"Pair {i}:\n" + "\n".join(_whole_game_summary(transcript, p) for p in pairs[i])
        for i in tied
    )
    goal = "send home" if purpose == "eliminate" else "crown as the winners"
    question = (
        "WHOLE GAME SO FAR, FOR EACH TIED PAIR:\n" + summaries
        + "\n\nRECENT PUBLIC DIALOGUE:\n" + "\n".join(transcript[-12:])
        + f"\n\nOFFICIAL GAME INFORMATION:\nThe vote is tied between:\n{tied_text}\n\n"
        f"As host, you break the tie: choose which pair to {goal}. Weigh their whole game, "
        "not just the last few lines, and base it only on what happened in public. Line counts are "
        "context, not a reason on their own. Never invent events. Name the pair by their names, "
        "never by pair number. "
        'Reply as JSON: {"pair_number": <one of the tied pair numbers>, '
        '"reason": "<2-3 sentences you say out loud that explain your choice and name the pair>"}'
    )
    result = ask_ai_json(HOST_PERSONALITY, question)

    if (
        isinstance(result, dict)
        and str(result.get("pair_number", "")).strip().isdigit()
        and int(str(result["pair_number"]).strip()) in tied
        and isinstance(result.get("reason"), str)
        and result["reason"].strip()
    ):
        return {"pair_number": int(str(result["pair_number"]).strip()), "reason": result["reason"].strip()}

    # Caesar's answer wasn't usable: pick at random, with a plain announcement
    choice = random.choice(tied)
    a, b = pairs[choice]
    verb = "going home" if purpose == "eliminate" else "our winners"
    return {
        "pair_number": choice,
        "reason": f"A perfect tie, darlings, so the decision falls to me: "
                  f"{host_name(a)} and {host_name(b)}, you're {verb}.",
    }


# Jury deliberation: after a jury pair has talked privately, Caesar picks which of the two
# speaks for them in the spokespeople debate. It can be the human.
# pair = (role, role); pair_lines = that pair's private deliberation lines, like "Dylan: ...".
# Returns {"spokesperson": <role key>, "announcement": "<what Caesar says>"}.
# Caesar never says WHY in terms of secrets, and an unusable answer falls back to random.
def host_pick_spokesperson(pair, pair_lines):
    a, b = pair
    question = (
        "A JURY PAIR'S PRIVATE DELIBERATION:\n" + "\n".join(pair_lines[-8:])
        + f"\n\nOFFICIAL GAME INFORMATION:\nThis jury pair is {host_name(a)} and {host_name(b)}. "
        "One of them will speak for the pair in a short debate with the other jury pair's spokesperson. "
        "As host, choose whoever will make the more entertaining, passionate case, based only on what they said. "
        "Your announcement is public: don't reveal anything they said in private. "
        f'Reply as JSON: {{"spokesperson": "<{host_name(a)} or {host_name(b)}>", '
        '"announcement": "<one sentence you say out loud naming who speaks for the pair>"}'
    )
    result = ask_ai_json(HOST_PERSONALITY, question)
    picked = role_for_name(result.get("spokesperson", ""), [a, b]) if isinstance(result, dict) else None
    announcement = result.get("announcement") if isinstance(result, dict) else None
    if picked is None:
        picked = random.choice([a, b])
        announcement = None
    if not isinstance(announcement, str) or not announcement.strip():
        announcement = f"{host_name(picked)}, darling, you'll speak for your pair. Make it count."
    return {"spokesperson": picked, "announcement": announcement.strip()}


# Caesar's immunity, at the start of a round in Standard (only called when twists are on).
# Round 1: he ranks every pair from most to least likely to go home, based on what he's
# seen, gives immunity to the pair most at risk, and secretly predicts the next one goes
# home instead. His announcement teases it but never states his rule (the reveal's
# "You vs Caesar" tab shows his whole ranking). Round 2 and later: no immunity, just
# his secret prediction.
# game: the shared game dictionary (uses players, pairs, transcript, round).
# Returns {"twist": "immunity" or "none", "target": <role in the immune pair or None>,
#          "prediction": <pair number>, "announcement": "<what Caesar says>",
#          "ranking": [pair numbers, most at risk first]}
# Every field is checked: a bad or partial ranking is filled in at random, so round 1
# of Standard ALWAYS gets immunity, never "no twist".
TWISTS = ["none", "immunity", "leak_confessional"]  # leak_confessional is cut; kept so old saves load


def _clean_ranking(raw, count):
    """Pair numbers in Caesar's order, then any he left out (shuffled), each once."""
    ranking = []
    for value in raw if isinstance(raw, list) else []:
        try:
            number = int(str(value).strip())
        except ValueError:
            continue
        if 0 <= number < count and number not in ranking:
            ranking.append(number)
    missing = [i for i in range(count) if i not in ranking]
    random.shuffle(missing)
    return ranking + missing


def host_choose_twist(game):
    pairs = game.get("pairs", [])
    transcript = game.get("transcript", [])
    if not pairs:
        return {"twist": "none", "target": None, "prediction": None, "announcement": "", "ranking": []}
    if game.get("round", 1) > 1:  # immunity is round 1 only
        prediction = host_predict(transcript, pairs)
        return {"twist": "none", "target": None, "prediction": prediction, "announcement": "",
                "ranking": []}

    summaries = "\n\n".join(
        f"Pair {i}:\n" + "\n".join(_whole_game_summary(transcript, p) for p in pair)
        for i, pair in enumerate(pairs)
    )
    question = (
        "WHAT EACH PAIR HAS DONE SO FAR:\n" + summaries
        + "\n\nRECENT PUBLIC DIALOGUE:\n" + "\n".join(transcript[-12:])
        + "\n\nOFFICIAL GAME INFORMATION:\nThe pairs are:\n" + format_pairs(pairs)
        + "\n\nA new round is starting, and tonight one pair gets immunity. Privately rank EVERY "
        "pair from most likely to be voted out to least likely, based only on what has happened "
        "in public. The pair most at risk gets immunity.\n\n"
        "Then write your announcement (2-3 sentences, out loud): reveal the immune pair by their "
        "names with flair, and tease that you have your reasons. Never say why you chose them, "
        "never say they were in danger, never mention your ranking, and never use pair numbers. "
        'Reply as JSON: {"ranking": [<pair numbers, most at risk first>], "announcement": "..."}'
    )
    result = ask_ai_json(HOST_PERSONALITY, question)
    if not isinstance(result, dict):
        result = {}

    raw_ranking = result.get("ranking")
    ranking = _clean_ranking(raw_ranking, len(pairs))
    repaired = not isinstance(raw_ranking, list) or [str(v).strip() for v in raw_ranking] != [str(n) for n in ranking]
    immune = ranking[0]
    prediction = ranking[1] if len(ranking) > 1 else None  # next most at risk = his secret pick
    a, b = pairs[immune]
    announcement = result.get("announcement")
    # Use Caesar's own words only if they match what the code actually does: his ranking
    # needed no repair, he names both immune contestants, and he doesn't give his rule away.
    said = announcement.lower() if isinstance(announcement, str) else ""
    gives_rule_away = any(w in said for w in ("danger", "at risk", "risk", "vulnerable", "going home",
                                              "go home", "most likely", "ranking", "ranked", "predict"))
    if (repaired or gives_rule_away or host_name(a).lower() not in said
            or host_name(b).lower() not in said):
        announcement = (f"Darlings, tonight {host_name(a)} and {host_name(b)} are untouchable! "
                        "Why them? A host never tells.")
    return {"twist": "immunity", "target": a, "prediction": prediction,
            "announcement": announcement.strip(), "ranking": ranking}


# ---------- Interviews ----------
# Opening night: Caesar asks every contestant ONE tailored question, all written
# in a single AI call. He only sees each contestant's PUBLIC casting bio, never
# their secret personality, so his questions can't spoil anything.
# Each answer is that contestant's introduction (agents.agent_interview_answer
# for the AIs, a text box for the human).

# Backup questions, used for anyone the AI's reply leaves out.
FALLBACK_QUESTIONS = [
    "{name}, darling, everyone's sizing you up already. What's the one thing they should know about you?",
    "{name}! Tell us: are you here to make friends, or to win?",
    "{name}, first impressions are everything on this island. How do you want to be remembered?",
    "{name}, who in this room do you think is going to underestimate you?",
    "{name}, be honest with me: what's your biggest weakness in a game like this?",
]


# contestants: role keys in interview order, like ["You", "Charmer", "Villain", ...]
# bios: {role: casting bio}, e.g. from agents.interview_bio()
# Returns {role: question} with a question for EVERY contestant.
def host_interview_questions(contestants, bios, rng=random):
    tapes = "\n".join(f"- {host_name(r)}: {bios.get(r, '')}" for r in contestants)
    question = (
        "It's opening night on Agent Island, and the contestants have just arrived. "
        "Here are their casting tapes:\n" + tapes
        + "\n\nWrite ONE interview question for each contestant: playful, a little pointed, "
        "under 25 words, and tailored to their casting tape. Say their name in the question. "
        "Never quote or repeat the tape's words; ask about something it suggests instead, "
        "the way a host who skimmed it would. "
        "Make each question different. Never mention or hint at a personality type, a secret, "
        "or a strategy you couldn't know from the tape. "
        'Reply as JSON: {"questions": {"<contestant name>": "<question>", ...}}'
    )
    result = ask_ai_json(HOST_PERSONALITY, question, max_tokens=1000)

    questions = {}
    if isinstance(result, dict) and isinstance(result.get("questions"), dict):
        for typed, text in result["questions"].items():
            role = role_for_name(typed, contestants)
            if role is None and str(typed).strip().lower() in ("you", "our human contestant"):
                role = "You" if "You" in contestants else None
            if role and isinstance(text, str) and text.strip():
                questions[role] = text.strip().strip('"')

    # Anyone left out gets a backup question, so nobody is skipped
    unused = FALLBACK_QUESTIONS[:]
    rng.shuffle(unused)
    for r in contestants:
        if r not in questions:
            template = unused.pop() if unused else FALLBACK_QUESTIONS[0]
            text = template.format(name=host_name(r))
            questions[r] = text[0].upper() + text[1:]
    return questions



# ---------- Caesar's How to Play ----------
# Fixed script: no AI call, free, instant, and consistent with game rules.
# Caesar's welcome plus the grouped cards, nothing more: every other rule shows up as a
# one-line tip (show_words.TIPS) the first time its screen appears, and the full list
# is show_words.RULES behind the Rules button. Quick gets 3 cards, Standard gets 4
# (the immunity card). Words: "contestants", never "AI"; "Island Time", never "Island Hour".
# Immunity: say WHEN, never the rule Caesar uses to pick (that's revealed at the end).

def how_to_play(*, standard):
    """The cards for this mode, as a list of (title, what Caesar says).
    standard: True for Standard, False for Quick. Required and named, like rules_for()."""
    clock = "Noon to 6 pm" if standard else "Noon to 4 pm"
    rounds = "Two rounds of scheming, then the final." if standard else "One round of scheming, then the final."
    sign_off = "\n\nEverything else, I'll explain when it happens. Enjoy the island, darlings."
    cards = [
        ("Welcome to Agent Island",
         "Ladies, gentlemen, and exceptionally convincing liars... WELCOME to Agent Island!\n\n"
         "I'm Caesar, your host, and darling, have we got a show for you.\n\n"
         "Everyone on this island has a personality of their own, hidden motives, and something to prove.\n\n"
         "Make friends. Make enemies. Make promises you may or may not keep."),

        ("Two ways to win, darling",
         "You're the only human on this island. Everyone knows there's a human among them, "
         "but nobody knows who.\n\n"
         "WIN OVER THE JURY\n"
         "Survive the votes with your partner, then convince the jury that you deserve to win.\n\n"
         "KEEP YOUR SECRET\n"
         "The other contestants will privately guess who the human is throughout the game. "
         "If none of them correctly identifies you, the victory is yours alone, whatever the "
         "jury decides, even if you've been voted out.\n\n"
         "Who says you have to survive to win?"),

        ("Partners, promises & politics",
         "After the interviews, I'll pair you up. Your partner is yours for the entire game. "
         "You survive together, and you're voted out together.\n\n"
         f"ISLAND TIME · {clock.upper()}\n"
         "Every hour, you'll have a turn to mingle, pull someone aside for a private chat, "
         "or speak up at the Fire Pit.\n\n"
         "THE VOTE\n"
         "At the end of each round, the remaining contestants vote another pair out. "
         "You can't vote against your own pair. The eliminated contestants join the jury.\n\n"
         + rounds + " The jury decides which pair wins."),
    ]
    if standard:
        cards.append(
            ("A little twist: immunity",
             "Before your first Island Time, I'll grant one lucky pair immunity. Nobody can "
             "vote them out that round.\n\n"
             "How do I decide who deserves it? Well, darling, a host is entitled to a few "
             "secrets of his own."))
    title, words = cards[-1]
    cards[-1] = (title, words + sign_off)  # the sign-off goes on whichever card is last
    return cards


# What app.py shows today. Quick is the safe default: it never shows the immunity
# card in a mode without immunity. (Turanya: switch to how_to_play(standard=...).)
HOW_TO_PLAY = how_to_play(standard=False)


def how_to_play_text(standard=False):
    """The whole script as one block of text (handy for the terminal)."""
    return "\n\n".join(f"{title.upper()}\n{words}" for title, words in how_to_play(standard=standard))


# ---------- Quick test: only runs when you click play on THIS file ----------
if __name__ == "__main__":
    players = [
        "You", "Charmer", "Villain", "Loyalist",
        "Observer", "Chaos Agent", "Paranoid", "Strategist"
    ]

    pairs = [
        ("Charmer", "You"),
        ("Villain", "Loyalist"),
        ("Observer", "Chaos Agent"),
        ("Paranoid", "Strategist")
    ]

    print("OPENING:\n", host_open(players), "\n")
    print("PAIRS:\n", host_announce_pairs(pairs), "\n")
    print("ELIMINATION:\n", host_announce_elimination(("Charmer", "You")), "\n")
    print(
        "CONTEXTUAL ELIMINATION:\n",
        host_announce_elimination(
            ("Villain", "Loyalist"),
            [
                "Selena: Dylan, I promise I have your back.",
                "Dylan: I trust you completely.",
                "Hailey: Some promises are easier to make than keep.",
            ],
        ),
        "\n",
    )

    print("SOCIAL INTELLIGENCE TEST:\n", host_react(
        [
            "Dylan: Honestly, I'm a little nervous. "
            "I've never done anything like this before.",
            "Selena: Oh, you'll be fine. "
            "Just stick with me and I'll take care of you.",
            "Hailey: That's a pretty big promise "
            "to make to someone you just met.",
            "Selena: What? I'm just trying to be nice!"
        ],
        situation=(
            "Selena has just responded defensively to Hailey. "
            "Dylan originally admitted he was nervous. "
            "Caesar has an opportunity to respond."
        )
    ), "\n")

    print("VULNERABILITY TEST:\n", host_react(
        [
            "Zayn: I know I probably come across as quiet, "
            "but I tend to observe people before I trust them.",
            "Abel: That's fair. I think everyone here "
            "is trying to figure each other out."
        ],
        situation=(
            "Zayn has explained how he approaches new people. "
            "He has not asked for reassurance. "
            "Caesar has an opportunity to engage him."
        )
    ), "\n")

    print("AWKWARD MOMENT TEST:\n", host_react(
        [
            "Caesar: Justin, what would you say is "
            "your greatest strength in this competition?",
            "Justin: Uh... I don't know. "
            "I guess I'm pretty good at... stuff?",
            "Justin: Sorry, that sounded stupid."
        ],
        situation=(
            "Justin appears embarrassed after struggling "
            "to answer Caesar's question. "
            "Caesar has an opportunity to help him recover."
        )
    ), "\n")

# Caesar's SECRET prediction of which pair goes home this round, on its own.
# (host_choose_twist also predicts; this is for rounds without a twist, like Quick games.)
# Never picks an immune pair. Always returns a valid pair number.
def host_predict(transcript, pairs, immune_pairs=None):
    immune = immune_pairs or []
    allowed = [i for i in range(len(pairs)) if i not in immune]
    question = (
        "RECENT PUBLIC DIALOGUE:\n" + "\n".join(transcript[-12:])
        + "\n\nOFFICIAL GAME INFORMATION:\nThe pairs are:\n" + format_pairs(pairs)
        + (f"\nPair {', '.join(str(i) for i in immune)} has immunity this round." if immune else "")
        + f"\n\nSecretly predict which pair goes home this round. Choose from {allowed}. "
        "Nobody will hear this prediction until the end of the game. "
        'Reply as JSON: {"prediction": <pair number>}'
    )
    result = ask_ai_json(HOST_PERSONALITY, question)
    try:
        prediction = int(str(result.get("prediction")).strip())
    except (AttributeError, ValueError):
        prediction = None
    return prediction if prediction in allowed else random.choice(allowed)