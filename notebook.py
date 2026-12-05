"""Private notebook storage, independent of confessionals and elimination."""
from copy import deepcopy

FIELDS = {"partner_trust", "trust_most", "trust_least", "meet_next", "prediction"}


def save_player_notebook(state, answers):
    """Call in the independent notebook phase. None skips the form."""
    independent = state.get("phase") == "notebook" and "You" in state.get("cast", [])
    legacy_window = (state.get("phase") == "confessionals" and state.get("turn_index") == 0
                     and "You" in state["players"])
    if (not (independent or legacy_window) or not state.get("island_mode")
            or state.get("_island", {}).get("stage") != "done"):
        raise ValueError("Save the notebook in its post-Island-Time window.")
    choices = state["players"] if "You" in state["players"] else state["cast"]
    if answers is not None and (not isinstance(answers, dict) or set(answers) != FIELDS):
        raise ValueError("Provide all five fields, using None for skipped answers.")
    values = dict.fromkeys(FIELDS) if answers is None else deepcopy(answers)
    trust = values["partner_trust"]
    if trust is not None and (type(trust) is not int or not 1 <= trust <= 5):
        raise ValueError("Partner trust must be an integer from 1 to 5.")
    for field in ("trust_most", "trust_least", "meet_next"):
        value = values[field]
        if value is not None and (not isinstance(value, str) or value == "You" or value not in choices):
            raise ValueError("Choose another active contestant using an internal role key.")
    prediction = values["prediction"]
    if prediction is not None and (type(prediction) is not int or not 0 <= prediction < len(state["pairs"])
                                   or prediction in state.get("immune_pairs", [])):
        raise ValueError("Predict a non-immune active pair.")
    partner = next((other for pair in (state["pairs"] if "You" in state["players"] else
                                state.get("round_history", [{}])[0].get("pairs", [])) if "You" in pair
                    for other in pair if other != "You"), None)
    row = {"round": state["round"], "partner": partner, "answers": values,
           "pairs": deepcopy(state["pairs"]), "skipped": answers is None}
    entries = [entry for entry in state.get("player_notebook", []) if entry["round"] != state["round"]]
    entries.append(row)
    state["player_notebook"] = entries
    return deepcopy(row)


def player_notebook(state):
    """For the player/UI only; never add this to an AI or host context."""
    return deepcopy(state.get("player_notebook", []))
