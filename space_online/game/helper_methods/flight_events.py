"""The one thing that happens aboard the crew shuttle during its flight."""

import random

from space_online.game.helper_methods.credits import pay_credits
from space_online.game.helper_methods.game_clock import get_elapsed_seconds
from space_online.game.helper_methods.random_events import (
    add_random_item,
    damage_random_limb,
    event,
    report_effect,
    run_event,
)
from space_online.game.helper_methods.rounds import secured
from space_online.game.helper_methods.shuttle_talk import seated_crew
from space_online.game.helper_methods.ui_panels import choice_handler
from space_online.game.helper_methods.wording import with_article
from space_online.game.objects.chemicals import STORE_REMEDY_IDS
from space_online.game.objects.drinks import COFFEE_ID
from space_online.game.objects.items import ALL_ITEMS, inventory_index, item_name, remove_one_from_inventory

# What a crew member taken ill during the flight has, by what the remedy for it heals. Chemistry makes MedBay one
# remedy for each.
FLIGHT_AILMENTS = {
    "burn": "has scalded their hands on the coffee machine",
    "poison": "is doubled over with food poisoning",
    "oxygen": "can't catch their breath",
    "limbs": "has wrenched a knee in their harness",
}
FLIGHT_REMEDY_REWARD_RANGE = (30, 80)
TURBULENCE_DAMAGE_RANGE = (5, 15)
LOOSE_CARGO_KNOCK_CHANCE = 0.5
LOOSE_CARGO_DAMAGE_RANGE = (5, 10)


def _turbulence(game):
    """Throws about a player who isn't secured, and spills the coffee they carry."""
    def effect():
        player_data = game.player_data
        if secured(player_data):
            report_effect(game, "Turbulence", "You are held fast and ride it out.")
            return
        damage_random_limb(game, *TURBULENCE_DAMAGE_RANGE)
        coffee = inventory_index(player_data, COFFEE_ID)
        if coffee is not None:
            remove_one_from_inventory(player_data, coffee)
            report_effect(game, "Turbulence", "Your coffee goes everywhere.")

    return event("Turbulence", "The shuttle bucks and drops through a patch of turbulence.", effect)


def _taken_ill(game):
    """A crew member in the seats is taken ill. The player can give them the remedy for it, if they carry one."""
    seated = seated_crew(game)
    if not seated:
        return None
    npc = random.choice(seated)
    remedy = random.choice(STORE_REMEDY_IDS)
    treats = next(iter(ALL_ITEMS[remedy]["attributes"]["heals"]))
    desc = f"{npc['name']} ({npc['job']}) {FLIGHT_AILMENTS[treats]}."
    args = {"crew_name": npc["name"], "remedy": remedy}

    def effect():
        carried = inventory_index(game.player_data, remedy) is not None
        give = [("Give Them a Remedy", "flight_give_remedy", args)] if carried else []
        game.ask("Taken Ill", f"{desc} What do you do?",
                 give + [("Leave It to the Medics", "flight_leave_to_medics", args)])

    return event("Taken Ill", desc, effect)


@choice_handler("flight_give_remedy")
def give_remedy(game, crew_name, remedy):
    index = inventory_index(game.player_data, remedy)
    if index is None:
        return
    remove_one_from_inventory(game.player_data, index)
    reward = random.randint(*FLIGHT_REMEDY_REWARD_RANGE)
    pay_credits(game.player_data, reward)
    message = (f"You give {crew_name} your {item_name(remedy)}. They feel better at once and pay "
               f"you {reward} credits.")
    game.alert("Taken Ill", message, note=True)


@choice_handler("flight_leave_to_medics")
def leave_to_medics(game, crew_name, remedy):
    """Leave it to the medics, wondering what would have helped when the player had nothing that would."""
    message = f"You leave {crew_name} to the shuttle's medics."
    if inventory_index(game.player_data, remedy) is None:
        message += f" Maybe if I had {with_article(item_name(remedy))}, I could have helped them."
    game.alert("Taken Ill", message)


def _loose_cargo(game):
    desc = "A crate breaks loose from the cargo netting and slides down the aisle toward you."

    def effect():
        game.ask("Loose Cargo", f"{desc} What do you do?",
                 [("Grab It", "flight_grab_cargo", None), ("Let It Slide", "flight_let_cargo_slide", None)])

    return event("Loose Cargo", desc, effect)


@choice_handler("flight_grab_cargo")
def grab_cargo(game):
    """Grab the crate for what is in it, at the risk of a knock from it."""
    if random.random() < LOOSE_CARGO_KNOCK_CHANCE:
        damage_random_limb(game, *LOOSE_CARGO_DAMAGE_RANGE)
    add_random_item(game)


@choice_handler("flight_let_cargo_slide")
def let_cargo_slide(game):
    game.alert("Loose Cargo", "You let it slide. It thuds against the bulkhead and stays there.")


def _radio_call(game):
    desc = "Central Command comes over the shuttle's radio and asks how the shift went."

    def effect():
        game.ask("Central Command", desc, [("It Went Well", "flight_radio_answer", {"well": True}),
                                           ("It Was Rough", "flight_radio_answer", {"well": False})])

    return event("Central Command", desc, effect)


@choice_handler("flight_radio_answer")
def radio_answer(game, well):
    game.alert("Central Command", "You tell Central Command the shift went well. They log it and sign off." if well
               else "You tell Central Command it was a rough shift. They promise a full debrief and sign off.")


FLIGHT_EVENT_BUILDERS = (_turbulence, _taken_ill, _loose_cargo, _radio_call)


def tick_flight_event(game):
    """Once during the flight, at the time picked as the shuttle left, something happens aboard. There is none on a
    flight with a fight aboard."""
    round_ = game.player_data["round"]
    at = round_["flight_event_at"]
    if at is None or get_elapsed_seconds(game.player_data) < at:
        return
    round_["flight_event_at"] = None
    if game.player_data["fight"]:
        return
    events = [built for built in (build(game) for build in FLIGHT_EVENT_BUILDERS) if built]
    run_event(game, random.choice(events))
