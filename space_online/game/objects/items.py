import copy

from space_online.game.helper_methods import gas_mix
from space_online.game.helper_methods.wording import with_article
from space_online.game.maps.donut import render_map_text
from space_online.game.objects.botany_items import BOTANY_ITEMS
from space_online.game.objects.chemicals import CHEMICALS, CHEMISTRY_ITEMS
from space_online.game.objects.dishes import DISH_ITEMS
from space_online.game.objects.drinks import DRINK_ITEMS
from space_online.game.objects.food import FOOD_ITEMS
from space_online.game.objects.gases import GAS_TANK
from space_online.game.objects.ingredients import INGREDIENT_ITEMS
from space_online.game.objects.item_table import by_id, item, remedy
from space_online.game.objects.mining_items import MINING_ITEMS
from space_online.game.objects.smoking_items import CARTON_ID, SMOKING_ITEMS
from space_online.game.objects.weapons import WEAPON_ITEMS

BASIC_TOOLKIT_TOOL_IDS = ("wrench", "screwdriver", "wirecutters")
PDA_ID = "pda"
GAS_TANK_ID = "gas_tank"
GAS_ANALYZER_ID = "gas_analyzer"
TRANSFER_VALVE_ID = "transfer_valve"
BOMB_ID = "transfer_valve_bomb"
ARTIFACT_ID = "alien_artifact"
NON_STACKABLE_ITEM_IDS = frozenset({ARTIFACT_ID, CARTON_ID})

WELCOME_GUIDE_CONTENT = """WELCOME TO SPACE STATION EXPLORER

Welcome to your new home among the stars! This guide will help you get acquainted with life aboard our station.

IMPORTANT TIPS:
- Always follow safety protocols
- Report any unusual activity to Security
- Keep your personal quarters clean and organized
- Get to know your fellow crew members
- Visit the Bar for social interactions
- Check the computer terminal for stock market opportunities

We hope you enjoy your stay and contribute to our thriving community!
"""

STATION_MAP_CONTENT = render_map_text()

ALL_ITEMS = by_id(
    item("wrench", "Wrench",
         "Standard tool for fastening and unfastening bolts and nuts. Useful for basic engineering tasks.",
         "Tool", ["drop"]),
    item("screwdriver", "Screwdriver",
         "A multi-head screwdriver for various screw types. Essential for accessing panels and device internals.",
         "Tool", ["drop"]),
    item("wirecutters", "Wirecutters", "Tool for cutting and stripping wires safely. Necessary for electrical work.",
         "Tool", ["drop"], plural=True),
    item("repair_tool", "Repair Tool", "A generic multi-tool for basic repairs.", "Tool", ["drop"]),
    item("fire_extinguisher", "Fire Extinguisher",
         "A red extinguisher. Puts out a fire in the room you are standing in.", "Tool", ["equip", "drop"], attack=8),
    item(GAS_ANALYZER_ID, "Gas Analyzer",
         "A hand-held gas analyzer. Use it to read the air where you stand and every Gas Tank you carry.",
         "Tool", ["use", "drop"]),
    item(GAS_TANK_ID, "Gas Tank",
         f"A portable {GAS_TANK['volume']} L gas tank, rated to {GAS_TANK['rated']} kPa. Hold it in "
         "a hand with its valve open to breathe from it through the mask.",
         "Tool", ["equip", "open_valve", "close_valve", "drop"], contents=gas_mix.empty_mix(), valve_open=False),
    item(TRANSFER_VALVE_ID, "Tank Transfer Valve",
         "A valve that joins two Gas Tanks. Use it to fit two tanks you carry to it, which makes a "
         "Transfer Valve Bomb.",
         "Tool", ["use", "drop"]),
    item(BOMB_ID, "Transfer Valve Bomb",
         "Two Gas Tanks joined by a transfer valve. Opening the valve pours one tank's gas into the other's.",
         "Device", ["use", "open_transfer_valve", "set_timer", "disarm", "drop"],
         contents=[], goes_off_at=None, armed_by=None),
    item("basic_tools", "Basic Tools", "A set containing a small wrench, screwdriver, and wirecutters.",
         "Tool", ["use", "drop"], plural=True),
    item(PDA_ID, "PDA",
         "Your personal data assistant. Hold it in a hand to open it, or use it on an object to scan something "
         "related to your job.",
         "Device", ["equip", "drop"]),

    item("welcome_guide", "Welcome Guide", "A standard issue guide for new arrivals to the station.",
         "Book", ["read", "drop"], content=WELCOME_GUIDE_CONTENT),
    item("station_map", "Station Map", "A basic layout map of the Space Station Explorer.",
         "Book", ["read", "drop"], content=STATION_MAP_CONTENT),

    remedy("medkit", "Medkit", "A standard first aid kit.", {"limbs": 10, "burn": 10, "poison": 10, "oxygen": 10}),
)

ALL_ITEMS.update(FOOD_ITEMS)
ALL_ITEMS.update(BOTANY_ITEMS)
ALL_ITEMS.update(CHEMISTRY_ITEMS)
ALL_ITEMS.update(MINING_ITEMS)
ALL_ITEMS.update(WEAPON_ITEMS)
ALL_ITEMS.update(SMOKING_ITEMS)

# What a random event can turn up. A Transfer Valve Bomb is only whole once bombs.py has built it, the Energy Sword
# is kept to the armory and nobody carries a second PDA.
FINDABLE_ITEM_IDS = tuple(item_id for item_id in ALL_ITEMS if item_id not in (BOMB_ID, "energy_sword", PDA_ID))

# What a station pours, plates or keeps on its shelf is never found lying about.
ALL_ITEMS.update(DRINK_ITEMS)
ALL_ITEMS.update(DISH_ITEMS)
ALL_ITEMS.update(INGREDIENT_ITEMS)
ALL_ITEMS.update(CHEMICALS)

DEFAULT_LOCKER_ITEM_IDS = [
    "welcome_guide",
    "station_map",
    "emergency_rations",
    "basic_tools",
    "medkit",
]


def get_item_definition(item_id):
    """Returns a deep copy of the item definition from the master dictionary."""
    item = copy.deepcopy(ALL_ITEMS[item_id])
    if item_id == "basic_tools":
        item["attributes"]["contents"] = [copy.deepcopy(ALL_ITEMS[tool_id]) for tool_id in BASIC_TOOLKIT_TOOL_IDS]
    return item


def item_name(item_id):
    return ALL_ITEMS[item_id]["name"]


def named(item_ids):
    """[{"id", "name"}] for item_ids, in name order: the rows a panel lists them as."""
    return sorted(({"id": item_id, "name": item_name(item_id)} for item_id in item_ids), key=lambda row: row["name"])


def shelf_group(item_id, station):
    """The group item_id sits in on the shelf of the mixing station whose panel is station, or None when that
    station doesn't keep it."""
    return ALL_ITEMS[item_id]["attributes"].get("shelves", {}).get(station)


def item_quantity(item):
    """Return quantity for an inventory entry. A held item, or one fresh from its definition, has none: it is 1."""
    return item.get("quantity", 1)


def inventory_item_count(player_data):
    return sum(item_quantity(item) for item in player_data["inventory"])


def format_inventory_label(item):
    """Display name with optional ' x N' when stacked."""
    qty = item_quantity(item)
    return f"{item['name']} x {qty}" if qty > 1 else item["name"]


def _is_non_stackable(item):
    """An item with contents of its own, or one listed as keeping its own state, must not stack."""
    return "contents" in item["attributes"] or item["id"] in NON_STACKABLE_ITEM_IDS


def stack_into(items, item):
    """Add an item to a list of items, stacking by id when possible.

    Returns the entry that was updated or appended.
    """
    item_copy = dict(item)
    item_copy["attributes"] = copy.deepcopy(item["attributes"])
    add_qty = item_quantity(item_copy)
    item_copy["quantity"] = add_qty
    item_id = item_copy["id"]

    if not _is_non_stackable(item_copy):
        for existing in items:
            if existing["id"] == item_id and not _is_non_stackable(existing):
                existing["quantity"] = item_quantity(existing) + add_qty
                return existing

    items.append(item_copy)
    return item_copy


def add_to_inventory(player_data, item):
    """Add an item to the inventory. Returns the inventory entry that was updated or appended."""
    return stack_into(player_data["inventory"], item)


def inventory_index(player_data, item_id):
    """The index of the first inventory entry with item_id, or None."""
    return next((index for index, item in enumerate(player_data["inventory"]) if item["id"] == item_id), None)


def remove_one_from_inventory(player_data, index):
    """Remove one unit from inventory at index. Returns the removed unit dict or None."""
    inventory = player_data["inventory"]
    if not (0 <= index < len(inventory)):
        return None

    entry = inventory[index]
    qty = item_quantity(entry)
    if qty > 1:
        entry["quantity"] = qty - 1
        return {**entry, "attributes": copy.deepcopy(entry["attributes"]), "quantity": 1}

    return inventory.pop(index)


def build_default_locker_inventory():
    return [get_item_definition(item_id) for item_id in DEFAULT_LOCKER_ITEM_IDS]


HAND_SIDES = (("left", "Left Hand"), ("right", "Right Hand"))


def item_with_article(item):
    """'a medkit', 'some emergency rations': an item's name in lower case after its article."""
    name = item["name"].lower()
    return f"some {name}" if item.get("plural") else with_article(name)


def held_items(player_data):
    return [player_data["hands"][side] for side, _ in HAND_SIDES if player_data["hands"][side]]


def holding(player_data, item_id):
    return any(item["id"] == item_id for item in held_items(player_data))


def carried_or_held(player_data, item_ids):
    """The first item in the inventory or a hand whose id is one of item_ids, or None."""
    to_hand = player_data["inventory"] + held_items(player_data)
    return next((item for item in to_hand if item["id"] in item_ids), None)


def has_tool(player_data, tool_id):
    """Whether the player has a tool to hand: carried, held, or still inside a Basic Tools set they carry or hold."""
    to_hand = player_data["inventory"] + held_items(player_data)
    in_sets = [tool for item in to_hand if item["id"] == "basic_tools" for tool in item["attributes"]["contents"]]
    return any(item["id"] == tool_id for item in to_hand + in_sets)


def item_rows(game, keep=lambda item: True, label=format_inventory_label):
    """The inventory rows a panel lists: index and label of each item keep() allows."""
    return [{"index": index, "label": label(item)}
            for index, item in enumerate(game.player_data["inventory"]) if keep(item)]


def item_in(items, index, item_id=None):
    """Entry of items at index, or None if missing or no longer the expected item."""
    if index is None or not (0 <= index < len(items)):
        return None
    item = items[index]
    if item_id is not None and item["id"] != item_id:
        return None
    return item


def item_at(game, index, item_id=None):
    """Inventory entry at index, or None if missing or no longer the expected item."""
    return item_in(game.player_data["inventory"], index, item_id)


def select_row(items, state, args):
    """Pick the row of items a panel's click names by its index. A click that also names the item its row showed
    picks nothing once another item lies there."""
    index = int(args["index"])
    if item_in(items, index, args.get("item_id")) is not None:
        state["selected"] = index


def item_by_uid(game, uid):
    """The inventory item that was given this uid, or None."""
    return next((item for item in game.player_data["inventory"] if item.get("uid") == uid), None)


def tank_readout(item):
    """The gauge line of a Gas Tank: pressure, temperature and each gas."""
    return gas_mix.readout(item["attributes"]["contents"], GAS_TANK["volume"])


def tank_pressure(mix):
    """The pressure in kPa of a gas mix held in a Gas Tank."""
    return gas_mix.pressure(mix, GAS_TANK["volume"])


def tank_gauge(mix):
    return f"{tank_pressure(mix):.1f} kPa"


def heals_of(item):
    """What a remedy treats: {"limbs" | a damage type | "alcohol": amount}, or None for any other item."""
    return item["attributes"].get("heals")


def heals_text(item):
    """'Burn 30, Limbs 15' for what an item heals, or '' when it heals nothing."""
    return ", ".join(f"{target.title()} {amount}" for target, amount in (heals_of(item) or {}).items())


def is_lit(item):
    """Whether an item that can burn, a lighter or a cigarette, is burning."""
    return bool(item["attributes"].get("lit"))
