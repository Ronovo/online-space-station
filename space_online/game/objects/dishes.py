"""Food from the kitchen: the menu's ready-made basics and the dishes the stove cooks from its pantry and from the
produce Botany sends (see stores)."""

from space_online.game.objects.item_table import by_id, food

MAX_PAN_INGREDIENTS = 8
DISH_FEEDS = 70
BASIC_FEEDS = 35


def _basic(item_id, name, description, price):
    return food(item_id, name, description, feeds=BASIC_FEEDS, price=price)


def _dish(item_id, name, description, ingredients, price, section="mains"):
    return food(item_id, name, description, feeds=DISH_FEEDS, price=price, ingredients=ingredients, section=section)


# What the kitchen always plates.
MENU_FOOD = by_id(
    _basic("dish_bread_roll", "Bread Roll", "A warm roll, fresh from the oven.", price=3),
    _basic("dish_boiled_egg", "Boiled Egg", "A plain boiled egg. Dependable.", price=4),
    _basic("dish_fruit_cup", "Fruit Cup", "Diced fruit in a small cup.", price=5),
    _basic("dish_side_salad", "Side Salad", "A few leaves and a slice of tomato.", price=6),
    _basic("dish_rice_bowl", "Rice Bowl", "A bowl of plain steamed rice.", price=6),
)

# What the kitchen plates once its stove has cooked some.
DISHES = by_id(
    _dish("dish_tomato_soup", "Tomato Soup", "A smooth, warming soup.", ["tomato", "onion", "butter"], price=18,
          section="simple"),
    _dish("dish_mashed_potatoes", "Mashed Potatoes", "Creamy mashed potatoes.", ["potato", "butter", "milk"],
          price=16, section="simple"),
    _dish("dish_omelette", "Omelette", "A folded omelette with melted cheese.", ["egg", "cheese", "butter"],
          price=18, section="simple"),
    _dish("dish_garden_salad", "Garden Salad", "Crisp vegetables straight from the botany lab.",
          ["lettuce", "tomato", "carrot"], price=15, section="simple"),
    _dish("dish_apple_pie", "Apple Pie", "A golden pie with a sweet apple filling.",
          ["apple", "flour", "butter", "sugar"], price=26, section="simple"),
    _dish("dish_cheeseburger", "Cheeseburger", "A grilled beef patty with cheese in a bun.",
          ["beef", "bread", "cheese", "lettuce"], price=30),
    _dish("dish_spaghetti_bolognese", "Spaghetti Bolognese", "Pasta in a rich meat sauce.",
          ["pasta", "beef", "tomato", "onion"], price=32),
    _dish("dish_chicken_stir_fry", "Chicken Stir Fry", "Chicken and vegetables tossed over rice.",
          ["chicken", "rice", "carrot", "soy_sauce"], price=30),
    _dish("dish_station_stew", "Station Stew", "The crew's favourite: a thick stew that sticks to your ribs.",
          ["beef", "potato", "carrot", "onion"], price=30),
    _dish("dish_beer-battered_fish", "Beer-Battered Fish",
          "Crisp battered fish with chips. The batter needs beer from the bar.",
          ["fish", "flour", "potato", "drink_beer"], price=34),
    _dish("dish_coq_au_vin", "Coq au Vin", "Chicken braised in wine from the bar.",
          ["chicken", "mushroom", "onion", "drink_wine"], price=38),
    _dish("dish_rum_cake", "Rum Cake", "A dense cake soaked in rum from the bar.",
          ["flour", "egg", "sugar", "butter", "drink_rum"], price=36),
)

DISH_ITEMS = {**MENU_FOOD, **DISHES}


def get_cook_feedback(ingredients):
    """Return failure feedback for ingredients that make no known dish."""
    if len(ingredients) < 2:
        return "One ingredient on its own isn't a dish."
    if len(ingredients) > 5:
        return "That's too much in one pan - dishes use fewer ingredients."
    return "Check the recipe book for what goes together."
