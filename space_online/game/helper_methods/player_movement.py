"""Player hallway movement: directional travel and alcohol impairment checks."""

import random

from space_online.game.helper_methods.alcohol_helper import fall_chance, stumble_chance
from space_online.game.helper_methods.antagonists import check_threat_encounter
from space_online.game.helper_methods.health_bands import LIMBS, change_limb, limb_label
from space_online.game.helper_methods.jail import hallway_security_encounter, is_jailed, player_jail_text
from space_online.game.helper_methods.npc_movement import find_hall_passersby
from space_online.game.helper_methods.random_events import maybe_trigger_hallway_event
from space_online.game.maps import donut


def _try_alcohol_movement_impairment(game):
    """Roll stumble (then optional fall) before moving. Return True if move is cancelled."""
    alcohol = game.player_data["alcohol_percent"]
    s_chance = stumble_chance(alcohol)
    if s_chance <= 0 or random.random() >= (s_chance / 100.0):
        return False

    f_chance = fall_chance(alcohol)
    if f_chance > 0 and random.random() < (f_chance / 100.0):
        limb = random.choice(LIMBS)
        damage = random.randint(1, 5)
        before, after = change_limb(game.player_data, limb, -damage)
        limb_name = limb_label(limb)
        game.alert("You Fall", f"You stumble and fall hard!\n\nYour {limb_name} took {damage}% blunt damage "
                               f"and is now at {after}%.",
                   note=f"Fell while intoxicated ({alcohol:.1f}% alcohol). {limb_name} took {damage}% blunt "
                        f"damage (from {before}% to {after}%).")
        return True

    game.alert(
        "You Stumble",
        "You stumble and lose your footing. You stay where you are.",
        note=f"Stumbled while intoxicated ({alcohol:.1f}% alcohol) and failed to move.",
    )
    return True


def move_direction(game, direction):
    """Walk the player one hallway tile, and run what they meet there."""
    player_data = game.player_data
    if direction not in donut.DIRECTION_STEPS:
        return

    if is_jailed(player_data):
        game.alert("In Jail", player_jail_text(player_data))
        return

    if _try_alcohol_movement_impairment(game):
        return

    step = donut.hallway_neighbors(player_data["location"]["x"], player_data["location"]["y"]).get(direction)
    if step is None:
        game.alert("Error", "You can't go that way!", kind="error")
        return

    game.place_player(donut.location_from_tile(step))

    check_threat_encounter(game)
    if player_data["fight"]:
        return

    maybe_trigger_hallway_event(game)

    if is_jailed(player_data):
        return

    for npc in find_hall_passersby(player_data, game.station_crew):
        if hallway_security_encounter(game, npc):
            if is_jailed(player_data):
                return
            continue
        game.alert("Crew Encounter", f"{npc['name']} ({npc['job']}) passes you in the hall.")
