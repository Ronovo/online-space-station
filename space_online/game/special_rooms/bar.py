import random

from space_online.game.helper_methods.item_actions import item_scanner
from space_online.game.helper_methods.mixing import (
    MixingStation,
    RecipeBook,
    in_section,
    register_mixing_station,
    register_recipe_book,
    stocked_shelf,
)
from space_online.game.helper_methods.ui_panels import register_panel
from space_online.game.helper_methods.window_stock import window_supply
from space_online.game.maps.donut import BAR_KEY
from space_online.game.objects.drinks import MAX_GLASS_POURS, MENU_DRINKS, MIXED_DRINKS
from space_online.game.objects.items import ALL_ITEMS, item_name, named, shelf_group
from space_online.game.special_rooms.service import ServiceCounter, ServiceRoom, make_for_stock, register_service_menu
from space_online.game.special_rooms.shared import button, room_action

CONVERSATIONS = [
    "You chat with a group of engineers about the latest station upgrades.",
    "A security officer shares stories about past incidents on the station.",
    "You overhear some interesting gossip about the captain's leadership style.",
    "A doctor tells you about a strange medical case they recently handled.",
    "Several crew members are discussing the latest sports match from Earth.",
    "You find yourself in a philosophical debate about space exploration with a scientist.",
]


@item_scanner("Bartender")
def drink_reading(item):
    """What a drink is mixed from. The things it is mixed from read as themselves."""
    if item.get("category") != "Drink":
        return "Not a drink."
    if item["id"] not in MIXED_DRINKS:
        return f"Plain {item['name']}. Nothing is mixed into it."
    return f"Mixed from {', '.join(item_name(ingredient) for ingredient in item['attributes']['ingredients'])}."


def _drink_categories(basic_drinks, mixed_drinks):
    all_drinks = basic_drinks + mixed_drinks
    alcoholic = [drink for drink in all_drinks if ALL_ITEMS[drink]["attributes"]["alcohol_content"]]
    return {
        "All Drinks": all_drinks,
        "Basic Drinks": basic_drinks,
        "Mixed Drinks": mixed_drinks,
        "Alcoholic": alcoholic,
        "Non-Alcoholic": [drink for drink in all_drinks if drink not in alcoholic],
    }


_SHELF = stocked_shelf("mixer", "All Ingredients", (
    ("Spirits", "Spirits"), ("Mixers", "Mixers"), ("Modifiers", "Modifiers"), ("Specials", "Special Ingredients")))


def _mix_feedback(ingredients):
    """Why a glass of ingredients matched no recipe."""
    spirits = [shelf_group(ingredient, "mixer") == "Spirits" for ingredient in ingredients]
    if len(ingredients) > 5:
        return "This has too many ingredients - most cocktails use only a few."
    if not any(spirits):
        return "Most mixed drinks need a spirit as the base (like Vodka, Rum, or Whiskey)."
    if all(spirits):
        return "This is just a mix of different spirits. Try adding some mixers or modifiers."
    return "This combination doesn't match any known recipe. Try a different mix."


BAR_COUNTER = register_service_menu(ServiceCounter(
    job="Bartender",
    room=BAR_KEY,
    place="bar",
    noun="drink",
    menu_panel="drink_menu",
    menu_title="Drink Menu",
    stock_key="bar_mixed_stock",
    basics=tuple(MENU_DRINKS),
    made=tuple(MIXED_DRINKS),
    categories=_drink_categories,
    make_verb="Mix",
    pour="pour",
    poured="Poured",
    order_label="Order Drinks",
    make_label="Mix Drinks",
    serve_label="Serve Regular Drinks",
    window_gives=sorted({*MENU_DRINKS, *_SHELF["All"][1]}),
    window_wants=("celery", "herbs"),
))

MIXER = register_mixing_station(MixingStation(
    panel="mixer",
    title="Bartender's Drink Mixer",
    name="Mixer",
    container="glass",
    container_label="Mixing Glass",
    mix_label="Mix Drink",
    idle_text="Mix ingredients to create a drink",
    capacity=MAX_GLASS_POURS,
    shelf=_SHELF,
    mix=make_for_stock(BAR_COUNTER, "mixed", "at the bar", "You've created an unknown concoction.", _mix_feedback),
    supplies=(window_supply(BAR_COUNTER.place),),
    book="recipes",
))

_BASIC = ("BASIC COCKTAILS", in_section(MIXED_DRINKS, "basic"))
_ADVANCED = ("ADVANCED COCKTAILS", in_section(MIXED_DRINKS, "advanced"))
_SPECIAL = ("STATION SPECIALTIES", in_section(MIXED_DRINKS, "special"))

register_recipe_book(RecipeBook(
    panel="recipes",
    title="Bartender's Recipe Book",
    recipes=tuple(MIXED_DRINKS),
    categories=(
        ("all", "All Recipes"),
        ("basic", "Basic Recipes"),
        ("advanced", "Advanced Recipes"),
        ("special", "Station Specials"),
    ),
    sections={"all": [_BASIC, _ADVANCED, _SPECIAL], "basic": [_BASIC], "advanced": [_ADVANCED], "special": [_SPECIAL]},
    ingredients_panel="ingredients",
))


@register_panel("ingredients", "Available Ingredients")
def ingredients_panel(game, state):
    return {"sections": [(heading.upper(), [row["name"] for row in named(stocked)])
                         for group, (heading, stocked) in _SHELF.items() if group != "All"]}


class Bar(ServiceRoom):
    ROOM_TITLE = "Bar"
    ROOM_HEADING = "Station Bar"
    ROOM_DESCRIPTION = (
        "The station's bar is lively and well-furnished. A long counter runs along one wall, "
        "with shelves of drinks behind it. Tables and chairs are scattered about, and soft music "
        "plays in the background. A service window opens onto the kitchen next door."
    )
    STATION_ENTRIES = ({"label": "Enter Bartender Station", "mode": ServiceRoom.STATION_MODE},)
    COUNTER = BAR_COUNTER
    STATION = MIXER

    def extra_options(self):
        return [button("Socialize", "room.socialize")]

    @room_action
    def socialize(self):
        self.game.alert("Socializing", random.choice(CONVERSATIONS))
