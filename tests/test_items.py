import json
import subprocess
import sys
from pathlib import Path

from helpers import (
    drain,
    give,
    index_of,
    item_action,
    last_message,
    new_game,
    notes,
    panel,
    reports,
    select_item,
    tick_after,
)
from space_online.game.helper_methods.artifacts import new_artifact
from space_online.game.helper_methods.needs import DEFAULT_FEEDS, DEFAULT_QUENCHES
from space_online.game.objects.drinks import DRINKS_MENU, drink_item
from space_online.game.objects.items import (
    ALL_ITEMS,
    add_to_inventory,
    get_item_definition,
    inventory_item_count,
    remove_one_from_inventory,
)
from space_online.game.special_rooms.quarters import REST_HEAL_PER_MINUTE


def test_unknown_items_have_no_definition():
    assert get_item_definition("flux_capacitor") is None


def test_items_stack_by_id_but_containers_never_do():
    game = give(new_game(), "snack", "snack", "basic_tools", "basic_tools")
    assert [(item["id"], item["quantity"]) for item in game.player_data["inventory"]] == [
        ("snack", 2), ("basic_tools", 1), ("basic_tools", 1)]
    assert inventory_item_count(game.player_data) == 4
    assert remove_one_from_inventory(game.player_data, 9) is None


def test_the_inventory_lists_stacks_and_hands():
    game = give(new_game(), "snack", "snack", "medkit")
    game.player_data["hands"]["left"] = get_item_definition("trowel")
    game.open_panel("inventory")
    ctx = panel(game)["ctx"]
    assert [row["label"] for row in ctx["item_rows"]] == ["Snack x 2", "Medkit"]
    assert [row["held"] for row in ctx["hands"]] == ["Trowel", None]
    assert (ctx["selected"], ctx["can_examine"], ctx["can_act"]) == (None, False, False)
    game.perform("panel.select", {"index": 1})
    ctx = panel(game)["ctx"]
    assert (ctx["selected"], ctx["can_examine"], ctx["can_act"]) == (1, True, True)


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
    assert [message for _, message, _ in game._messages] == [
        "Could not identify the selected item.", "Cannot perform actions on this item."]


def test_an_item_with_nothing_to_do_says_so():
    game = new_game()
    add_to_inventory(game.player_data, {"id": "pebble", "name": "Pebble", "actions": ["examine"]})
    select_item(game, index_of(game, "pebble"))
    game.perform("panel.actions", {})
    assert last_message(game) == ("No Actions", "No special actions available for Pebble.")
    assert panel(game)["type"] == "inventory"


def test_tools_offer_drop_but_not_use():
    game = give(new_game(), "wrench")
    select_item(game, index_of(game, "wrench"))
    game.perform("panel.actions", {})
    ctx = panel(game)["ctx"]
    assert (ctx["title"], [a["name"] for a in ctx["actions"]]) == ("Actions: Wrench", ["drop"])
    game.perform("panel.item_action", {"name": "use"})
    assert game._messages == []


def registered_by_the_game():
    """The inventory action names and the held action names registered once the game is loaded. A fresh interpreter
    loads it, so a module that only a test imports does not count."""
    script = ("import json; import space_online.game.main; from space_online.game.objects import items; "
              "print(json.dumps([list(items._ITEM_ACTIONS), list(items._HELD_ACTIONS)]))")
    result = subprocess.run([sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_the_game_registers_every_action_an_item_names():
    """Examine is the inventory's own button, so it is the one name that is not an item action."""
    item_actions, held_actions = registered_by_the_game()
    definitions = [*ALL_ITEMS.values(), new_artifact(), drink_item("Beer", DRINKS_MENU["Beer"])]
    named = {action for item in definitions for action in item["actions"]} - {"examine"}
    held = {action for item in definitions for action in item.get("held_actions", [])}
    assert (named - set(item_actions), held - set(held_actions)) == (set(), set())


def test_every_item_that_offers_use_does_something_when_used():
    for item_id in ALL_ITEMS:
        game = give(new_game(), item_id)
        select_item(game, 0)
        game.perform("panel.actions", {})
        if "use" not in [action["name"] for action in panel(game)["ctx"]["actions"]]:
            continue
        drain(game)
        game.perform("panel.item_action", {"name": "use"})
        assert reports(game) or panel(game)["type"] != "item_actions", item_id


def test_reading_a_book_and_the_station_map():
    game = give(new_game(), "welcome_guide", "station_map")
    item_action(game, index_of(game, "welcome_guide"), "read")
    ctx = panel(game)["ctx"]
    assert (ctx["title"], ctx["is_map"]) == ("Reading: Welcome Guide", False)
    assert ctx["content"] == get_item_definition("welcome_guide")["attributes"]["content"]
    item_action(game, index_of(game, "station_map"), "read")
    assert panel(game)["ctx"]["is_map"]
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
    assert game.view()["floor"] == [{"index": 0, "label": "Snack x 2"}, {"index": 1, "label": "Wrench"}]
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
    assert game.view()["floor"] == [{"index": 0, "label": "Wrench"}]
    game.perform("room.door", {})
    game.perform("game.pick_up", {"index": 0})
    assert len(game.player_data["inventory"]) == 1


def drink(alcoholic):
    return {"id": "drink_test", "name": "Test Drink", "description": "", "category": "Drink",
            "attributes": {"alcoholic": alcoholic, "alcohol_content": 5 if alcoholic else 0},
            "actions": ["examine", "drink", "drop"]}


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
    assert last_message(game) == ("Aloe", "The aloe soothes your burns.\n\nBurn: 15% → 5%")
    assert notes(game)[-1] == "Used an aloe leaf on your burns."
    assert game.player_data["inventory"] == []


def test_aloe_is_kept_when_there_are_no_burns():
    game = give(new_game(), "aloe")
    game.player_data["damage"]["poison"] = 30
    item_action(game, index_of(game, "aloe"), "use")
    assert last_message(game) == ("Aloe", "You have no burns for the aloe to soothe.")
    assert (len(game.player_data["inventory"]), game.player_data["damage"]["poison"]) == (1, 30)


def open_toolkit(game):
    item_action(game, index_of(game, "basic_tools"), "use")
    return panel(game)


def putting_back_the_screwdriver():
    """A Basic Tools set without its Screwdriver, the Screwdriver in the inventory and the put-back list open."""
    game = give(new_game(), "basic_tools", "screwdriver")
    game.player_data["inventory"][0]["attributes"]["contents"].pop(1)
    open_toolkit(game)
    game.perform("panel.put_back", {})
    return game


def test_pulling_tools_out_of_the_set_and_putting_them_back():
    game = give(new_game(), "basic_tools")
    assert open_toolkit(game)["ctx"] == {"contents": ["Wrench", "Screwdriver", "Wirecutters"], "selected": None}
    game.perform("panel.select", {"index": 1})
    assert panel(game)["ctx"]["selected"] == 1
    game.perform("panel.pull_out", {})
    assert panel(game)["ctx"]["contents"] == ["Wrench", "Wirecutters"]
    assert game.player_data["inventory"][-1]["id"] == "screwdriver"
    game.perform("panel.put_back", {})
    assert panel(game)["ctx"]["tools"] == [{"index": 1, "label": "Screwdriver"}]
    game.perform("panel.confirm", {})
    assert last_message(game) == ("Put Back", "Select a tool first.")
    game.perform("panel.select", {"index": 1})
    game.perform("panel.confirm", {})
    assert panel(game)["ctx"]["contents"] == ["Wrench", "Wirecutters", "Screwdriver"]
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
    assert panel(game)["ctx"]["selected"] is None


def test_nothing_to_put_back():
    game = give(new_game(), "basic_tools")
    open_toolkit(game)
    game.perform("panel.put_back", {})
    assert last_message(game) == ("Put Back", "No matching tools in your inventory to put back\n"
                                              "(or those slots are already filled).")


def test_putting_back_a_tool_whose_slot_was_filled_meanwhile():
    game = putting_back_the_screwdriver()
    game.perform("panel.select", {"index": 1})
    game.player_data["inventory"][0]["attributes"]["contents"].append(get_item_definition("screwdriver"))
    game.perform("panel.confirm", {})
    assert last_message(game) == ("Put Back", "That tool slot is already filled.")
    assert panel(game)["type"] == "basic_tools"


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
    assert game._messages == []


def test_holding_and_putting_away_equippable_items():
    game = give(new_game(), "snack", "trowel", "trowel")
    game.open_panel("hands")
    ctx = panel(game)["ctx"]
    assert ctx["item_rows"] == [{"index": 1, "label": "Trowel x 2"}]
    game.perform("panel.select", {"index": 0})
    assert panel(game)["ctx"]["selected"] is None
    game.perform("panel.select", {"index": 1})
    assert [row["can_equip"] for row in panel(game)["ctx"]["hands"]] == [True, True]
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


def test_a_hand_that_does_not_exist_takes_nothing():
    game = give(new_game(), "trowel")
    game.open_panel("hands")
    game.perform("panel.select", {"index": 0})
    game.perform("panel.equip", {"side": "tail"})
    assert game.player_data["inventory"][0]["id"] == "trowel"


def test_equipping_from_the_item_menu():
    game = give(new_game(), "trowel")
    item_action(game, index_of(game, "trowel"), "equip")
    assert panel(game)["ctx"]["title"] == "Equip: Trowel"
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


def test_the_locker_hands_items_over_and_takes_them_back():
    game = new_game()
    game.perform("room.storage", {})
    ctx = panel(game)["ctx"]
    assert [row["label"] for row in ctx["locker"]] == ["Welcome Guide", "Station Map", "Emergency Rations",
                                                       "Basic Tools", "Medkit"]
    game.perform("panel.take", {"index": 4})
    assert panel(game)["ctx"]["inventory"] == [{"label": "Medkit"}]
    game.perform("panel.store", {"index": 0})
    assert panel(game)["ctx"]["locker"][0]["label"] == "Medkit"
    assert notes(game) == ["Took Medkit (medkit) from locker.", "Stored Medkit (medkit) in locker."]
    game.perform("panel.take", {"index": 9})
    game.perform("panel.store", {"index": 9})
    assert reports(game)[-2:] == ["Error", "Error"]


def test_quarters():
    game = new_game()
    screen = game.view()["screen"]
    assert (screen["type"], screen["name"], screen["job"], screen["credits"]) == ("quarters", "Ada", "Staff Assistant",
                                                                                1000)
    game.perform("room.computer", {})
    assert panel(game)["ctx"] == {}
    game.perform("panel.stock_market", {})
    assert panel(game)["type"] == "stock_market"
    game.ui["panels"] = []
    game.perform("room.not_an_action", {})
    game.perform("room.door", {})
    assert game.player_data["location"] == {"x": 0, "y": 0}


def test_resting_in_bed_mends_limbs_until_you_get_up_or_leave():
    game = new_game()
    game.player_data["limbs"].update(head=50, chest=97)
    game.perform("room.bed", {})
    assert last_message(game) == ("Bed", "You lie down to rest. Your limbs will mend while you stay in bed.")
    assert game.view()["screen"]["resting"] is True
    tick_after(game)
    assert (game.player_data["limbs"]["head"], game.player_data["limbs"]["chest"]) == (50 + REST_HEAL_PER_MINUTE, 100)
    game.perform("room.bed", {})
    assert last_message(game) == ("Bed", "You get out of bed.")
    tick_after(game)
    assert game.player_data["limbs"]["head"] == 50 + REST_HEAL_PER_MINUTE
    game.perform("room.bed", {})
    game.perform("room.door", {})
    tick_after(game)
    assert (game.player_data["resting"], game.player_data["limbs"]["head"]) == (False, 50 + REST_HEAL_PER_MINUTE)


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


def test_a_short_rest_adds_up_over_ticks():
    game = new_game()
    game.player_data["limbs"]["head"] = 50
    game.perform("room.bed", {})
    tick_after(game, 3)
    assert game.player_data["limbs"]["head"] == 50
    tick_after(game, 3)
    assert game.player_data["limbs"]["head"] == 51
