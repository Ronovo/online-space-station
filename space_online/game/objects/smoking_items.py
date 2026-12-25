"""Cigarettes, the carton they come in and the lighter, and what the Departures vending machine charges for them."""

from space_online.game.objects.item_table import by_id, item

CARTON_ID = "cigarette_carton"
CIGARETTE_ID = "cigarette"
LIGHTER_ID = "lighter"

CIGARETTES_PER_CARTON = 5
# item_id -> (price in credits, how many the machine holds for the whole shift)
CIGARETTE_MACHINE_CATALOG = {CARTON_ID: (30, 5), LIGHTER_ID: (10, 5)}
SMOKE_TASTES = ("smooth", "harsh", "tasty", "disgusting", "relaxing", "tiring")


def _smoking(item_id, name, description, held_actions, lit_warning=None, **attributes):
    """A smoking item: held_actions are what it offers from the hand that holds it, and lit_warning is what the game
    says to putting it away lit."""
    entry = item(item_id, name, description, "Smoking", ["equip", "drop"], **attributes)
    entry["held_actions"] = held_actions
    if lit_warning:
        entry["lit_warning"] = lit_warning
    return entry


SMOKING_ITEMS = by_id(
    _smoking(CARTON_ID, "Carton of Cigarettes",
             f"A carton of {CIGARETTES_PER_CARTON} cigarettes. Hold it in a hand to open it, then take a "
             "cigarette out with your other hand.",
             ["open", "take_cigarette"], open=False, cigarettes=CIGARETTES_PER_CARTON),
    _smoking(CIGARETTE_ID, "Cigarette", "A cigarette. Light it with a lit lighter in your other hand, then smoke it.",
             ["light", "smoke", "put_out"], "Put out your cigarette, or you will light yourself on fire.", lit=False),
    _smoking(LIGHTER_ID, "Lighter", "A flip-top lighter. Hold it in a hand to turn it on and off.",
             ["turn_on", "turn_off"], "Close your lighter, or you will light yourself on fire.", lit=False),
)


def new_cigarette_machine():
    """A fresh Departures vending machine for player_data: {item_id: how many are left}."""
    return {item_id: stock for item_id, (_, stock) in CIGARETTE_MACHINE_CATALOG.items()}
