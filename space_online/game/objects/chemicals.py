"""Chemistry: the dispenser's chemicals, the compounds mixed from them, and what the processor makes of items."""

from space_online.game.objects.botany_items import BOTANY_ITEMS, PLANTS
from space_online.game.objects.item_table import by_id, item, remedy

MAX_BEAKER_CHEMICALS = 6


def _reagent(item_id, name, description, **attributes):
    """A chemical, which goes into the beaker as itself."""
    return item(item_id, name, description, "Reagent", ["drop"], reagent_type=item_id, **attributes)


def _element(item_id, name, description):
    return _reagent(item_id, name, description, shelves={"dispenser": "Elements"})


# The chemicals that are never carried: the dispenser's elements, the Ethanol an alcoholic drink goes in as and the
# Fruit Acid a juice goes in as.
CHEMICALS = by_id(
    _element("carbon", "Carbon", "A fine black powder."),
    _element("chlorine", "Chlorine", "A pale green gas with a sharp smell."),
    _element("hydrogen", "Hydrogen", "The lightest gas there is."),
    _element("nitrogen", "Nitrogen", "A gas that reacts with very little."),
    _element("oxygen", "Oxygen", "A gas that feeds every fire."),
    _element("phosphorus", "Phosphorus", "A waxy solid kept well away from the air."),
    _element("potassium", "Potassium", "A soft, silvery metal."),
    _element("sodium", "Sodium", "A soft metal that reacts hard with water."),
    _element("sulfur", "Sulfur", "A yellow powder that smells of struck matches."),
    _reagent("ethanol", "Ethanol", "Pure alcohol, drawn off a drink."),
    _reagent("fruit_acid", "Fruit Acid", "The sharp acid in fruit and vegetable juice."),
)

CHEMISTRY_ITEMS = by_id(
    _reagent("aloe_extract", "Aloe Extract", "Clear gel pressed out of aloe leaves."),
    _reagent("starch", "Starch", "A fine white powder ground from potatoes or wheat."),
    _reagent("iron_powder", "Iron Powder", "Iron ore ground down to a dark powder."),
    remedy("burn_salve", "Burn Salve", "A cooling salve that takes the heat out of burns.", {"burn": 30},
           ingredients=["aloe_extract", "sodium", "drink_water"]),
    remedy("antitoxin", "Antitoxin", "Binds poison so the body can flush it out.", {"poison": 30},
           ingredients=["carbon", "fruit_acid", "drink_water"]),
    remedy("oxygen_tonic", "Oxygen Tonic", "Helps the blood carry oxygen again after life support trouble.",
           {"oxygen": 30}, ingredients=["oxygen", "iron_powder", "drink_water"]),
    remedy("healing_gel", "Healing Gel", "A thick gel that knits bruised and broken limbs.", {"limbs": 15},
           ingredients=["aloe_extract", "starch", "ethanol"]),
    remedy("sober_up", "Sober-Up", "Clears alcohol from the system in a hurry.", {"alcohol": 20},
           ingredients=["potassium", "fruit_acid", "drink_water"]),
    item("acid_flask", "Acid Flask", "A flask of strong acid. Thrown, it hits hard, once.", "Weapon",
         ["equip", "drop"], attack=30, single_use=True, ingredients=["sulfur", "oxygen", "hydrogen"]),
)

# What the dispenser mixes: the compounds above and Botany's Miracle Grow.
COMPOUND_IDS = tuple(item_id for item_id, compound in {**CHEMISTRY_ITEMS, **BOTANY_ITEMS}.items()
                     if "ingredients" in compound["attributes"])

# Solid items the processor turns into a juice or a reagent item the beaker can take.
PROCESSOR_RESULTS = {
    **{produce: plant["processes_into"] for produce, plant in PLANTS.items()},
    "iron_ore": "iron_powder",
}

# The compounds MedBay treats with, which Chemistry sends it through the station stores.
STORE_REMEDY_IDS = ("burn_salve", "antitoxin", "oxygen_tonic", "healing_gel")


def reagent_type_of(item):
    """The id of the chemical an inventory item goes into the beaker as, or None when it needs processing or is no
    use."""
    return item["attributes"].get("reagent_type")


def get_compound_feedback(ingredients):
    """Return failure feedback for chemicals that make no known compound."""
    if len(ingredients) < 2:
        return "A compound needs at least two chemicals."
    return "Check the formula book for what reacts."
