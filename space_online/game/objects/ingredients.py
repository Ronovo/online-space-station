"""What the stations keep on their shelves to make things with and nobody carries: the bar mixer's bottles and
garnishes, the kitchen's pantry and the coffee machine's grounds. Drinks are in drinks.py, and the dispenser's
chemicals are in chemicals.py."""

from space_online.game.objects.item_table import by_id, ingredient

COFFEE_GROUNDS_ID = "coffee_grounds"

INGREDIENT_ITEMS = by_id(
    ingredient("ginger_ale", "Ginger Ale", "A fizzy soft drink with a ginger bite.", {"mixer": "Mixers"}),
    ingredient("sprite", "Sprite", "A clear lemon-lime soda.", {"mixer": "Mixers"}),
    ingredient("honey", "Honey", "Thick golden honey.", {"mixer": "Modifiers"}),
    ingredient("triple_sec", "Triple Sec", "A clear orange liqueur.", {"mixer": "Modifiers"}),
    ingredient("blue_curacao", "Blue Curacao", "A bright blue orange liqueur.", {"mixer": "Modifiers"}),
    ingredient("orange_curacao", "Orange Curacao", "An orange liqueur made from bitter orange peel.",
               {"mixer": "Modifiers"}),
    ingredient("bitters", "Bitters", "A few dashes of sharp, aromatic bitters.", {"mixer": "Modifiers"}),
    ingredient("vermouth", "Vermouth", "A fortified wine flavored with herbs.", {"mixer": "Modifiers"}),
    ingredient("campari", "Campari", "A bitter red aperitif.", {"mixer": "Modifiers"}),
    ingredient("cherry_brandy", "Cherry Brandy", "A sweet cherry liqueur.", {"mixer": "Modifiers"}),
    ingredient("mint", "Mint", "Fresh mint leaves.", {"mixer": "Specials"}),
    ingredient("coconut_cream", "Coconut Cream", "Thick, sweet cream of coconut.", {"mixer": "Specials"}),
    ingredient("hot_sauce", "Hot Sauce", "A fiery pepper sauce.", {"mixer": "Specials"}),
    ingredient("worcestershire_sauce", "Worcestershire Sauce", "A dark, tangy sauce.", {"mixer": "Specials"}),
    ingredient("cinnamon", "Cinnamon", "A stick of warm, sweet spice.", {"mixer": "Specials"}),
    ingredient("orgeat_syrup", "Orgeat Syrup", "A sweet almond syrup.", {"mixer": "Specials"}),
    ingredient("dry_ice", "Dry Ice", "Frozen carbon dioxide that smokes as it melts.", {"mixer": "Specials"}),
    ingredient("helium_gas", "Helium Gas", "A puff of helium from a small canister.", {"mixer": "Specials"}),

    ingredient("onion", "Onion", "A brown onion.", {"stove": "Produce"}),
    ingredient("celery", "Celery", "A crisp stalk of celery.", {"stove": "Produce"}),
    ingredient("lettuce", "Lettuce", "A head of leafy lettuce.", {"stove": "Produce"}),
    ingredient("mushroom", "Mushroom", "A handful of button mushrooms.", {"stove": "Produce"}),
    ingredient("flour", "Flour", "A bag of plain flour.", {"stove": "Staples"}),
    ingredient("rice", "Rice", "A bag of white rice.", {"stove": "Staples"}),
    ingredient("pasta", "Pasta", "A packet of dried pasta.", {"stove": "Staples"}),
    ingredient("bread", "Bread", "A loaf of bread.", {"stove": "Staples"}),
    ingredient("egg", "Egg", "A fresh egg.", {"stove": "Staples"}),
    ingredient("butter", "Butter", "A block of butter.", {"stove": "Staples"}),
    ingredient("cheese", "Cheese", "A wedge of cheese.", {"stove": "Staples"}),
    ingredient("milk", "Milk", "A carton of milk.", {"stove": "Staples"}),
    ingredient("sugar", "Sugar", "Plain white sugar.", {"stove": "Staples", "mixer": "Modifiers"}),
    ingredient("salt", "Salt", "Plain table salt.", {"stove": "Staples", "mixer": "Modifiers"}),
    ingredient("beef", "Beef", "A cut of beef.", {"stove": "Proteins"}),
    ingredient("chicken", "Chicken", "A chicken breast.", {"stove": "Proteins"}),
    ingredient("fish", "Fish", "A fillet of white fish.", {"stove": "Proteins"}),
    ingredient("herbs", "Herbs", "A bunch of mixed herbs.", {"stove": "Seasonings"}),
    ingredient("pepper", "Pepper", "Ground black pepper.", {"stove": "Seasonings"}),
    ingredient("soy_sauce", "Soy Sauce", "A bottle of dark, salty soy sauce.", {"stove": "Seasonings"}),

    ingredient(COFFEE_GROUNDS_ID, "Coffee Grounds", "Ground coffee for the shuttle's machine.",
               {"coffee_machine": "Supplies"}),
)
