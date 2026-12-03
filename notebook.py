"""Private notebook storage API. UI integration is pending team agreement."""
from copy import deepcopy

FIELDS = {"partner_trust", "trust_most", "trust_least", "meet_next", "prediction"}


def save_player_notebook(state, answers):
    """Call after Island Hour, before confessionals. None skips the form."""
    if (state.get("phase") != "confessionals" or state.get("turn_index") != 0
            or not state.get("island_mode") or "You" not in state["players"]
            or state.get("_island", {}).get("stage") != "done"):
        raise ValueError("Save the notebook after Island Hour and before confessionals.")
    if answers is not None and (not isinstance(answers, dict) or set(answers) != FIELDS):
        raise ValueError("Provide all five fields, using None for skipped answers.")
    values = dict.fromkeys(FIELDS) if answers is None else deepcopy(answers)
    trust = values["partner_trust"]
    if trust is not None and (type(trust) is not int or not 1 <= trust <= 5):
        raise ValueError("Partner trust must be an integer from 1 to 5.")
    for field in ("trust_most", "trust_least", "meet_next"):
        value = values[field]
        if value is not None and (not isinstance(value, str) or value == "You" or value not in state["players"]):
            raise ValueError("Choose another active contestant using an internal role key.")
    prediction = values["prediction"]
    if prediction is not None and (type(prediction) is not int or not 0 <= prediction < len(state["pairs"])
                                   or prediction in state.get("immune_pairs", [])):
        raise ValueError("Predict a non-immune active pair.")
    partner = next((other for pair in state["pairs"] if "You" in pair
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
