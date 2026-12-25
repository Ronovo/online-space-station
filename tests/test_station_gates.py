import copy
import inspect

import pytest

from helpers import crew, in_room, panel
from space_online.game.main import ROOM_CLASSES
from space_online.game.maps.donut import BAR_KEY, BOTANY_KEY, CARGO_KEY, KITCHEN_KEY, MINING_KEY

GATED = [(key, name) for key, room in ROOM_CLASSES.items()
         for name, method in inspect.getmembers(room, inspect.isfunction)
         if getattr(method, "room_action", False) and (method.station or method.npc)]


def state(game):
    return copy.deepcopy((game.player_data, game.ui, game._messages))


def test_every_room_with_a_station_has_actions_behind_it():
    assert {key for key, room in ROOM_CLASSES.items() if room.STATION_ENTRIES} <= {key for key, _ in GATED}


@pytest.mark.parametrize("room_key, action", GATED)
def test_a_gated_action_does_nothing_for_a_visitor_with_nobody_at_the_post(room_key, action):
    game = in_room(room_key)
    for npc in game.station_crew:
        npc["on_duty"] = False
    game.ui["room_mode"] = getattr(ROOM_CLASSES[room_key], action).station or "options"
    before = state(game)
    game.perform(f"room.{action}", {})
    assert state(game) == before


@pytest.mark.parametrize("room_key, action, job", [
    (BOTANY_KEY, "talk_to_botanist", "Botanist"),
    (CARGO_KEY, "buy_supplies", "Quartermaster"),
    (MINING_KEY, "buy_ore", "Miner"),
    (BAR_KEY, "show_menu", "Bartender"),
    (KITCHEN_KEY, "show_menu", "Chef"),
])
def test_a_counter_closes_when_whoever_runs_it_leaves(room_key, action, job):
    game = in_room(room_key)
    game.perform(f"room.{action}", {})
    assert panel(game) is not None
    crew(game, job)["on_duty"] = False
    assert panel(game) is None
