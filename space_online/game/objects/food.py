from space_online.game.objects.botany_items import PLANTS
from space_online.game.objects.item_table import by_id, food, remedy

FOOD_ITEMS = by_id(
    food("snack", "Snack", "A packaged station snack from a vending machine.", feeds=25),
    food("energy_bar", "Energy Bar", "A dense, nutrient-rich bar. Tastes like cardboard.", feeds=35),
    food("emergency_rations", "Emergency Rations", "Standard emergency food supply. Use only when necessary.",
          plural=True, feeds=50),
)

PRODUCE = by_id(*(food(produce, plant["name"], plant["description"])
                  for produce, plant in PLANTS.items() if "heals" not in plant))
MEDICINAL_PRODUCE = by_id(*(remedy(produce, plant["name"], plant["description"], plant["heals"])
                            for produce, plant in PLANTS.items() if "heals" in plant))

# What "The Ooze" Mutagen can turn each plant's harvest into. Each feeds more than the plain kind or mends
# something as it is eaten ("heals", as a remedy has it).
MUTANT_PRODUCE = by_id(
    food("blood_tomato", "Blood Tomato", "A dark, heavy tomato that pulses faintly. It draws poison out of whoever "
          "eats it.", feeds=40, heals={"poison": 15}),
    food("glow_potato", "Glow Potato", "A potato that gives off a soft green light. One is a meal.", feeds=60),
    food("steelwheat", "Steelwheat", "Wheat with a grey, metallic sheen. It knits bruises as it goes down.",
          feeds=30, heals={"limbs": 5}),
    food("night_carrot", "Night Carrot", "A carrot as black as the space outside. It clears the lungs.", feeds=30,
          heals={"oxygen": 15}),
    food("golden_apple", "Golden Apple", "An apple with a skin like polished brass. It mends limbs.", feeds=40,
          heals={"limbs": 10}),
    remedy("royal_aloe", "Royal Aloe", "A thick purple aloe leaf, far stronger on burns than the plain kind.",
           {"burn": 25}),
)
MUTANT_OF = {produce: plant["mutant"] for produce, plant in PLANTS.items()}

# The produce the kitchen cooks with, which Botany sends it through the station stores.
KITCHEN_PRODUCE_IDS = tuple(produce for produce, plant in PLANTS.items() if plant["kitchen"])

FOOD_ITEMS.update(PRODUCE)
FOOD_ITEMS.update(MEDICINAL_PRODUCE)
FOOD_ITEMS.update(MUTANT_PRODUCE)
