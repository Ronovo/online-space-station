"""Drinks: what the bar pours, what its mixer makes, the juices the Chemistry processor presses, and the coffee the
crew shuttle's machine brews."""

from space_online.game.helper_methods.needs import DEFAULT_QUENCHES
from space_online.game.objects.item_table import by_id, item

# Alcohol does less for a thirst than anything else on the menu.
ALCOHOL_QUENCHES = 25
MAX_GLASS_POURS = 10
COFFEE_MACHINE_CAPACITY = 2
COFFEE_ID = "drink_coffee"


def _drink(item_id, name, description, alcohol_content=0, **attributes):
    """A glass of something. One with alcohol in it goes into the Chemistry beaker as Ethanol."""
    if alcohol_content:
        attributes["reagent_type"] = "ethanol"
    return item(item_id, name, description, "Drink", ["drink", "drop"], alcohol_content=alcohol_content,
                quenches=ALCOHOL_QUENCHES if alcohol_content else DEFAULT_QUENCHES, **attributes)


def _mixed(item_id, name, description, ingredients, price, alcohol_content, section="advanced"):
    return _drink(item_id, name, description, alcohol_content, price=price, ingredients=ingredients, section=section)


# What the bar always pours.
MENU_DRINKS = by_id(
    _drink("drink_beer", "Beer", "A refreshing glass of regular beer.", price=10, alcohol_content=1),
    _drink("drink_whiskey", "Whiskey", "A shot of strong whiskey.", price=20, alcohol_content=2,
           shelves={"mixer": "Spirits"}),
    _drink("drink_wine", "Wine", "A fine glass of red wine.", price=15, alcohol_content=2),
    _drink("drink_vodka", "Vodka", "A shot of clear, strong vodka.", price=15, alcohol_content=2,
           shelves={"mixer": "Spirits"}),
    _drink("drink_gin", "Gin", "A botanical spirit with a distinctive flavor.", price=15, alcohol_content=2,
           shelves={"mixer": "Spirits"}),
    _drink("drink_rum", "Rum", "A sweet spirit distilled from sugarcane.", price=15, alcohol_content=2,
           shelves={"mixer": "Spirits"}),
    _drink("drink_tequila", "Tequila", "A spirit made from the blue agave plant.", price=18, alcohol_content=2,
           shelves={"mixer": "Spirits"}),
    _drink("drink_brandy", "Brandy", "A spirit distilled from wine or fermented fruit juice.", price=22,
           alcohol_content=2, shelves={"mixer": "Spirits"}),
    _drink("drink_scotch", "Scotch", "A smoky whisky from Scotland.", price=25, alcohol_content=2,
           shelves={"mixer": "Spirits"}),
    _drink("drink_orange_juice", "Orange Juice", "A glass of fresh orange juice.", price=5,
           shelves={"mixer": "Mixers"}, reagent_type="fruit_acid"),
    _drink("drink_cranberry_juice", "Cranberry Juice", "Tart and refreshing red juice.", price=5,
           shelves={"mixer": "Mixers"}, reagent_type="fruit_acid"),
    _drink("drink_pineapple_juice", "Pineapple Juice", "Sweet tropical juice.", price=6,
           shelves={"mixer": "Mixers"}, reagent_type="fruit_acid"),
    _drink("drink_tonic_water", "Tonic Water", "Carbonated water with quinine.", price=4,
           shelves={"mixer": "Mixers"}),
    _drink("drink_soda_water", "Soda Water", "Simple carbonated water.", price=3, shelves={"mixer": "Mixers"}),
    _drink("drink_cola", "Cola", "A sweet carbonated soft drink.", price=4, shelves={"mixer": "Mixers"}),
    _drink("drink_lemon_juice", "Lemon Juice", "Fresh, sour citrus juice.", price=4,
           shelves={"mixer": "Mixers"}, reagent_type="fruit_acid"),
    _drink("drink_lime_juice", "Lime Juice", "Zesty green citrus juice.", price=4,
           shelves={"mixer": "Mixers"}, reagent_type="fruit_acid"),
    _drink("drink_grenadine", "Grenadine", "Sweet red syrup made from pomegranate.", price=5,
           shelves={"mixer": "Modifiers"}),
    _drink("drink_water", "Water", "A glass of water. Refreshing and healthy.", price=1,
           shelves={"mixer": "Mixers", "dispenser": "Solvents", "coffee_machine": "Supplies"},
           reagent_type="drink_water"),
)

# What the Chemistry processor presses out of produce.
PRESSED_JUICES = by_id(
    _drink("drink_tomato_juice", "Tomato Juice", "Thick, savory red juice.", shelves={"mixer": "Mixers"},
           reagent_type="fruit_acid"),
    _drink("drink_carrot_juice", "Carrot Juice", "A glass of bright orange carrot juice.",
           reagent_type="fruit_acid"),
    _drink("drink_apple_juice", "Apple Juice", "A glass of crisp, sweet apple juice.", reagent_type="fruit_acid"),
)

# What the bar pours once its mixer has made some.
MIXED_DRINKS = by_id(
    _mixed("drink_screwdriver", "Screwdriver", "A classic mix of vodka and orange juice.",
           ["drink_vodka", "drink_orange_juice"], price=25, alcohol_content=2, section="basic"),
    _mixed("drink_gin_and_tonic", "Gin and Tonic", "A refreshing mix of gin and tonic water.",
           ["drink_gin", "drink_tonic_water"], price=20, alcohol_content=2, section="basic"),
    _mixed("drink_rum_and_cola", "Rum and Cola", "A sweet mix of rum and cola.",
           ["drink_rum", "drink_cola"], price=20, alcohol_content=2, section="basic"),
    _mixed("drink_whiskey_sour", "Whiskey Sour", "A perfect balance of sour and sweet with whiskey.",
           ["drink_whiskey", "drink_lemon_juice", "sugar"], price=28, alcohol_content=2, section="basic"),
    _mixed("drink_margarita", "Margarita", "A tangy, refreshing cocktail with a salt rim.",
           ["drink_tequila", "drink_lime_juice", "triple_sec"], price=30, alcohol_content=2),
    _mixed("drink_bloody_mary", "Bloody Mary", "A savory, spicy morning cocktail.",
           ["drink_vodka", "drink_tomato_juice", "hot_sauce", "worcestershire_sauce", "celery"], price=28,
           alcohol_content=2),
    _mixed("drink_mojito", "Mojito", "A refreshing minty cocktail from Cuba.",
           ["drink_rum", "drink_lime_juice", "mint", "sugar", "drink_soda_water"], price=32, alcohol_content=2),
    _mixed("drink_piña_colada", "Piña Colada", "A tropical blend that tastes like vacation.",
           ["drink_rum", "coconut_cream", "drink_pineapple_juice"], price=30, alcohol_content=2),
    _mixed("drink_cosmopolitan", "Cosmopolitan", "A sophisticated, slightly tart cocktail.",
           ["drink_vodka", "triple_sec", "drink_cranberry_juice", "drink_lime_juice"], price=30, alcohol_content=2),
    _mixed("drink_old_fashioned", "Old Fashioned", "A timeless cocktail that never goes out of style.",
           ["drink_whiskey", "bitters", "sugar", "drink_water"], price=32, alcohol_content=4),
    _mixed("drink_negroni", "Negroni", "A perfectly balanced bitter and sweet aperitif.",
           ["drink_gin", "vermouth", "campari"], price=30, alcohol_content=4),
    _mixed("drink_manhattan", "Manhattan", "A sophisticated whiskey cocktail.",
           ["drink_whiskey", "vermouth", "bitters"], price=32, alcohol_content=4),
    _mixed("drink_mai_tai", "Mai Tai", "A complex tropical rum cocktail.",
           ["drink_rum", "drink_lime_juice", "orange_curacao", "orgeat_syrup"], price=35, alcohol_content=4),
    _mixed("drink_daiquiri", "Daiquiri", "A simple, refreshing rum cocktail.",
           ["drink_rum", "drink_lime_juice", "sugar"], price=28, alcohol_content=2, section="basic"),
    _mixed("drink_tom_collins", "Tom Collins", "A refreshing gin cocktail served in a tall glass.",
           ["drink_gin", "drink_lemon_juice", "sugar", "drink_soda_water"], price=28, alcohol_content=2),
    _mixed("drink_singapore_sling", "Singapore Sling", "A complex, fruity gin cocktail.",
           ["drink_gin", "cherry_brandy", "drink_pineapple_juice", "drink_lime_juice", "drink_grenadine"], price=35,
           alcohol_content=4),
    _mixed("drink_between_the_sheets", "Between the Sheets",
           "A potent classic blending brandy, rum, orange, and lemon.",
           ["drink_brandy", "drink_rum", "triple_sec", "drink_lemon_juice"], price=35, alcohol_content=3),
    _mixed("drink_suffering_bastard", "Suffering Bastard",
           "A sharp brandy and gin cocktail softened with ginger ale.",
           ["drink_brandy", "drink_gin", "drink_lime_juice", "bitters", "ginger_ale"], price=34, alcohol_content=3),
    _mixed("drink_boston_sidecar", "Boston Sidecar", "A rum and brandy variation on the citrus-forward Sidecar.",
           ["drink_brandy", "drink_rum", "triple_sec", "drink_lime_juice"], price=34, alcohol_content=3),
    _mixed("drink_brass_monkey", "Brass Monkey", "A retro mix of vodka, rum, and orange juice.",
           ["drink_vodka", "drink_rum", "drink_orange_juice"], price=30, alcohol_content=3),
    _mixed("drink_long_island_iced_tea", "Long Island Iced Tea",
           "A potent mix of multiple spirits with a cola finish.",
           ["drink_vodka", "drink_gin", "drink_rum", "drink_tequila", "triple_sec", "drink_lemon_juice",
            "drink_cola"], price=40, alcohol_content=5),
    _mixed("drink_space_blaster", "Space Blaster", "A station specialty with an electric blue color.",
           ["drink_vodka", "blue_curacao", "sprite", "drink_lemon_juice"], price=35, alcohol_content=2,
           section="special"),
    _mixed("drink_quantum_fizz", "Quantum Fizz",
           "A fizzy gin cocktail with a hint of helium. It tastes like a party.",
           ["drink_gin", "drink_lime_juice", "sugar", "mint", "helium_gas"], price=38, alcohol_content=2,
           section="special"),
    _mixed("drink_nebula_cloud", "Nebula Cloud", "A smoky cocktail that mimics a space nebula.",
           ["drink_whiskey", "honey", "dry_ice", "cinnamon"], price=42, alcohol_content=2, section="special"),
    _mixed("drink_solar_flare", "Solar Flare", "A fiery tropical station special with a bright red glow.",
           ["drink_tequila", "drink_rum", "drink_pineapple_juice", "drink_lime_juice", "drink_grenadine"], price=36,
           alcohol_content=3, section="special"),
)

# What the crew shuttle's machine brews.
COFFEE_DRINKS = by_id(
    _drink(COFFEE_ID, "Coffee", "A cup of hot black coffee from the shuttle's machine.",
           ingredients=["coffee_grounds", "drink_water"]),
)

DRINK_ITEMS = {**MENU_DRINKS, **PRESSED_JUICES, **MIXED_DRINKS, **COFFEE_DRINKS}
