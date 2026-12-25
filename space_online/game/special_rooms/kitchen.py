from space_online.game.helper_methods.item_actions import item_scanner
from space_online.game.helper_methods.mixing import (
    MixingStation,
    RecipeBook,
    Supply,
    in_section,
    register_mixing_station,
    register_recipe_book,
    stocked_shelf,
)
from space_online.game.helper_methods.needs import DEFAULT_FEEDS
from space_online.game.helper_methods.window_stock import window_supply
from space_online.game.maps.donut import KITCHEN_KEY
from space_online.game.objects.dishes import DISHES, MAX_PAN_INGREDIENTS, MENU_FOOD, get_cook_feedback
from space_online.game.objects.items import heals_text
from space_online.game.special_rooms.service import ServiceCounter, ServiceRoom, make_for_stock, register_service_menu
from space_online.game.special_rooms.shared import button, room_action, send_produce_to_kitchen


@item_scanner("Chef")
def edible_reading(item):
    """Whether an item can be eaten, and what eating it does."""
    if "eat" not in item.get("actions", []):
        return "Not edible."
    reading = f"Edible. Feeds {item['attributes'].get('feeds', DEFAULT_FEEDS)}% of your hunger."
    mends = heals_text(item)
    return f"{reading} Mends: {mends}." if mends else reading


def _food_categories(basics, dishes):
    return {"All Food": basics + dishes, "Basics": basics, "Dishes": dishes}


_PANTRY = stocked_shelf("stove", "All Ingredients", (
    ("Produce", "Produce"), ("Staples", "Staples"), ("Proteins", "Proteins"), ("Seasonings", "Seasonings")))

KITCHEN_COUNTER = register_service_menu(ServiceCounter(
    job="Chef",
    room=KITCHEN_KEY,
    place="kitchen",
    noun="dish",
    menu_panel="food_menu",
    menu_title="Food Menu",
    stock_key="kitchen_stock",
    basics=tuple(MENU_FOOD),
    made=tuple(DISHES),
    categories=_food_categories,
    make_verb="Cook",
    pour="plate",
    poured="Plated",
    order_label="Order Food",
    make_label="Cook Dishes",
    serve_label="Serve Food",
    window_gives=_PANTRY["All"][1],
    window_wants=("drink_beer", "drink_wine", "drink_rum", "drink_brandy"),
))


def _use_produce(game, item_id):
    game.player_data["stores"]["produce"][item_id] -= 1


STOVE = register_mixing_station(MixingStation(
    panel="stove",
    title="Chef's Stove",
    name="Stove",
    container="pan",
    container_label="Pan",
    mix_label="Cook Dish",
    idle_text="Add ingredients to the pan and cook a dish",
    capacity=MAX_PAN_INGREDIENTS,
    shelf=_PANTRY,
    mix=make_for_stock(KITCHEN_COUNTER, "cooked", "in the kitchen", "You've cooked something nobody would order.",
                       get_cook_feedback),
    supplies=(
        window_supply(KITCHEN_COUNTER.place),
        Supply(key="Botany", heading="From the Botany Lab",
               counts=lambda game: game.player_data["stores"]["produce"], take=_use_produce),
    ),
    book="kitchen_recipes",
))

_SIMPLE = ("SIMPLE DISHES", in_section(DISHES, "simple"))
_MAINS = ("MAIN COURSES", in_section(DISHES, "mains"))

register_recipe_book(RecipeBook(
    panel="kitchen_recipes",
    title="Chef's Recipe Book",
    recipes=tuple(DISHES),
    categories=(("all", "All Recipes"), ("simple", "Simple Dishes"), ("mains", "Main Courses")),
    sections={"all": [_SIMPLE, _MAINS], "simple": [_SIMPLE], "mains": [_MAINS]},
))


class Kitchen(ServiceRoom):
    ROOM_TITLE = "Kitchen"
    ROOM_HEADING = "Station Kitchen"
    ROOM_DESCRIPTION = (
        "The station's kitchen is all steel counters and hanging pans. A stove hisses in the corner, "
        "the pantry shelves are stacked to the ceiling, and a service window opens onto the bar next door."
    )
    STATION_ENTRIES = ({"label": "Enter Chef Station", "mode": ServiceRoom.STATION_MODE},)
    COUNTER = KITCHEN_COUNTER
    STATION = STOVE

    def station_extras(self):
        return [button("Stock the Kitchen", "room.stock_kitchen")]

    @room_action(station=ServiceRoom.STATION_MODE)
    def stock_kitchen(self):
        send_produce_to_kitchen(self.game)
