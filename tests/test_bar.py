import pytest

from helpers import (
    add_ingredients,
    away,
    buttons,
    clicks,
    crew,
    ctx,
    duty,
    duty_id,
    fix_random,
    give,
    give_duty,
    html,
    in_room,
    labels,
    last_message,
    listed,
    messages,
    notes,
    open_station,
    panel,
    serve,
)
from space_online.game.helper_methods.needs import DEFAULT_QUENCHES
from space_online.game.helper_methods import npc_movement
from space_online.game.objects.drinks import ALCOHOL_QUENCHES, MAX_GLASS_POURS, MIXED_DRINKS
from space_online.game.objects.items import ALL_ITEMS, add_to_inventory, get_item_definition
from space_online.game.special_rooms import bar
from space_online.game.maps.donut import BAR_KEY, MEDBAY_KEY


def test_an_absent_bartender_can_be_called(monkeypatch):
    game = in_room(BAR_KEY)
    bartender = away(crew(game, "Bartender"))
    assert buttons(game) == [("The bartender is away from the bar.", None),
                             (f"Call {bartender['name']}", "room.call_npc"), ("Socialize", "room.socialize")]
    game.perform("room.show_menu", {})
    assert game.ui["panels"] == []
    fix_random(monkeypatch, npc_movement)
    game.perform("room.call_npc", {"job": "Bartender"})
    assert last_message(game) == (
        "Call Successful", f"{bartender['name']} answers the call and heads back to their post.")
    assert bartender["on_duty"]


def test_an_unanswered_call(monkeypatch):
    game = in_room(BAR_KEY)
    bartender = away(crew(game, "Bartender"))
    fix_random(monkeypatch, npc_movement, roll=0.99)
    game.perform("room.call_npc", {"job": "Bartender"})
    assert last_message(game) == ("No Answer", f"{bartender['name']} doesn't answer. Maybe try calling again later.")
    assert not bartender["on_duty"]


def test_calling_a_jailed_bartender():
    game = in_room(BAR_KEY)
    jailed = crew(game, "Bartender")
    jailed.update(in_jail=True, jail_release_at_seconds=60)
    game.perform("room.call_npc", {"job": "Bartender"})
    assert last_message(game) == ("In Jail", f"{jailed['name']} is in jail and will be released in 1m 0s.")


@pytest.mark.parametrize("department, job, call", [
    ("Civilian", "Staff Assistant", "Doctor"),
    ("Civilian", "Bartender", "Bartender"),
    ("Administration", "Head of Personnel", "Bartender"),
])
def test_calls_only_reach_someone_else_who_works_here(department, job, call):
    game = in_room(BAR_KEY, department, job)
    game.perform("room.call_npc", {"job": call})
    assert messages(game) == []


def test_a_jailed_bartender_shows_when_they_get_out():
    game = in_room(BAR_KEY)
    jailed = crew(game, "Bartender")
    jailed.update(in_jail=True, jail_release_at_seconds=60)
    assert buttons(game)[0] == (f"{jailed['name']} is in jail and will be released in 1m 0s.", None)


def with_delivery(game, item="tomato", label="a tomato", reward=120):
    give_duty(game, kind="deliver", giver="Bartender", room=BAR_KEY, item=item, label=label, reward=reward,
              summary="Bring it")
    return game


def deliver(game):
    game.perform("room.complete_duty", {"duty_id": duty_id(game)})


def test_delivering_an_errand_item_pays_the_reward():
    game = with_delivery(in_room(BAR_KEY, "Civilian", "Botanist"))
    credits = game.player_data["credits"]
    assert buttons(game) == [("Deliver Tomato", "room.complete_duty"), ("Order Drinks", "room.show_menu"),
                             ("Socialize", "room.socialize")]
    add_to_inventory(game.player_data, {**get_item_definition("tomato"), "quantity": 2})
    deliver(game)
    assert (game.player_data["credits"], game.player_data["inventory"][0]["quantity"]) == (credits + 120, 1)
    assert (game.player_data["duties"], game.player_data["round"]["duties_done"]) == ([], 1)
    assert last_message(game) == ("Duty Done", "The Bartender takes a tomato and pays you 120 credits.")
    assert notes(game)[-1] == "Delivered a tomato to the Bartender for 120 credits."
    assert ("Deliver Tomato", "room.complete_duty") not in buttons(game)


def test_a_delivery_needs_the_item():
    game = with_delivery(in_room(BAR_KEY, "Civilian", "Botanist"))
    credits = game.player_data["credits"]
    deliver(game)
    assert last_message(game) == ("Nothing to Deliver", "You don't have a tomato to deliver.")
    assert (game.player_data["credits"], duty(game)["reward"]) == (credits, 120)


def test_deliveries_wait_for_the_giver_and_the_right_room():
    game = in_room(BAR_KEY, "Civilian", "Botanist")
    credits = game.player_data["credits"]
    give(game, "tomato")
    game.perform("room.complete_duty", {"duty_id": "none"})
    with_delivery(game)
    game.player_data["duties"][0]["room"] = MEDBAY_KEY
    deliver(game)
    game.player_data["duties"][0]["room"] = BAR_KEY
    away(crew(game, "Bartender"))
    assert ("Deliver Tomato", "room.complete_duty") not in buttons(game)
    deliver(game)
    assert (messages(game), game.player_data["credits"]) == ([], credits)


def drink_order(game, drink="drink_screwdriver", patron="Morgan Yu", reward=20):
    give_duty(game, kind="serve", room=BAR_KEY, item=drink, patron=patron, reward=reward, summary="Serve it")
    game.ui["room_mode"] = "service_station"
    return game


def test_serving_a_drink_order_from_stock():
    game = drink_order(in_room(BAR_KEY, "Civilian", "Bartender"))
    credits = game.player_data["credits"]
    assert ("Serve Screwdriver to Morgan Yu", "room.serve_order") in buttons(game)
    order_id = duty_id(game)
    serve(game)
    assert last_message(game) == ("Not in Stock", "There's no Screwdriver ready. Mix one first.")
    game.player_data["bar_mixed_stock"]["drink_screwdriver"] = 2
    serve(game)
    assert (game.player_data["bar_mixed_stock"], game.player_data["credits"]) == (
        {"drink_screwdriver": 1}, credits + 20)
    assert last_message(game) == ("Duty Done", "You serve Morgan Yu a Screwdriver. They pay you 20 credits.")
    assert notes(game)[-1] == "Served a Screwdriver to Morgan Yu for 20 credits."
    game.perform("room.serve_order", {"duty_id": order_id})
    assert game.player_data["bar_mixed_stock"] == {"drink_screwdriver": 1}


def test_several_orders_wait_at_once_and_each_is_served_by_its_own_button():
    game = drink_order(drink_order(in_room(BAR_KEY, "Civilian", "Bartender")), drink="drink_mojito",
                       patron="Sally Ride", reward=30)
    assert labels(game)[-3:-1] == ["Serve Screwdriver to Morgan Yu", "Serve Mojito to Sally Ride"]
    game.player_data["bar_mixed_stock"]["drink_mojito"] = 1
    game.perform("room.serve_order", {"duty_id": game.player_data["duties"][1]["id"]})
    assert [entry["item"] for entry in game.player_data["duties"]] == ["drink_screwdriver"]


def test_other_errands_are_not_served_at_the_bar():
    game = with_delivery(in_room(BAR_KEY, "Civilian", "Bartender"))
    game.ui["room_mode"] = "service_station"
    assert labels(game)[-1] == "Back to Station Menu"
    serve(game)
    assert messages(game) == []


def order(game, drink, category=None):
    game.ui["panels"] = []
    game.perform("room.show_menu", {})
    if category:
        game.perform("panel.category", {"name": category})
    game.perform("panel.select", {"id": drink})
    game.perform("panel.order", {})


def test_drinks_are_free_for_the_bartender():
    game = in_room(BAR_KEY, "Civilian", "Bartender")
    game.player_data["bar_mixed_stock"]["drink_screwdriver"] = 1
    game.ui["room_mode"] = "service_station"
    game.perform("room.show_menu", {})
    shown = [row["label"] for row in ctx(game)["rows"]]
    assert "Beer - free" in shown and "Screwdriver (Qty: 1) - free" in shown
    game.player_data["credits"] = 0
    order(game, "drink_beer")
    assert (game.player_data["credits"], game.player_data["inventory"][0]["id"]) == (0, "drink_beer")
    assert last_message(game) == ("Order Successful",
                                  "You pour yourself a Beer on the house. It has been added to your inventory.")
    assert notes(game)[-1] == "Poured a Beer on the house. Added to inventory."


def test_socializing(monkeypatch):
    game = in_room(BAR_KEY)
    fix_random(monkeypatch, bar, pick=lambda options: options[2])
    game.perform("room.socialize", {})
    assert last_message(game) == ("Socializing", bar.CONVERSATIONS[2])


def test_ordering_a_drink():
    game = in_room(BAR_KEY)
    credits = game.player_data["credits"]
    order(game, "drink_beer")
    assert game.player_data["credits"] == credits - 10
    drink = game.player_data["inventory"][0]
    assert (drink["id"], drink["attributes"]["alcohol_content"], drink["attributes"]["quenches"]) == (
        "drink_beer", 1, ALCOHOL_QUENCHES)
    assert last_message(game) == ("Order Successful",
                                  "You've ordered a Beer for 10 credits. It has been added to your inventory.")
    order(game, "drink_water")
    assert game.player_data["inventory"][1]["attributes"]["quenches"] == DEFAULT_QUENCHES


def test_ordering_needs_a_drink_and_the_credits():
    game = in_room(BAR_KEY)
    game.perform("room.show_menu", {})
    game.perform("panel.order", {})
    assert last_message(game) == ("Selection Needed", "Please select a drink first")
    game.player_data["credits"] = 5
    order(game, "drink_beer")
    assert last_message(game) == ("Insufficient Credits", "You don't have enough credits to order Beer.")
    assert game.player_data["inventory"] == []


def test_ordering_a_mixed_drink_takes_one_from_stock():
    game = in_room(BAR_KEY)
    game.player_data["bar_mixed_stock"] = {"drink_screwdriver": 2}
    order(game, "drink_screwdriver", category="Mixed Drinks")
    assert game.player_data["bar_mixed_stock"] == {"drink_screwdriver": 1}
    assert ctx(game)["selected"] == "drink_screwdriver"


def test_the_last_mixed_drink_leaves_the_menu():
    game = in_room(BAR_KEY)
    game.player_data["bar_mixed_stock"] = {"drink_screwdriver": 1}
    order(game, "drink_screwdriver", category="Mixed Drinks")
    assert game.player_data["bar_mixed_stock"] == {}
    assert game.player_data["inventory"][0]["attributes"]["alcohol_content"] == 2
    context = ctx(game)
    assert (context["rows"], context["selected"]) == ([], None)


def test_the_drink_menu_filters_by_category():
    game = in_room(BAR_KEY)
    game.player_data["bar_mixed_stock"] = {"drink_screwdriver": 2, "drink_gin_and_tonic": 0}
    game.perform("room.show_menu", {})
    context = ctx(game)
    assert "Screwdriver (Qty: 2) - 25 credits" in [row["label"] for row in context["rows"]]
    assert context["description"] == "Select a drink to see its description"
    game.perform("panel.select", {"id": "drink_beer"})
    game.perform("panel.category", {"name": "Non-Alcoholic"})
    context = ctx(game)
    assert ("drink_beer" not in [row["id"] for row in context["rows"]]
            and "drink_water" in [row["id"] for row in context["rows"]])
    assert context["selected"] is None
    game.perform("panel.select", {"id": "drink_beer"})
    game.perform("panel.category", {"name": "Free Drinks"})
    assert ctx(game)["category"] == "Non-Alcoholic"
    game.perform("panel.select", {"id": "drink_water"})
    assert ctx(game)["description"] == "A glass of water. Refreshing and healthy."
    game.ui["panels"][-1]["selected"] = "drink_beer"
    assert ctx(game)["selected"] is None


def test_alcoholic_drinks_include_mixed_drinks_with_a_spirit():
    game = in_room(BAR_KEY)
    game.player_data["bar_mixed_stock"] = {"drink_screwdriver": 1}
    game.perform("room.show_menu", {})
    game.perform("panel.category", {"name": "Alcoholic"})
    drinks = [row["id"] for row in ctx(game)["rows"]]
    assert "drink_screwdriver" in drinks and "drink_beer" in drinks and "drink_water" not in drinks


def test_the_bartender_works_the_station():
    game = in_room(BAR_KEY, "Civilian", "Bartender")
    assert buttons(game) == [("Enter Bartender Station", "room.open_station"), ("Lock/Unlock Door", "room.toggle_door"),
                             ("Room Options", "room.set_mode")]
    game.perform("room.open_station", {"mode": "service_station"})
    assert labels(game) == ["Mix Drinks", "View Recipes", "Serve Regular Drinks", "Service Window",
                            "Back to Station Menu"]
    game.perform("room.show_menu", {})
    assert panel(game)["type"] == "drink_menu"
    game.ui["panels"] = []
    game.perform("room.show_recipes", {})
    assert panel(game)["type"] == "recipes"
    game.ui["panels"] = []
    game.perform("room.set_mode", {"mode": "options"})
    assert buttons(game) == [("Socialize", "room.socialize"), ("Back to Station Menu", "room.set_mode")]
    game.perform("room.set_mode", {"mode": "service_station"})
    assert game.ui["room_mode"] == "options"
    game.perform("room.toggle_door", {})
    assert game.ship_map[BAR_KEY]["locked"]


def test_an_unknown_room_mode_shows_the_station_menu():
    game = in_room(BAR_KEY, "Civilian", "Bartender")
    game.ui["room_mode"] = "dance_floor"
    assert buttons(game)[0] == ("Enter Bartender Station", "room.open_station")


def test_only_the_bartender_gets_the_station():
    game = in_room(BAR_KEY)
    game.perform("room.open_station", {"mode": "service_station"})
    game.perform("room.toggle_door", {})
    game.ui["room_mode"] = "service_station"
    assert buttons(game)[0] == ("Order Drinks", "room.show_menu")
    assert not game.ship_map[BAR_KEY]["locked"]


def mixer():
    return open_station(in_room(BAR_KEY, "Civilian", "Bartender"), "service_station", "show_mixer")


def test_mixing_a_known_recipe_stocks_the_bar():
    game = mixer()
    add_ingredients(game, "Vodka", "Orange Juice")
    assert listed(ctx(game)["glass"]) == ["Vodka", "Orange Juice"]
    game.perform("panel.mix", {})
    context = ctx(game)
    assert context["result"] == {
        "text": f"Success! You've mixed a Screwdriver.\n{ALL_ITEMS['drink_screwdriver']['description']}\n(Qty: 1)",
        "tone": "ok"}
    assert context["glass"] == []
    assert game.player_data["bar_mixed_stock"] == {"drink_screwdriver": 1}


@pytest.mark.parametrize("glass, feedback", [
    ([], "You need to add ingredients first!"),
    (["Vodka", "Gin", "Rum", "Cola", "Sugar", "Salt"], "You've created an unknown concoction. This has too many "
                                                       "ingredients - most cocktails use only a few."),
    (["Cola", "Sugar"], "You've created an unknown concoction. Most mixed drinks need a spirit as the base "
                        "(like Vodka, Rum, or Whiskey)."),
    (["Vodka", "Gin"], "You've created an unknown concoction. This is just a mix of different spirits. Try adding "
                       "some mixers or modifiers."),
    (["Vodka", "Salt"], "You've created an unknown concoction. This combination doesn't match any known recipe. "
                        "Try a different mix."),
])
def test_mixes_that_do_not_work_explain_why(glass, feedback):
    game = mixer()
    add_ingredients(game, *glass)
    game.perform("panel.mix", {})
    assert ctx(game)["result"]["text"] == feedback
    assert game.player_data["bar_mixed_stock"] == {}


def test_the_hint_for_a_crowded_glass_quotes_no_number():
    game = mixer()
    add_ingredients(game, "Vodka", "Gin", "Rum", "Cola", "Sugar", "Salt")
    game.perform("panel.mix", {})
    assert [character for character in ctx(game)["result"]["text"] if character.isdigit()] == []


def test_the_citrus_juices_are_shelved_once_with_the_mixers():
    game = mixer()
    shelved_under = {"Lemon Juice": [], "Lime Juice": []}
    for category in ("Spirits", "Mixers", "Modifiers", "Specials"):
        game.perform("panel.category", {"name": category})
        for juice in shelved_under:
            if juice in listed(ctx(game)["ingredients"]):
                shelved_under[juice].append(category)
    assert shelved_under == {"Lemon Juice": ["Mixers"], "Lime Juice": ["Mixers"]}


def test_the_glass_holds_a_limited_number_of_pours():
    game = mixer()
    add_ingredients(game, *["Water"] * (MAX_GLASS_POURS + 1))
    assert last_message(game) == ("Mixer", "The glass is full.")
    assert len(ctx(game)["glass"]) == MAX_GLASS_POURS


def test_ingredients_come_from_the_shown_category():
    game = mixer()
    game.perform("panel.category", {"name": "Spirits"})
    context = ctx(game)
    shelved = listed(context["ingredients"])
    assert (context["heading"], "Vodka" in shelved, "Cola" in shelved) == ("--- Spirits ---", True, False)
    add_ingredients(game, "Cola", "Moonshine", "Gin")
    assert listed(ctx(game)["glass"]) == ["Gin"]
    game.perform("panel.category", {"name": "Snacks"})
    assert ctx(game)["category"] == "Spirits"


def test_taking_ingredients_back_out_of_the_glass():
    game = mixer()
    add_ingredients(game, "Vodka", "Cola", "Sugar")
    game.perform("panel.select_glass", {"index": 1})
    assert ctx(game)["selected_glass"] == 1
    game.perform("panel.remove_ingredient", {})
    game.perform("panel.remove_ingredient", {})
    assert listed(ctx(game)["glass"]) == ["Vodka", "Sugar"]
    game.perform("panel.select_glass", {"index": 0})
    game.perform("panel.clear_glass", {})
    context = ctx(game)
    assert (context["glass"], context["selected_glass"]) == ([], None)


def recipe_names(game):
    return [[recipe["name"] for recipe in section["recipes"]] for section in ctx(game)["sections"]]


def test_the_recipe_book_by_category():
    game = mixer()
    game.perform("panel.recipes", {})
    assert [section["title"] for section in ctx(game)["sections"]] == [
        "BASIC COCKTAILS", "ADVANCED COCKTAILS", "STATION SPECIALTIES"]
    game.perform("panel.category", {"name": "special"})
    assert recipe_names(game) == [["Nebula Cloud", "Quantum Fizz", "Solar Flare", "Space Blaster"]]
    game.perform("panel.category", {"name": "basic"})
    assert recipe_names(game)[0][0] == "Daiquiri"
    game.perform("panel.category", {"name": "advanced"})
    assert len(recipe_names(game)[0]) == len(MIXED_DRINKS) - 9
    game.perform("panel.category", {"name": "cursed"})
    assert len(recipe_names(game)[0]) == len(MIXED_DRINKS) - 9


def test_searching_recipes_by_name_ingredient_or_description():
    game = mixer()
    game.perform("panel.recipes", {})
    game.perform("panel.search", {"query": "  SCREWDRIVER "})
    context = ctx(game)
    assert (context["header"], recipe_names(game), context["empty_message"]) == (
        "SEARCH RESULTS FOR 'screwdriver'", [["Screwdriver"]], None)
    game.perform("panel.search", {"query": "tonic water"})
    assert "Gin and Tonic" in recipe_names(game)[0]
    game.perform("panel.search", {"query": "classic mix"})
    assert "Screwdriver" in recipe_names(game)[0]
    game.perform("panel.search", {"query": "x" * 200})
    assert ctx(game)["empty_message"] == "No recipes found matching your search."
    assert len(game.ui["panels"][-1]["query"]) == 100
    game.perform("panel.category", {"name": "basic"})
    assert ctx(game)["query"] == ""


def test_the_ingredient_list_puts_each_ingredient_in_one_place():
    game = mixer()
    game.perform("panel.recipes", {})
    game.perform("panel.ingredients", {})
    sections = dict(ctx(game)["sections"])
    listed = [name for names in sections.values() for name in names]
    assert len(listed) == len(set(listed))
    assert "Lemon Juice" in sections["MIXERS"] and "Lemon Juice" not in sections["MODIFIERS"]
    assert sections["SPIRITS"] == sorted(sections["SPIRITS"])


def test_a_click_on_a_glass_row_that_has_changed_picks_nothing(app):
    game = mixer()
    add_ingredients(game, "Vodka", "Cola", "Sugar")
    cola = next(click for click in clicks(html(app, game), "Cola") if click[0] == "panel.select_glass")
    game.perform("panel.select_glass", {"index": 0})
    game.perform("panel.remove_ingredient", {})
    game.perform(*cola)
    assert ctx(game)["selected_glass"] is None
    game.perform("panel.select_glass", {"index": 0, "id": "drink_cola"})
    assert ctx(game)["selected_glass"] == 0
