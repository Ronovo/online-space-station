import copy

import pytest

from helpers import (
    board_shuttle,
    carried,
    ctx,
    fix_random,
    give,
    hold,
    html,
    in_room,
    index_of,
    item_action,
    last_message,
    messages,
    new_game,
    notes,
    panel,
    reopen,
    reports,
)
from space_online.game.helper_methods import smoking
from space_online.game.maps.donut import DEPARTURES_KEY
from space_online.game.objects.smoking_items import CIGARETTES_PER_CARTON, SMOKE_TASTES

CARTON = "Carton of Cigarettes"


def at_the_machine():
    game = in_room(DEPARTURES_KEY)
    game.perform("room.vending_machine", {})
    return game


def holding(left=None, right=None):
    return reopen(hold(new_game(), left, right), "inventory")


def held(game, side, name):
    game.perform("panel.held_action", {"side": side, "name": name})


def hand_actions(game):
    """The actions the items in the left and right hand offer."""
    return [[action["name"] for action in row["actions"]] for row in ctx(game)["hands"]]


def body(game):
    """A copy of everything smoking could have an effect on."""
    return copy.deepcopy({key: game.player_data[key] for key in ("limbs", "damage", "needs", "alcohol_percent")})


def smoker(lighter_lit=True):
    game = holding("cigarette", "lighter")
    if lighter_lit:
        held(game, "right", "turn_on")
    return game


def test_a_lighter_taken_from_a_stack_lights_without_lighting_the_rest():
    game = give(new_game(), "lighter", "lighter")
    item_action(game, index_of(game, "lighter"), "equip")
    game.perform("panel.choose", {"side": "left"})
    held(reopen(game, "inventory"), "left", "turn_on")
    assert (game.player_data["hands"]["left"]["attributes"]["lit"],
            game.player_data["inventory"][0]["attributes"]["lit"]) == (True, False)


def test_the_departures_machine_sells_five_cartons_and_five_lighters_a_shift():
    game = at_the_machine()
    assert (panel(game)["type"], ctx(game)["goods"]) == ("cigarette_machine", [
        {"id": "cigarette_carton", "name": CARTON, "price": 30, "stock": 5},
        {"id": "lighter", "name": "Lighter", "price": 10, "stock": 5}])
    game.perform("panel.buy", {"item_id": "cigarette_carton"})
    game.perform("panel.buy", {"item_id": "snack"})
    assert (game.player_data["credits"], carried(game)) == (970, {"cigarette_carton": 1})
    assert [item["stock"] for item in ctx(game)["goods"]] == [4, 5]
    assert notes(game) == ["Bought Carton of Cigarettes from the Departures vending machine for 30 credits."]


def test_the_machine_sells_out(app):
    game = at_the_machine()
    for _ in range(5):
        game.perform("panel.buy", {"item_id": "lighter"})
    page = html(app, game)
    assert "Lighter - 10 credits (0 left)" in page and "Carton of Cigarettes - 30 credits (5 left)" in page
    assert page.count(" disabled>Buy</button>") == 1
    game.perform("panel.buy", {"item_id": "lighter"})
    assert last_message(game) == ("Out of Stock", "Lighter is sold out at the Departures vending machine.")
    assert (carried(game), game.player_data["credits"]) == ({"lighter": 5}, 950)


def test_a_sale_the_player_cannot_pay_for_leaves_the_stock_alone():
    game = at_the_machine()
    game.player_data["credits"] = 29
    game.perform("panel.buy", {"item_id": "cigarette_carton"})
    assert last_message(game)[0] == "Insufficient Credits"
    assert game.player_data["cigarette_machine"] == {"cigarette_carton": 5, "lighter": 5}


def test_the_machine_is_out_of_reach_from_aboard_the_shuttle():
    game = board_shuttle(new_game())
    game.perform("room.vending_machine", {})
    assert panel(game) is None


def test_each_carton_keeps_its_own_cigarettes():
    game = give(new_game(), "cigarette_carton", "cigarette_carton", "cigarette", "cigarette", "lighter", "lighter")
    assert [(item["id"], item["quantity"]) for item in game.player_data["inventory"]] == [
        ("cigarette_carton", 1), ("cigarette_carton", 1), ("cigarette", 2), ("lighter", 2)]


def test_a_held_carton_is_opened_and_then_hands_a_cigarette_to_the_free_hand():
    game = holding("cigarette_carton")
    assert hand_actions(game) == [["open"], []]
    held(game, "left", "take_cigarette")
    assert game.player_data["hands"]["right"] is None
    held(game, "left", "open")
    assert last_message(game) == (CARTON, "You open the carton.")
    assert hand_actions(game) == [["take_cigarette"], []]
    held(game, "left", "take_cigarette")
    hands = game.player_data["hands"]
    assert (hands["right"]["id"], hands["right"]["attributes"]) == ("cigarette", {"lit": False})
    assert hands["left"]["attributes"] == {"open": True, "cigarettes": CIGARETTES_PER_CARTON - 1}
    assert last_message(game) == (CARTON, "You take a cigarette out of the carton. 4 left.")
    assert notes(game) == ["Took a cigarette out of the carton."]


def test_taking_a_cigarette_needs_a_free_hand():
    game = holding("lighter", "cigarette_carton")
    held(game, "right", "open")
    held(game, "right", "take_cigarette")
    assert last_message(game) == (CARTON, "You need a free hand to take a cigarette out.")
    assert game.player_data["hands"]["right"]["attributes"]["cigarettes"] == CIGARETTES_PER_CARTON
    assert game.player_data["hands"]["left"]["id"] == "lighter"


def test_an_empty_carton_is_still_an_item_to_put_away_and_drop():
    game = holding(right="cigarette_carton")
    game.player_data["hands"]["right"]["attributes"].update(open=True, cigarettes=1)
    held(game, "right", "take_cigarette")
    assert last_message(game) == (CARTON, "You take a cigarette out of the carton. The carton is empty now.")
    assert hand_actions(game) == [["light"], []]
    held(game, "right", "take_cigarette")
    game.perform("panel.unequip", {"side": "left"})
    assert carried(game) == {"cigarette": 1}
    game.perform("panel.unequip", {"side": "right"})
    item_action(game, index_of(game, "cigarette_carton"), "drop")
    assert carried(game) == {"cigarette": 1}
    assert game.floor_here()[0]["attributes"] == {"open": True, "cigarettes": 0}


def test_a_carton_put_away_open_is_still_open_when_it_is_held_again():
    game = holding("cigarette_carton")
    held(game, "left", "open")
    game.perform("panel.unequip", {"side": "left"})
    item_action(game, index_of(game, "cigarette_carton"), "equip")
    game.perform("panel.choose", {"side": "right"})
    assert hand_actions(game) == [[], ["take_cigarette"]]


def test_a_held_lighter_is_turned_on_and_off():
    game = holding("lighter")
    assert (hand_actions(game), ctx(game)["hands"][0]["held"]) == ([["turn_on"], []], "Lighter")
    held(game, "left", "turn_on")
    assert last_message(game) == ("Lighter", "You turn the lighter on. A small flame burns.")
    assert (hand_actions(game), ctx(game)["hands"][0]["held"]) == ([["turn_off"], []], "Lighter (lit)")
    held(game, "left", "turn_on")
    assert len(messages(game)) == 1
    held(game, "left", "turn_off")
    assert last_message(game) == ("Lighter", "You turn the lighter off.")
    assert game.player_data["hands"]["left"]["attributes"] == {"lit": False}


@pytest.mark.parametrize("panel_type", ["inventory", "hands"])
def test_a_lit_lighter_cannot_be_put_away(panel_type):
    game = holding("lighter")
    held(game, "left", "turn_on")
    reopen(game, panel_type)
    game.perform("panel.unequip", {"side": "left"})
    assert last_message(game) == ("Lighter", "Close your lighter, or you will light yourself on fire.")
    assert (game.player_data["hands"]["left"]["id"], carried(game)) == ("lighter", {})
    reopen(game, "inventory")
    held(game, "left", "turn_off")
    game.perform("panel.unequip", {"side": "left"})
    assert (game.player_data["hands"]["left"], carried(game)) == (None, {"lighter": 1})


def test_a_cigarette_is_lit_from_a_lit_lighter_in_the_other_hand():
    game = smoker(lighter_lit=False)
    assert hand_actions(game) == [["light"], ["turn_on"]]
    held(game, "left", "light")
    assert last_message(game) == ("Cigarette", "You need a lit lighter in your other hand to light it.")
    assert game.player_data["hands"]["left"]["attributes"] == {"lit": False}
    held(game, "right", "turn_on")
    held(game, "left", "light")
    assert last_message(game) == ("Cigarette", "You light the cigarette.")
    assert (hand_actions(game), ctx(game)["hands"][0]["held"]) == ([["smoke", "put_out"], ["turn_off"]],
                                                                   "Cigarette (lit)")


def test_a_cigarette_does_not_light_from_another_lit_cigarette_or_with_nothing():
    game = holding("cigarette", "cigarette")
    game.player_data["hands"]["right"]["attributes"]["lit"] = True
    held(game, "left", "light")
    game.player_data["hands"]["right"] = None
    held(game, "left", "light")
    assert reports(game) == ["Cigarette", "Cigarette"]
    assert game.player_data["hands"]["left"]["attributes"] == {"lit": False}


@pytest.mark.parametrize("taste", SMOKE_TASTES)
def test_smoking_a_lit_cigarette_uses_it_up_and_says_how_it_was(monkeypatch, taste):
    fix_random(monkeypatch, smoking, pick=lambda tastes: tastes[SMOKE_TASTES.index(taste)])
    game = smoker()
    held(game, "left", "smoke")
    assert game.player_data["hands"]["left"]["id"] == "cigarette"
    held(game, "left", "light")
    before = body(game)
    held(game, "left", "smoke")
    hands = game.player_data["hands"]
    assert (hands["left"], hands["right"]["id"], carried(game)) == (None, "lighter", {})
    assert last_message(game) == ("Cigarette", f"You smoke the cigarette. It was {taste}.")
    assert notes(game) == [f"Smoked a cigarette. It was {taste}."]
    assert body(game) == before


def test_smoking_picks_one_of_the_six_ways_it_can_taste():
    game = smoker()
    held(game, "left", "light")
    held(game, "left", "smoke")
    assert last_message(game)[1].removeprefix("You smoke the cigarette. It was ").rstrip(".") in (
        "smooth", "harsh", "tasty", "disgusting", "relaxing", "tiring")


def test_a_lit_cigarette_cannot_be_put_away_until_it_is_put_out():
    game = give(smoker(), "cigarette")
    held(game, "left", "light")
    game.perform("panel.unequip", {"side": "left"})
    assert last_message(game) == ("Cigarette", "Put out your cigarette, or you will light yourself on fire.")
    assert carried(game) == {"cigarette": 1}
    held(game, "left", "put_out")
    assert last_message(game) == ("Cigarette", "You put the cigarette out.")
    assert (hand_actions(game)[0], ctx(game)["hands"][0]["held"]) == (["light"], "Cigarette")
    game.perform("panel.unequip", {"side": "left"})
    assert carried(game) == {"cigarette": 2}


def test_a_held_action_needs_an_item_in_that_hand_that_offers_it():
    game = holding("lighter", "trowel")
    assert hand_actions(game) == [["turn_on"], []]
    for side, name in (("left", "open"), ("left", "smoke"), ("left", "not_an_action"), ("right", "turn_on")):
        held(game, side, name)
    game.player_data["hands"]["left"] = None
    held(game, "left", "turn_on")
    assert messages(game) == []
    assert hand_actions(game) == [[], []]


def test_the_inventory_shows_the_held_actions_and_the_hands_panel_does_not(app):
    game = holding("cigarette_carton", "lighter")
    page = html(app, game)
    assert page.count('data-action="panel.held_action"') == 2
    assert ">Open</button>" in page and ">Turn On</button>" in page
    assert page.index(">Open</button>") < page.index(">Unequip</button>")
    page = html(app, reopen(game, "hands"))
    assert 'data-action="panel.held_action"' not in page and page.count(">Unequip</button>") == 2
