"""Connect the published team functions without changing their source files.

This module does not choose unresolved Island Hour policies. Views supplied by
the engine contain only the requesting contestant's permitted information.
"""

from copy import deepcopy
import random


def identity(value):
    return value


def decode_action(value):
    if not isinstance(value, dict):
        raise ValueError("Team actions must be dictionaries.")
    action = value.get("action")
    if action in ("listen", "say", "leave"):
        return {"kind": {"listen": "stay", "say": "speak", "leave": "leave"}[action]}
    if action == "move":
        return {"kind": "move", "room": value.get("to")}
    if action == "start":
        return {"kind": "start", "target": value.get("with")}
    raise ValueError("Unsupported team action; joining is outside demo scope.")


def legal_action(action, options):
    kind = action["kind"]
    if kind == "move":
        return action["room"] in options.get("move_to", [])
    if kind == "start":
        return action["target"] in options.get("start_with", [])
    return bool(options.get(kind, False))


class LegalChoices:
    """Keep Julia's weights, filtering final proposals by the engine's menu."""

    def __init__(self, options, rng):
        self.options = options
        self.rng = rng

    def choices(self, population, weights=None, *, k=1):
        if population and isinstance(population[0], dict) and "action" in population[0]:
            candidates = []
            for item, weight in zip(population, weights or [1] * len(population)):
                try:
                    allowed = legal_action(decode_action(item), self.options)
                except ValueError:
                    allowed = False
                if allowed:
                    candidates.append((item, weight))
            if not candidates:
                raise ValueError("No legal team action is available.")
            population, weights = zip(*candidates)
        return self.rng.choices(population, weights=weights, k=k)


def decode_offscreen(value, names):
    if not isinstance(value, list):
        raise ValueError("Team off-screen dialogue must be a list of named lines.")
    result = []
    for line in value:
        if not isinstance(line, str) or ":" not in line:
            raise ValueError("Each off-screen line needs a show-name prefix.")
        label, text = line.split(":", 1)
        roles = [role for role, show in names.items() if show == label.strip()]
        if len(roles) != 1 or not text.strip():
            raise ValueError("Unknown or ambiguous off-screen speaker.")
        result.append({"speaker": roles[0], "text": text.strip()})
    return result


def team_services(agents, host, human, rng=None):
    """Build adapters using the actual functions published by the team."""
    rng = rng or random.Random()

    def action(actor, view):
        return agents.choose_action(actor, deepcopy(view), rng=LegalChoices(view["action_options"], rng))

    def line(actor, convo, view):
        if convo is None:
            convo = {"room": "Fire Pit", "people": view["rooms"]["Fire Pit"][:],
                     "lines": view["transcript"][-4:]}
        return agents.agent_say(actor, deepcopy(convo), deepcopy(view))

    def reflect(actor, view):
        return agents.agent_reflect(
            actor, view["transcript"][:], view["players"][:],
            own_notes=view["notes"].get(actor, [])[:],
            my_opinions=deepcopy(view["opinions"].get(actor, {})),
        )

    def vote(actor, view):
        from game import validate_ballot
        eligible = [i for i, pair in enumerate(view["pairs"])
                    if actor not in pair and i not in view["immune_pairs"]]
        ranked = agents.ranked_votes_on()
        # An immune actor may have only one legal target as well.
        if len(eligible) == 1:
            return eligible[:] if ranked else eligible[0]
        # The published helper cannot accept an immunity list. Give it a local
        # ballot containing the actor's own pair plus only eligible targets,
        # then map its local pair numbers back to the engine's stable numbers.
        indices = [i for i, pair in enumerate(view["pairs"]) if actor in pair or i in eligible]
        pairs = [view["pairs"][i] for i in indices]
        local_targets = [i for i, pair in enumerate(pairs) if actor not in pair]
        for _ in range(2):
            value = agents.agent_vote(
                actor, view["transcript"][:], pairs,
                view["confessionals"].get(actor, ""),
                my_notes=view["notes"].get(actor, [])[:],
                my_opinions=deepcopy(view["opinions"].get(actor, {})),
            )
            try:
                validate_ballot(value, local_targets)
                if isinstance(value, list):
                    value = [indices[i] for i in value]
                else:
                    value = indices[value]
                validate_ballot(value, eligible)
                if isinstance(value, list) != ranked:
                    raise ValueError("Team ballot does not match the shared ranked-vote switch.")
                return value
            except ValueError:
                continue
        raise ValueError("Team vote remains invalid after one adapter retry.")

    def decision(view):
        # No confessional text or presence flags: the cut leak twist cannot run.
        raw = host.host_choose_twist(deepcopy(view))
        if not isinstance(raw, dict) or raw.get("twist") not in ("none", "immunity"):
            raise ValueError("Only no twist or immunity is enabled for the demo.")
        result = {"kind": raw["twist"], "prediction": raw.get("prediction"),
                  "announcement": raw.get("announcement", "")}
        if result["kind"] == "immunity":
            target = raw.get("target")
            result["pair_number"] = next((i for i, pair in enumerate(view["pairs"]) if target in pair), None)
        return result

    return {
        "pair_pitch": agents.agent_pair_pitch,
        "jury_vote": agents.agent_jury_vote,
        "break_tie": host.host_break_tie,
        "island_action": action, "decode_island_action": decode_action,
        "island_line": line,
        "island_offscreen": lambda convo, view: agents.agent_offscreen_convo(convo, view, rng=rng),
        "decode_island_offscreen": lambda value: decode_offscreen(value, agents.SHOW_NAMES),
        "island_reflect": reflect, "decode_island_reflection": identity,
        "island_vote": vote, "decode_island_vote": identity,
        "human_island_action": human.human_island_action,
        "round_decision": decision,
        "team_private_visibility": "participants",
    }
