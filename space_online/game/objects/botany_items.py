from space_online.game.objects.item_table import by_id, item

# One row per plant, keyed by the id of what it grows. The tables here, in food.py and in chemicals.py are built from
# it. A plant with "heals" is harvested as a remedy, the rest as food.
PLANTS = {
    "tomato": {
        "name": "Tomato", "description": "A juicy red tomato fresh from the hydroponics bay.",
        "growth_class": "fruiting", "seed_description": "Grows into juicy red tomatoes.",
        "seed_price": 15, "seed_stock": 10, "stand_price": 20,
        "mutant": "blood_tomato", "processes_into": "drink_tomato_juice", "kitchen": True,
    },
    "potato": {
        "name": "Potato", "description": "A starchy potato grown on the station.",
        "growth_class": "crop", "seed_description": "Produces starchy potatoes.",
        "seed_price": 10, "seed_stock": 10, "stand_price": 15,
        "mutant": "glow_potato", "processes_into": "starch", "kitchen": True,
    },
    "wheat": {
        "name": "Wheat", "description": "A bundle of tall wheat stalks.",
        "growth_class": "crop", "seed_description": "Grows into tall wheat stalks.",
        "seed_price": 10, "seed_stock": 10, "stand_price": 15,
        "mutant": "steelwheat", "processes_into": "starch", "kitchen": False,
    },
    "carrot": {
        "name": "Carrot", "description": "An orange root vegetable from the botany lab.",
        "growth_class": "crop", "seed_description": "Produces orange root vegetables.",
        "seed_price": 10, "seed_stock": 10, "stand_price": 15,
        "mutant": "night_carrot", "processes_into": "drink_carrot_juice", "kitchen": True,
    },
    "apple": {
        "name": "Apple", "description": "A crisp apple from a small hydroponic tree.",
        "growth_class": "tree", "seed_description": "Grows into small apple trees.",
        "seed_price": 25, "seed_stock": 5, "stand_price": 30,
        "mutant": "golden_apple", "processes_into": "drink_apple_juice", "kitchen": True,
    },
    "aloe": {
        "name": "Aloe", "description": "A fleshy aloe leaf from the botany lab. Its gel soothes burns.",
        "growth_class": "crop", "seed_description": "Grows into aloe plants whose gel soothes burns.",
        "seed_price": 20, "seed_stock": 5, "stand_price": 40,
        "mutant": "royal_aloe", "processes_into": "aloe_extract", "kitchen": False, "heals": {"burn": 10},
    },
}


def seed_id(produce):
    return f"{produce}_seeds"


BOTANY_SEED_IDS = tuple(seed_id(produce) for produce in PLANTS)

# item_id -> (price in credits, most the vending machine holds)
BOTANY_VEND_CATALOG = {
    **{seed_id(produce): (plant["seed_price"], plant["seed_stock"]) for produce, plant in PLANTS.items()},
    "watering_can": (40, 3),
    "miracle_grow": (50, 5),
    "plentiful_harvest": (75, 5),
    "the_ooze_mutagen": (100, 3),
    "trowel": (30, 3),
    "chainsaw": (150, 2),
}

# The vending machine gets back one of each item this often, up to its maximum.
VEND_RESTOCK_SECONDS = 5 * 60

BOTANIST_STAND_PRICES = {produce: PLANTS[produce]["stand_price"]
                         for produce in sorted(PLANTS, key=lambda produce: PLANTS[produce]["stand_price"])}

GROWTH_STAGES = 5  # 1..5, mature at 5

GROWTH_CLASS_SECONDS = {
    "crop": 3 * 60,
    "fruiting": 5 * 60,
    "tree": 5 * 60,
}

GROWTH_STAGE_LABELS = {
    1: "Seedling",
    2: "Sprouting",
    3: "Growing",
    4: "Ripening",
    5: "Mature",
}

# Miracle Grow shortens each stage's duration by this fraction. Non-stacking:
# applying it again just keeps the bonus at this value.
MIRACLE_GROW_SPEED_BONUS = 0.1

# A plant given "The Ooze" Mutagen has this chance of a mutant harvest (see food.MUTANT_OF).
MUTATION_CHANCE = 0.35

PLENTIFUL_HARVEST_YIELD_MULTIPLIER = 3


def _botany(item_id, name, description, **attributes):
    return item(item_id, name, description, "Botany", ["equip", "drop"], **attributes)


def _seed(produce, plant):
    return _botany(seed_id(produce), f"{plant['name']} Seeds", plant["seed_description"], plural=True,
                   produces=produce, vend_kinds=["seed"])


BOTANY_ITEMS = by_id(
    *(_seed(produce, plant) for produce, plant in PLANTS.items()),
    _botany("watering_can", "Watering Can", "A sturdy can for watering hydroponic planters.",
            vend_kinds=["liquid", "tool"]),
    _botany("miracle_grow", "Miracle Grow", "A potent liquid fertilizer for healthier plants.", vend_kinds=["liquid"],
            ingredients=["nitrogen", "phosphorus", "potassium"]),
    _botany("plentiful_harvest", "Plentiful Harvest", "A growth serum that promises larger yields.",
            vend_kinds=["liquid"]),
    _botany("the_ooze_mutagen", '"The Ooze" Mutagen', "An unstable green mutagen. Handle with care.",
            vend_kinds=["liquid"]),
    _botany("trowel", "Trowel", "A small hand tool for digging and transplanting.", vend_kinds=["tool"], attack=6),
    _botany("chainsaw", "Chainsaw", "A powered saw for clearing stubborn plant growth.", vend_kinds=["tool"],
            attack=25),
)


PLANTERS_PER_ROW = 4
PLANTER_ROWS = 4


def empty_planter():
    return {
        "occupied": False,
        "plant": None,
        "seed_id": None,
        "produces": None,
        "growth_class": None,
        "planted_at_seconds": None,
        "growth_stage": 0,
        "dead": False,
        "watered": False,
        "miracle_grow": 0.0,
        "yield_multiplier": 1,
        "ooze_applied": False,
        "announced": None,
        "tended_by": None,
        "asked_at_stage": None,
    }


def planted_from_seed(seed_item, elapsed_seconds):
    """A planter record with seed_item growing in it, planted at elapsed_seconds."""
    produce = seed_item["attributes"]["produces"]
    return {
        **empty_planter(),
        "occupied": True,
        "plant": PLANTS[produce]["name"],
        "seed_id": seed_item["id"],
        "produces": produce,
        "growth_class": PLANTS[produce]["growth_class"],
        "planted_at_seconds": elapsed_seconds,
        "growth_stage": 1,
    }


def new_botany():
    return {
        "planters": [empty_planter() for _ in range(PLANTERS_PER_ROW * PLANTER_ROWS)],
        "vending_stock": {item_id: most for item_id, (_, most) in BOTANY_VEND_CATALOG.items()},
        "vending_restocked_at_seconds": 0.0,
    }


def restock_vending(botany, elapsed_seconds):
    """Add the restocks due since the last one to the vending stock. Returns the stock."""
    stock = botany["vending_stock"]
    due = int((elapsed_seconds - botany["vending_restocked_at_seconds"]) // VEND_RESTOCK_SECONDS)
    if due > 0:
        for item_id, (_, most) in BOTANY_VEND_CATALOG.items():
            stock[item_id] = min(most, stock[item_id] + due)
        botany["vending_restocked_at_seconds"] += due * VEND_RESTOCK_SECONDS
    return stock


def growth_duration_seconds(growth_class):
    """Return seconds per stage advance for a growth class."""
    return GROWTH_CLASS_SECONDS[growth_class]


def effective_stage_seconds(growth_class, miracle_grow=0.0):
    """Seconds per stage advance after Miracle Grow's speed bonus."""
    return growth_duration_seconds(growth_class) * (1 - miracle_grow)


def apply_miracle_grow(planter, elapsed_seconds):
    """Give a planter Miracle Grow from now on.

    Stages are timed from planted_at_seconds, so it moves to where the faster
    stages would have put the plant's current progress.
    """
    growth_class = planter["growth_class"]
    old_stage_seconds = effective_stage_seconds(growth_class, planter["miracle_grow"])
    new_stage_seconds = effective_stage_seconds(growth_class, MIRACLE_GROW_SPEED_BONUS)
    grown = max(0.0, elapsed_seconds - planter["planted_at_seconds"])
    planter["planted_at_seconds"] = elapsed_seconds - grown * new_stage_seconds / old_stage_seconds
    planter["miracle_grow"] = MIRACLE_GROW_SPEED_BONUS


def _stage_timing(planted_at_seconds, growth_class, elapsed_seconds, miracle_grow):
    """(seconds since planting, seconds per stage)."""
    return max(0.0, elapsed_seconds - planted_at_seconds), effective_stage_seconds(growth_class, miracle_grow)


def compute_growth_stage(planted_at_seconds, growth_class, elapsed_seconds, miracle_grow=0.0):
    """Return growth stage 1..GROWTH_STAGES from planted time vs master clock.

    GROWTH_CLASS_SECONDS is time spent on each stage before advancing; miracle_grow shortens each stage.
    """
    elapsed, stage_len = _stage_timing(planted_at_seconds, growth_class, elapsed_seconds, miracle_grow)
    return min(GROWTH_STAGES, 1 + int(elapsed / stage_len))


def growth_stage_label(stage):
    return GROWTH_STAGE_LABELS[stage]


def growth_seconds_to_next_stage(planted_at_seconds, growth_class, elapsed_seconds, miracle_grow=0.0):
    """Seconds until the next stage advance, or 0 if mature."""
    stage = compute_growth_stage(planted_at_seconds, growth_class, elapsed_seconds, miracle_grow)
    if stage >= GROWTH_STAGES:
        return 0
    elapsed, stage_len = _stage_timing(planted_at_seconds, growth_class, elapsed_seconds, miracle_grow)
    next_at = stage * stage_len
    return max(0, int(next_at - elapsed))


def refresh_planter_growth(planter, elapsed_seconds):
    """Update an occupied planter's cached growth_stage from the game clock.

    Applies Miracle Grow's speed bonus and the watering-can survival rule: each
    watering carries the plant through one stage. If a stage is due while the
    planter hasn't been watered since its last advance, the plant dies and
    growth freezes there. The result is the same however long ago the planter
    was last looked at.

    Returns the current stage (0 if empty).
    """
    if not planter["occupied"]:
        return 0
    if planter["dead"]:
        return planter["growth_stage"]

    raw_stage = compute_growth_stage(
        planter["planted_at_seconds"], planter["growth_class"], elapsed_seconds, planter["miracle_grow"]
    )
    previous_stage = planter["growth_stage"]

    if raw_stage > previous_stage:
        if not planter["watered"]:
            planter["dead"] = True
            planter["growth_stage"] = previous_stage
            return previous_stage
        reached = previous_stage + 1
        planter["growth_stage"] = reached
        if reached < GROWTH_STAGES:
            planter["watered"] = False
            if raw_stage > reached:
                planter["dead"] = True
        return reached

    planter["growth_stage"] = raw_stage
    return raw_stage


def refresh_all_planters_growth(player_data, elapsed_seconds):
    """Refresh growth_stage on all botany planters. Returns the planters list."""
    planters = player_data["botany"]["planters"]
    for planter in planters:
        refresh_planter_growth(planter, elapsed_seconds)
    return planters


def needs_water(planter):
    """Whether the plant, at the growth stage last refreshed, still waits on water to reach the next one."""
    return (planter["occupied"] and not planter["dead"] and planter["growth_stage"] < GROWTH_STAGES
            and not planter["watered"])


def water_npc_planters(player_data, elapsed_seconds):
    """Water every living plant the Botanist NPC tends."""
    for planter in refresh_all_planters_growth(player_data, elapsed_seconds):
        if planter["tended_by"] == "npc" and not planter["dead"]:
            planter["watered"] = True


def seconds_to_mature(planter, elapsed_seconds):
    """Seconds until a growing plant is mature, or 0 once it is."""
    stage_seconds = effective_stage_seconds(planter["growth_class"], planter["miracle_grow"])
    mature_at = planter["planted_at_seconds"] + (GROWTH_STAGES - 1) * stage_seconds
    return max(0, int(mature_at - elapsed_seconds))
