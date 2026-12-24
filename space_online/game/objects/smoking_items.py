"""Cigarettes, the carton they come in and the lighter, and what the Departures vending machine charges for them."""

CARTON_ID = "cigarette_carton"
CIGARETTE_ID = "cigarette"
LIGHTER_ID = "lighter"

CIGARETTES_PER_CARTON = 5
CIGARETTE_MACHINE_PRICES = {CARTON_ID: 30, LIGHTER_ID: 10}
# item_id -> how many the machine holds for the whole shift
CIGARETTE_MACHINE_STOCK = {CARTON_ID: 5, LIGHTER_ID: 5}
SMOKE_TASTES = ("smooth", "harsh", "tasty", "disgusting", "relaxing", "tiring")

SMOKING_ITEMS = {
    CARTON_ID: {
        "id": CARTON_ID,
        "name": "Carton of Cigarettes",
        "description": (f"A carton of {CIGARETTES_PER_CARTON} cigarettes. Hold it in a hand to open it, then take a "
                        "cigarette out with your other hand."),
        "category": "Smoking",
        "attributes": {"open": False, "cigarettes": CIGARETTES_PER_CARTON},
        "actions": ["examine", "equip", "drop"],
        "held_actions": ["open", "take_cigarette"],
    },
    CIGARETTE_ID: {
        "id": CIGARETTE_ID,
        "name": "Cigarette",
        "description": "A cigarette. Light it with a lit lighter in your other hand, then smoke it.",
        "category": "Smoking",
        "attributes": {"lit": False},
        "lit_warning": "Put out your cigarette, or you will light yourself on fire.",
        "actions": ["examine", "equip", "drop"],
        "held_actions": ["light", "smoke", "put_out"],
    },
    LIGHTER_ID: {
        "id": LIGHTER_ID,
        "name": "Lighter",
        "description": "A flip-top lighter. Hold it in a hand to turn it on and off.",
        "category": "Smoking",
        "attributes": {"lit": False},
        "lit_warning": "Close your lighter, or you will light yourself on fire.",
        "actions": ["examine", "equip", "drop"],
        "held_actions": ["turn_on", "turn_off"],
    },
}


def new_cigarette_machine():
    """A fresh Departures vending machine for player_data: {item_id: how many are left}."""
    return dict(CIGARETTE_MACHINE_STOCK)
