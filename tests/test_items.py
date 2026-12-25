import json

import pytest

from helpers import (
    clicks,
    ctx,
    drain,
    fresh_interpreter,
    give,
    hold,
    html,
    index_of,
    item_action,
    last_message,
    messages,
    new_game,
    notes,
    panel,
    reports,
    select_item,
)
from space_online.game.helper_methods.artifacts import new_artifact
from space_online.game.helper_methods.needs import DEFAULT_FEEDS, DEFAULT_QUENCHES
from space_online.game.objects.botany_items import BOTANY_ITEMS
from space_online.game.objects.chemicals import CHEMICALS, CHEMISTRY_ITEMS
from space_online.game.objects.dishes import DISH_ITEMS
from space_online.game.objects.drinks import DRINK_ITEMS
from space_online.game.objects.food import FOOD_ITEMS
from space_online.game.objects.ingredients import INGREDIENT_ITEMS
from space_online.game.objects.items import (
    ALL_ITEMS,
    FINDABLE_ITEM_IDS,
    add_to_inventory,
    get_item_definition,
    inventory_item_count,
    remove_one_from_inventory,
)
from space_online.game.objects.mining_items import MINING_ITEMS
from space_online.game.objects.smoking_items import SMOKING_ITEMS
from space_online.game.objects.weapons import WEAPON_ITEMS
from space_online.game.special_rooms.bar import MIXER
from space_online.game.special_rooms.chemistry import DISPENSER_STATION
from space_online.game.special_rooms.kitchen import STOVE
from space_online.game.special_rooms.shuttle import COFFEE_MACHINE

STATIONS = {station.panel: station for station in (MIXER, STOVE, DISPENSER_STATION, COFFEE_MACHINE)}
STATION_TABLES = (DRINK_ITEMS, DISH_ITEMS, INGREDIENT_ITEMS, CHEMICALS)


def test_items_stack_by_id_but_containers_never_do():
    game = give(new_game(), "snack", "snack", "basic_tools", "basic_tools")
    assert [(item["id"], item["quantity"]) for item in game.player_data["inventory"]] == [
        ("snack", 2), ("basic_tools", 1), ("basic_tools", 1)]
    assert inventory_item_count(game.player_data) == 4
    assert remove_one_from_inventory(game.player_data, 9) is None


def test_the_inventory_lists_stacks_and_hands():
    game = hold(give(new_game(), "snack", "snack", "medkit"), left="trowel")
    game.open_panel("inventory")
    context = ctx(game)
    assert [row["label"] for row in context["item_rows"]] == ["Snack x 2", "Medkit"]
    assert [row["held"] for row in context["hands"]] == ["Trowel", None]
    assert (context["selected"], context["can_examine"], context["can_act"]) == (None, False, False)
    game.perform("panel.select", {"index": 1})
    context = ctx(game)
    assert (context["selected"], context["can_examine"], context["can_act"]) == (1, True, True)


def test_examining_an_item():
    game = give(new_game(), "medkit")
    game.open_panel("inventory")
    game.perform("panel.select", {"index": 0})
    game.perform("panel.examine", {})
    assert last_message(game) == ("Examine: Medkit", "A standard first aid kit.")
    assert notes(game) == ["Examined the Medkit."]


def test_nothing_selected_means_nothing_to_examine_or_do():
    game = give(new_game(), "medkit")
    game.open_panel("inventory")
    game.perform("panel.select", {"index": 5})
    game.perform("panel.examine", {})
    game.perform("panel.actions", {})
    assert [message for _, message in messages(game)] == [
        "Could not identify the selected item.", "Cannot perform actions on this item."]


def test_an_item_with_nothing_to_do_says_so():
    game = new_game()
    add_to_inventory(game.player_data, {"id": "pebble", "name": "Pebble", "description": "A small grey stone.",
                                        "category": "Junk", "attributes": {}, "actions": []})
    select_item(game, index_of(game, "pebble"))
    game.perform("panel.actions", {})
    assert last_message(game) == ("No Actions", "No special actions available for Pebble.")
    assert panel(game)["type"] == "inventory"


def test_tools_offer_drop_but_not_use():
    game = give(new_game(), "wrench")
    select_item(game, index_of(game, "wrench"))
    game.perform("panel.actions", {})
    context = ctx(game)
    assert (context["title"], [a["name"] for a in context["actions"]]) == ("Actions: Wrench", ["drop"])
    game.perform("panel.item_action", {"name": "use"})
    assert messages(game) == []


def registered_by_the_game():
    """The inventory action names and the held action names registered once the game is loaded. A fresh interpreter
    loads it, so a module that only a test imports does not count."""
    script = ("import json; import space_online.game.main; "
              "from space_online.game.helper_methods.item_actions import held_action, item_action; "
              "print(json.dumps([list(item_action), list(held_action)]))")
    return json.loads(fresh_interpreter(script))


def test_the_game_registers_every_action_an_item_names():
    item_actions, held_actions = registered_by_the_game()
    definitions = [*ALL_ITEMS.values(), new_artifact()]
    named = {action for item in definitions for action in item["actions"]}
    held = {action for item in definitions for action in item.get("held_actions", [])}
    assert (named - set(item_actions), held - set(held_actions)) == (set(), set())


def test_every_item_that_offers_use_does_something_when_used():
    for item_id in ALL_ITEMS:
        game = give(new_game(), item_id)
        select_item(game, 0)
        game.perform("panel.actions", {})
        if "use" not in [action["name"] for action in ctx(game)["actions"]]:
            continue
        drain(game)
        game.perform("panel.item_action", {"name": "use"})
        assert reports(game) or panel(game)["type"] != "item_actions", item_id


def test_reading_a_book_and_the_station_map():
    game = give(new_game(), "welcome_guide", "station_map")
    item_action(game, index_of(game, "welcome_guide"), "read")
    context = ctx(game)
    assert (context["title"], context["is_map"]) == ("Reading: Welcome Guide", False)
    assert context["content"] == get_item_definition("welcome_guide")["attributes"]["content"]
    item_action(game, index_of(game, "station_map"), "read")
    assert ctx(game)["is_map"]
    assert notes(game) == ["Read the Welcome Guide.", "Read the Station Map."]


def test_a_panel_for_an_item_that_is_gone_closes():
    game = give(new_game(), "welcome_guide")
    item_action(game, index_of(game, "welcome_guide"), "read")
    game.player_data["inventory"].clear()
    assert panel(game)["type"] == "inventory"


def test_dropping_puts_one_down_where_you_stand_and_it_stays_there():
    game = give(new_game(), "snack", "snack", "wrench")
    item_action(game, index_of(game, "snack"), "drop")
    assert game.player_data["inventory"][0]["quantity"] == 1
    assert panel(game)["type"] == "inventory"
    assert last_message(game) == ("Drop", "You put the Snack down. It will stay here.")
    assert notes(game)[-1] == "Dropped the Snack."
    item_action(game, index_of(game, "snack"), "drop")
    item_action(game, index_of(game, "wrench"), "drop")
    assert game.player_data["inventory"] == []
    assert [(item["id"], item["quantity"]) for item in game.player_data["floor"]["-1,0"]] == [("snack", 2),
                                                                                           ("wrench", 1)]
    game.ui["panels"] = []
    assert game.view()["floor"] == [{"index": 0, "item_id": "snack", "label": "Snack x 2"},
                                    {"index": 1, "item_id": "wrench", "label": "Wrench"}]
    game.perform("room.door", {})
    assert game.view()["floor"] == []


def test_picking_up_takes_the_whole_stack_from_the_floor_where_you_stand():
    game = give(new_game(), "snack", "snack", "wrench")
    for item_id in ("snack", "snack", "wrench"):
        item_action(game, index_of(game, item_id), "drop")
    game.perform("game.pick_up", {"index": 0})
    assert game.player_data["inventory"] == []
    game.ui["panels"] = []
    game.perform("game.pick_up", {"index": 5})
    game.perform("game.pick_up", {"index": 0})
    assert [(item["id"], item["quantity"]) for item in game.player_data["inventory"]] == [("snack", 2)]
    assert last_message(game) == ("Pick Up", "You pick up the Snack x 2.")
    assert notes(game)[-1] == "Picked up the Snack."
    assert game.view()["floor"] == [{"index": 0, "item_id": "wrench", "label": "Wrench"}]
    game.perform("room.door", {})
    game.perform("game.pick_up", {"index": 0})
    assert len(game.player_data["inventory"]) == 1


def drink(alcoholic):
    return {"id": "drink_test", "name": "Test Drink", "description": "", "category": "Drink",
            "attributes": {"alcohol_content": 5 if alcoholic else 0},
            "actions": ["drink", "drop"]}


def test_drinking_adds_alcohol_only_for_alcoholic_drinks():
    game = new_game()
    add_to_inventory(game.player_data, drink(False))
    item_action(game, index_of(game, "drink_test"), "drink")
    assert last_message(game) == ("Drink", "You finish the Test Drink.\nThirst: 0%")
    game.player_data["needs"]["thirst"] = 70
    add_to_inventory(game.player_data, drink(True))
    item_action(game, index_of(game, "drink_test"), "drink")
    assert last_message(game) == ("Drink", f"You finish the Test Drink.\nThirst: {70 - DEFAULT_QUENCHES}%\n"
                                           "Alcohol: 5.0%")
    assert game.player_data["alcohol_percent"] == 5
    assert game.player_data["inventory"] == []


def test_eating():
    game = give(new_game(), "snack")
    item_action(game, index_of(game, "snack"), "eat")
    assert last_message(game) == ("Eat", "You eat the Snack.\nHunger: 0%")
    game.player_data["needs"]["hunger"] = 90
    give(game, "tomato", "emergency_rations")
    item_action(game, index_of(game, "tomato"), "eat")
    assert game.player_data["needs"]["hunger"] == 90 - DEFAULT_FEEDS
    item_action(game, index_of(game, "emergency_rations"), "eat")
    assert last_message(game) == ("Eat", f"You eat the Emergency Rations.\nHunger: {90 - DEFAULT_FEEDS - 50}%")
    assert game.player_data["inventory"] == []
    assert panel(game)["type"] == "inventory"


def test_a_medkit_heals_ten_percent_of_everything_hurt():
    game = give(new_game(), "medkit")
    game.player_data["limbs"]["head"] = 50
    game.player_data["damage"]["burn"] = 30
    item_action(game, index_of(game, "medkit"), "use")
    assert (game.player_data["limbs"]["head"], game.player_data["damage"]["burn"]) == (60, 20)
    assert last_message(game) == ("Medkit", "You use the medkit:\n\nHead: 50% → 60%\nBurn: 30% → 20%")
    assert game.player_data["inventory"] == []


def test_a_medkit_is_kept_when_nothing_needs_healing():
    game = give(new_game(), "medkit")
    item_action(game, index_of(game, "medkit"), "use")
    assert last_message(game) == ("Medkit", "You have nothing for the medkit to treat. It is not needed.")
    assert len(game.player_data["inventory"]) == 1


def test_aloe_soothes_burns_only():
    game = give(new_game(), "aloe")
    game.player_data["damage"]["burn"] = 15
    game.player_data["limbs"]["head"] = 50
    item_action(game, index_of(game, "aloe"), "use")
    assert (game.player_data["damage"]["burn"], game.player_data["limbs"]["head"]) == (5, 50)
    assert last_message(game) == ("Aloe", "You use the aloe:\n\nBurn: 15% → 5%")
    assert notes(game)[-1] == "Used an aloe."
    assert game.player_data["inventory"] == []


def test_aloe_is_kept_when_there_are_no_burns():
    game = give(new_game(), "aloe")
    game.player_data["damage"]["poison"] = 30
    item_action(game, index_of(game, "aloe"), "use")
    assert last_message(game) == ("Aloe", "You have nothing for the aloe to treat. It is not needed.")
    assert (len(game.player_data["inventory"]), game.player_data["damage"]["poison"]) == (1, 30)


def open_toolkit(game):
    item_action(game, index_of(game, "basic_tools"), "use")
    return panel(game)


def tool_names(game):
    return [tool["name"] for tool in ctx(game)["contents"]]


def putting_back_the_screwdriver():
    """A Basic Tools set without its Screwdriver, the Screwdriver in the inventory and the put-back list open."""
    game = give(new_game(), "basic_tools", "screwdriver")
    game.player_data["inventory"][0]["attributes"]["contents"].pop(1)
    open_toolkit(game)
    game.perform("panel.put_back", {})
    return game


def test_pulling_tools_out_of_the_set_and_putting_them_back():
    game = give(new_game(), "basic_tools")
    assert open_toolkit(game)["ctx"] == {
        "contents": [{"id": "wrench", "name": "Wrench"}, {"id": "screwdriver", "name": "Screwdriver"},
                     {"id": "wirecutters", "name": "Wirecutters"}],
        "selected": None}
    game.perform("panel.select", {"index": 1})
    assert ctx(game)["selected"] == 1
    game.perform("panel.pull_out", {})
    assert tool_names(game) == ["Wrench", "Wirecutters"]
    assert game.player_data["inventory"][-1]["id"] == "screwdriver"
    game.perform("panel.put_back", {})
    assert ctx(game)["tools"] == [{"index": 1, "label": "Screwdriver"}]
    game.perform("panel.confirm", {})
    assert last_message(game) == ("Put Back", "Select a tool first.")
    game.perform("panel.select", {"index": 1})
    game.perform("panel.confirm", {})
    assert tool_names(game) == ["Wrench", "Wirecutters", "Screwdriver"]
    assert notes(game)[-2:] == ["Pulled the Screwdriver out of the Basic Tools set.",
                                "Put the Screwdriver back into the Basic Tools set."]


def test_pulling_from_an_empty_set_or_without_a_pick():
    game = give(new_game(), "basic_tools")
    open_toolkit(game)
    game.perform("panel.pull_out", {})
    assert last_message(game) == ("Basic Tools", "Select a tool to pull out.")
    for _ in range(3):
        game.perform("panel.select", {"index": 0})
        game.perform("panel.pull_out", {})
    game.perform("panel.pull_out", {})
    assert last_message(game) == ("Basic Tools", "The set is empty.")
    game.perform("panel.select", {"index": 7})
    assert ctx(game)["selected"] is None


def test_nothing_to_put_back():
    game = give(new_game(), "basic_tools")
    open_toolkit(game)
    game.perform("panel.put_back", {})
    assert last_message(game) == ("Put Back", "No matching tools in your inventory to put back\n"
                                              "(or those slots are already filled).")


def test_putting_back_after_the_inventory_changed():
    game = putting_back_the_screwdriver()
    game.perform("panel.select", {"index": 1})
    game.player_data["inventory"].insert(1, get_item_definition("medkit"))
    game.perform("panel.confirm", {})
    assert last_message(game) == ("Error", "Inventory changed. Try again.")


def test_toolkit_panels_close_when_the_set_is_gone():
    game = putting_back_the_screwdriver()
    uid = game.player_data["inventory"].pop(0)["uid"]
    game.perform("panel.confirm", {})
    assert panel(game)["type"] == "inventory"
    game.open_panel("basic_tools", uid=uid)
    game.perform("panel.put_back", {})
    game.perform("panel.pull_out", {})
    assert messages(game) == []


def test_holding_and_putting_away_equippable_items():
    game = give(new_game(), "snack", "trowel", "trowel")
    game.open_panel("hands")
    context = ctx(game)
    assert context["item_rows"] == [{"index": 1, "label": "Trowel x 2"}]
    game.perform("panel.select", {"index": 0})
    assert ctx(game)["selected"] is None
    game.perform("panel.select", {"index": 1})
    assert [row["can_equip"] for row in ctx(game)["hands"]] == [True, True]
    game.perform("panel.equip", {"side": "left"})
    assert game.player_data["hands"]["left"]["name"] == "Trowel"
    assert "quantity" not in game.player_data["hands"]["left"]
    assert game.player_data["inventory"][1]["quantity"] == 1
    game.perform("panel.equip", {"side": "right"})
    assert game.player_data["hands"]["right"] is None
    game.perform("panel.select", {"index": 1})
    game.perform("panel.equip", {"side": "left"})
    assert last_message(game) == ("Hand Occupied", "Your left hand is already holding something. Unequip it first.")
    game.perform("panel.unequip", {"side": "left"})
    game.perform("panel.unequip", {"side": "left"})
    assert game.player_data["inventory"][1]["quantity"] == 2
    assert notes(game) == ["Equipped the Trowel to your left hand.", "Unequipped the Trowel from your left hand."]


@pytest.mark.swallows_errors
def test_a_hand_that_does_not_exist_takes_nothing():
    game = give(new_game(), "trowel")
    game.open_panel("hands")
    game.perform("panel.select", {"index": 0})
    game.perform("panel.equip", {"side": "tail"})
    assert game.player_data["inventory"][0]["id"] == "trowel"
    assert last_message(game) == ("Error", "That action could not be completed.")


def test_equipping_from_the_item_menu():
    game = give(new_game(), "trowel")
    item_action(game, index_of(game, "trowel"), "equip")
    assert ctx(game)["title"] == "Equip: Trowel"
    game.perform("panel.choose", {"side": "right"})
    assert game.player_data["hands"]["right"]["id"] == "trowel"
    assert panel(game)["type"] == "inventory"


def test_the_equip_menu_closes_when_its_item_is_gone():
    game = give(new_game(), "trowel")
    item_action(game, index_of(game, "trowel"), "equip")
    game.player_data["inventory"].clear()
    assert panel(game)["type"] == "inventory"


def test_equipping_an_item_that_is_gone():
    game = give(new_game(), "trowel")
    item_action(game, index_of(game, "trowel"), "equip")
    game.player_data["inventory"].clear()
    game.perform("panel.choose", {"side": "right"})
    assert last_message(game) == ("Error", "Invalid item index for equip.")


def test_eating_a_mutant_mends_what_it_says_it_does_and_royal_aloe_is_used_on_burns():
    game = give(new_game(), "golden_apple", "blood_tomato", "royal_aloe")
    game.player_data["limbs"].update(head=80, chest=95)
    item_action(game, index_of(game, "golden_apple"), "eat")
    assert last_message(game) == ("Eat", "You eat the Golden Apple.\nHunger: 0%\nHead: 80% → 90%\nChest: 95% → 100%")
    item_action(game, index_of(game, "blood_tomato"), "eat")
    assert last_message(game) == ("Eat", "You eat the Blood Tomato.\nHunger: 0%")
    game.player_data["damage"]["burn"] = 40
    item_action(game, index_of(game, "royal_aloe"), "use")
    assert (game.player_data["damage"]["burn"], game.player_data["inventory"]) == (15, [])


def test_a_second_click_on_a_locker_row_does_not_reach_the_item_that_moved_up(app):
    game = give(new_game(), "snack", "wrench")
    game.perform("room.storage", {})
    page = html(app, game)
    take, store = clicks(page, "Take")[0], clicks(page, "Store in Locker")[0]
    for click in (take, take, store, store):
        game.perform(*click)
    assert [item["id"] for item in game.player_data["inventory"]] == ["wrench", "welcome_guide"]
    assert (take, store) == (("panel.take", {"index": 0, "item_id": "welcome_guide"}),
                             ("panel.store", {"index": 0, "item_id": "snack"}))


def test_a_second_click_on_pick_up_does_not_reach_the_item_that_moved_up(app):
    game = new_game()
    game.floor_here().extend([dict(get_item_definition("snack")), dict(get_item_definition("wrench"))])
    pick_up = clicks(html(app, game), "Pick Up Snack")[0]
    for _ in range(2):
        game.perform(*pick_up)
    assert [item["id"] for item in game.player_data["inventory"]] == ["snack"]
    assert [item["id"] for item in game.floor_here()] == ["wrench"]
    assert pick_up == ("game.pick_up", {"index": 0, "item_id": "snack"})


def test_a_click_on_a_tool_row_that_has_changed_picks_nothing(app):
    game = give(new_game(), "basic_tools")
    open_toolkit(game)
    screwdriver = clicks(html(app, game), "Screwdriver")[0]
    game.perform(*screwdriver)
    assert ctx(game)["selected"] == 1
    game.perform("panel.pull_out", {})
    game.perform(*screwdriver)
    assert ctx(game)["selected"] is None
    game.player_data["inventory"].clear()
    game.perform(*screwdriver)
    assert (panel(game)["type"], reports(game)) == ("inventory", [])


def test_every_recipe_is_made_of_rows_in_the_item_table():
    recipes = {item_id: row["attributes"]["ingredients"] for item_id, row in ALL_ITEMS.items()
               if "ingredients" in row["attributes"]}
    assert {"drink_screwdriver", "drink_coffee", "dish_omelette", "burn_salve", "miracle_grow"} <= set(recipes)
    assert [(recipe, part) for recipe, parts in recipes.items() for part in parts if part not in ALL_ITEMS] == []


def test_every_shelf_an_item_names_is_a_group_of_a_real_mixing_station():
    shelved = [(item_id, station, group) for item_id, row in ALL_ITEMS.items()
               for station, group in row["attributes"].get("shelves", {}).items()]
    assert {station for _, station, _ in shelved} == set(STATIONS)
    for item_id, station, group in shelved:
        shelf = STATIONS[station].shelf
        assert item_id in shelf["All"][1], (item_id, station)
        if len(shelf) > 1:
            assert item_id in shelf.get(group, ("", ()))[1], (item_id, station, group)


def test_no_item_table_overwrites_a_row_of_another():
    tables = (FOOD_ITEMS, BOTANY_ITEMS, CHEMISTRY_ITEMS, MINING_ITEMS, WEAPON_ITEMS, SMOKING_ITEMS, *STATION_TABLES)
    assert [item_id for table in tables for item_id, row in table.items() if ALL_ITEMS[item_id] is not row] == []


def test_what_a_station_pours_plates_or_shelves_is_never_a_random_find():
    assert [item_id for table in STATION_TABLES for item_id in table if item_id in FINDABLE_ITEM_IDS] == []
    assert {"wrench", "tomato", "burn_salve"} <= set(FINDABLE_ITEM_IDS)
    assert {"fruit_acid", "drink_tomato_juice", "drink_carrot_juice", "drink_apple_juice"} <= {
        item_id for table in STATION_TABLES for item_id in table}
