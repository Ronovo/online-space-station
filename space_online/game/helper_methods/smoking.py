"""Smoking: what a Carton of Cigarettes, a Cigarette and a Lighter do from the hand that holds them."""

import random

from space_online.game.helper_methods.item_actions import held_action
from space_online.game.objects.items import HAND_SIDES, get_item_definition, held_items, is_lit
from space_online.game.objects.smoking_items import CIGARETTE_ID, LIGHTER_ID, SMOKE_TASTES


def _unlit(item):
    return not is_lit(item)


def _other_side(side):
    return next(other for other, _ in HAND_SIDES if other != side)


@held_action("open", offered=lambda carton: not carton["attributes"]["open"])
def _open_carton(game, side, carton):
    carton["attributes"]["open"] = True
    game.alert(carton["name"], "You open the carton.")


@held_action("take_cigarette",
             offered=lambda carton: carton["attributes"]["open"] and carton["attributes"]["cigarettes"] > 0)
def _take_cigarette(game, side, carton):
    """Move one cigarette from the carton into the other hand, which has to be empty."""
    hands = game.player_data["hands"]
    free = _other_side(side)
    if hands[free] is not None:
        game.alert(carton["name"], "You need a free hand to take a cigarette out.")
        return
    hands[free] = get_item_definition(CIGARETTE_ID)
    carton["attributes"]["cigarettes"] -= 1
    left = carton["attributes"]["cigarettes"]
    game.alert(carton["name"], "You take a cigarette out of the carton. "
               + (f"{left} left." if left else "The carton is empty now."),
               note="Took a cigarette out of the carton.")


def _set_lit(lit, message):
    def handler(game, side, item):
        item["attributes"]["lit"] = lit
        game.alert(item["name"], message)
    return handler


held_action("turn_on", offered=_unlit)(_set_lit(True, "You turn the lighter on. A small flame burns."))
held_action("turn_off", offered=is_lit)(_set_lit(False, "You turn the lighter off."))
held_action("put_out", offered=is_lit)(_set_lit(False, "You put the cigarette out."))


@held_action("light", offered=_unlit)
def _light_cigarette(game, side, cigarette):
    if not any(item["id"] == LIGHTER_ID and is_lit(item) for item in held_items(game.player_data)):
        game.alert(cigarette["name"], "You need a lit lighter in your other hand to light it.")
        return
    cigarette["attributes"]["lit"] = True
    game.alert(cigarette["name"], "You light the cigarette.")


@held_action("smoke", offered=is_lit)
def _smoke(game, side, cigarette):
    game.player_data["hands"][side] = None
    taste = random.choice(SMOKE_TASTES)
    game.alert(cigarette["name"], f"You smoke the cigarette. It was {taste}.",
               note=f"Smoked a cigarette. It was {taste}.")
