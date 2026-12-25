import random

from space_online.game.helper_methods.game_clock import format_elapsed, get_elapsed_seconds
from space_online.game.helper_methods.item_actions import NO_SCANNER
from space_online.game.helper_methods.ui_panels import choice_handler, panel_action, register_panel
from space_online.game.maps.donut import BOTANY_KEY
from space_online.game.objects.botany_items import (
    BOTANIST_STAND_PRICES,
    BOTANY_SEED_IDS,
    BOTANY_VEND_CATALOG,
    GROWTH_STAGES,
    MUTATION_CHANCE,
    PLANTERS_PER_ROW,
    PLANTER_ROWS,
    PLENTIFUL_HARVEST_YIELD_MULTIPLIER,
    VEND_RESTOCK_SECONDS,
    apply_miracle_grow,
    empty_planter,
    growth_seconds_to_next_stage,
    growth_stage_label,
    needs_water,
    planted_from_seed,
    refresh_planter_growth,
    restock_vending,
)
from space_online.game.objects.food import MUTANT_OF
from space_online.game.objects.items import (
    HAND_SIDES,
    PDA_ID,
    add_to_inventory,
    format_inventory_label,
    get_item_definition,
    item_name,
)
from space_online.game.special_rooms.shared import (
    SpecialRoomBase,
    button,
    npc_contact_widgets,
    register_stand,
    room_action,
    sell_from_stock,
    send_produce_to_kitchen,
    text_line,
)

LIQUID_CONSUMABLE_IDS = {"miracle_grow", "plentiful_harvest", "the_ooze_mutagen"}

# Reusable tools that clear a planter; each maps to a growth_class predicate
# for which plants they're allowed to clear.
TOOL_GROWTH_CLASS_RULES = {
    "trowel": lambda growth_class: growth_class != "tree",
    "chainsaw": lambda growth_class: growth_class == "tree",
}

VEND_FILTERS = (("all", "All"), ("seed", "Seeds"), ("liquid", "Liquids"), ("tool", "Tools"))


class Botany(SpecialRoomBase):
    ROOM_TITLE = "Botany Lab"
    ROOM_HEADING = "Station Botany Lab"
    ROOM_DESCRIPTION = (
        "The botany lab is filled with plants of all varieties. Hydroponic systems line the walls, "
        "and bright grow lights illuminate rows of planters. The air is humid and smells of fresh "
        "soil and vegetation."
    )
    DOOR_KEY = BOTANY_KEY
    STATION_ENTRIES = ({"label": "Enter Botany Station", "mode": "botany_station"},)
    CONTACT_POSTS = {"Botanist": DOOR_KEY}

    def room_options(self):
        widgets = [button("View Plants", "room.view_plants")]
        widgets += npc_contact_widgets(
            self.game,
            "Botanist",
            self.DOOR_KEY,
            talk_label="Talk to Botanist",
            talk_action="talk_to_botanist",
            absent_flavor="The botanist is away from the lab.",
        )
        return widgets

    def station_buttons(self, mode):
        return [
            text_line("Botany Station Controls", style="title"),
            button("Botany Vending Machine", "room.access_botany_vending"),
            button("View Plants", "room.view_plants"),
            button("Send Produce to the Kitchen", "room.send_produce"),
        ]

    @room_action(npc="Botanist")
    def talk_to_botanist(self):
        self.game.open_panel("botany_stand")

    @room_action
    def view_plants(self):
        """The planters, for anyone to look at and for those who may work the station to tend."""
        self.game.open_panel("planter_rows")

    @room_action(station="botany_station")
    def access_botany_vending(self):
        self.game.open_panel("botany_vending")

    @room_action(station="botany_station")
    def send_produce(self):
        send_produce_to_kitchen(self.game)


def _may_tend(game):
    """Whether the player is in the Botany Lab and may work its station."""
    return game.location_key() == BOTANY_KEY and game.current_room().station_allowed("botany_station")


@register_panel("planter_rows", "View Plants")
def planter_rows_panel(game, state):
    return {"rows": range(PLANTER_ROWS)}


@panel_action("planter_rows")
def choose_row(game, state, args):
    row = int(args["row"])
    if 0 <= row < PLANTER_ROWS:
        game.replace_panel("planter_row", row=row)


def _planter_card(planter, index, elapsed_seconds, may_tend):
    card = {
        "index": index,
        "title": f"Planter {index + 1}: {planter['plant']}" if planter["occupied"] else f"Planter {index + 1}: Empty",
        "occupied": planter["occupied"],
        "buffs": [],
        "can_harvest": False,
    }
    if not planter["occupied"]:
        card.update(stage="Status: Empty", stage_tone=None, time="This planter is ready for seeds.", time_tone="muted")
        return card

    growth_stage = refresh_planter_growth(planter, elapsed_seconds)
    if planter["miracle_grow"] > 0:
        card["buffs"].append("Miracle Grow")
    if planter["yield_multiplier"] > 1:
        card["buffs"].append("Plentiful Harvest")
    if planter["ooze_applied"]:
        card["buffs"].append("The Ooze")

    if planter["dead"]:
        card.update(
            stage="Status: Dead", stage_tone="bad",
            time="Needs to be cleared with a Trowel or Chainsaw.", time_tone="bad",
        )
        return card

    thirsty = needs_water(planter)
    card.update(
        stage=(
            f"Stage: {growth_stage_label(growth_stage)} ({growth_stage}/{GROWTH_STAGES})"
            + (" - needs water" if thirsty else "")
        ),
        stage_tone="warn" if thirsty else None,
    )
    if growth_stage >= GROWTH_STAGES:
        card.update(time="Ready to harvest", time_tone="ok", can_harvest=may_tend)
    else:
        next_in = growth_seconds_to_next_stage(
            planter["planted_at_seconds"],
            planter["growth_class"],
            elapsed_seconds,
            planter["miracle_grow"],
        )
        card.update(time=f"Next stage in {format_elapsed(next_in)}", time_tone="info")
    return card


def _planter_reading(planter, index, elapsed_seconds):
    """What a Botanist's PDA reads off a planter."""
    if not planter["occupied"]:
        return "Empty. Ready for seeds."
    card = _planter_card(planter, index, elapsed_seconds, False)
    facts = [planter["plant"], card["stage"], card["time"], *card["buffs"]]
    if not planter["dead"]:
        facts.append(f"Yield: {planter['yield_multiplier']}")
        facts.append(f"Mutation chance: {MUTATION_CHANCE:.0%}" if planter["ooze_applied"] else "No mutation chance")
    return ". ".join(fact.rstrip(".") for fact in facts) + "."


@register_panel("planter_row", "Viewing Plants", close_label="Back", close_action="panel.back")
def planter_row_panel(game, state):
    row = state["row"]
    may_tend = _may_tend(game)
    planters = game.player_data["botany"]["planters"]
    elapsed_seconds = get_elapsed_seconds(game.player_data)
    start = row * PLANTERS_PER_ROW

    hand_buttons = []
    if may_tend:
        hands = game.player_data["hands"]
        for side, label in HAND_SIDES:
            held = hands[side]
            hand_buttons.append({"side": side, "label": f"Use {held['name']}" if held else f"Use {label}"})

    return {
        "title": f"Viewing Plants - Row {row + 1}",
        "cards": [
            _planter_card(planters[i], i, elapsed_seconds, may_tend)
            for i in range(start, start + PLANTERS_PER_ROW)
        ],
        "hand_buttons": hand_buttons,
    }


@panel_action("planter_row")
def back(game, state, args):
    game.replace_panel("planter_rows")


@panel_action("planter_row", "hands")
def open_hands(game, state, args):
    game.open_panel("hands")


def _row_planter(game, state, args):
    """(index, planter) for a planter in this panel's row that the player may tend, or (None, None)."""
    index = int(args["index"])
    start = state["row"] * PLANTERS_PER_ROW
    if not _may_tend(game) or not (start <= index < start + PLANTERS_PER_ROW):
        return None, None
    return index, game.player_data["botany"]["planters"][index]


@panel_action("planter_row")
def harvest(game, state, args):
    planter_index, planter = _row_planter(game, state, args)
    if planter is None or not planter["occupied"] or planter["dead"]:
        return

    growth_stage = refresh_planter_growth(planter, get_elapsed_seconds(game.player_data))
    if growth_stage < GROWTH_STAGES:
        game.alert("Not Ready", f"Planter {planter_index + 1} is not ready to harvest yet.")
        return

    mutated = planter["ooze_applied"] and random.random() < MUTATION_CHANCE
    produce = get_item_definition(MUTANT_OF[planter["produces"]] if mutated else planter["produces"])
    produce["quantity"] = planter["yield_multiplier"]
    add_to_inventory(game.player_data, produce)
    game.player_data["botany"]["planters"][planter_index] = empty_planter()
    harvested = f"{produce['quantity']}x {produce['name']} from planter {planter_index + 1}"
    game.add_note(f"Harvested {harvested}.")
    if mutated:
        game.alert("Mutation", f"The ooze has changed the plant. You harvest {harvested}.")


@panel_action("planter_row")
def use_hand(game, state, args):
    planter_index, planter = _row_planter(game, state, args)
    hand_side = args["side"]
    hands = game.player_data["hands"]
    if planter is None or hand_side not in hands:
        return
    item = hands[hand_side]
    if item is None:
        game.alert("Empty Hand", f"Your {hand_side} hand is empty.")
    elif item["id"] == PDA_ID:
        _scan_planter(game, planter, planter_index)
    elif item["id"] in BOTANY_SEED_IDS:
        _plant_seed(game, planter, planter_index, hand_side)
    elif not planter["occupied"]:
        game.alert("Nothing Planted", "There is nothing planted in this planter.")
    elif item["id"] == "watering_can" or item["id"] in LIQUID_CONSUMABLE_IDS:
        _pour(game, planter, planter_index, hand_side)
    elif item["id"] in TOOL_GROWTH_CLASS_RULES:
        _ask_to_clear(game, planter, planter_index, item)
    else:
        game.alert("Cannot Use", f"The {item['name']} can't be used on planters.")


def _scan_planter(game, planter, planter_index):
    reading = NO_SCANNER
    if game.player_data["job"] == "Botanist":
        reading = _planter_reading(planter, planter_index, get_elapsed_seconds(game.player_data))
    game.alert(f"PDA Scan: Planter {planter_index + 1}", reading)


def _plant_seed(game, planter, planter_index, hand_side):
    if planter["occupied"]:
        game.alert(
            "Planter Occupied",
            f"Planter {planter_index + 1} already has a plant in it. Choose an empty planter.",
        )
        return
    hands = game.player_data["hands"]
    seed = hands[hand_side]
    game.player_data["botany"]["planters"][planter_index] = planted_from_seed(
        seed, get_elapsed_seconds(game.player_data))
    hands[hand_side] = None
    game.add_note(f"Planted {seed['name']} in planter {planter_index + 1} using your {hand_side} hand.")


def _pour(game, planter, planter_index, hand_side):
    """Water the plant, or use up the liquid in that hand on it, unless it would be wasted."""
    hands = game.player_data["hands"]
    item_id = hands[hand_side]["id"]
    elapsed_seconds = get_elapsed_seconds(game.player_data)
    wasted = _wasted_on(planter, item_id, refresh_planter_growth(planter, elapsed_seconds))
    if wasted:
        game.alert(*wasted)
    elif item_id == "watering_can":
        planter["watered"] = True
        game.add_note(f"Watered planter {planter_index + 1}.")
    else:
        _apply_liquid(game, planter, planter_index, item_id, elapsed_seconds)
        hands[hand_side] = None


def _wasted_on(planter, item_id, growth_stage):
    """(title, message) when item_id would do nothing for this plant, else None."""
    mature = growth_stage >= GROWTH_STAGES
    if planter["dead"]:
        return "Plant Dead", "This plant has died. It needs to be cleared with a Trowel or Chainsaw."
    if item_id == "watering_can" and (mature or planter["watered"]):
        return "No Water Needed", "This plant doesn't need water right now."
    if item_id == "miracle_grow" and planter["miracle_grow"]:
        return "Already Applied", "This plant already has Miracle Grow."
    if item_id == "miracle_grow" and mature:
        return "Fully Grown", "This plant is already fully grown."
    if item_id == "plentiful_harvest" and planter["yield_multiplier"] > 1:
        return "Already Applied", "This plant already has Plentiful Harvest."
    if item_id == "the_ooze_mutagen" and planter["ooze_applied"]:
        return "Already Applied", "This plant has already soaked up The Ooze."
    return None


def _apply_liquid(game, planter, planter_index, item_id, elapsed_seconds):
    if item_id == "miracle_grow":
        apply_miracle_grow(planter, elapsed_seconds)
        game.add_note(f"Applied Miracle Grow to planter {planter_index + 1}.")
    elif item_id == "plentiful_harvest":
        planter["yield_multiplier"] = PLENTIFUL_HARVEST_YIELD_MULTIPLIER
        game.add_note(f"Applied Plentiful Harvest to planter {planter_index + 1}.")
    else:
        planter["ooze_applied"] = True
        game.alert("Mutation", "The ooze soaks into the roots. This plant's harvest may come out changed.",
                   note=f'Applied "The Ooze" Mutagen to planter {planter_index + 1}.')


def _ask_to_clear(game, planter, planter_index, tool):
    if not TOOL_GROWTH_CLASS_RULES[tool["id"]](planter["growth_class"]):
        wrong_hint = "Use a Chainsaw on trees." if tool["id"] == "trowel" else "Use a Trowel on non-tree plants."
        game.alert("Wrong Tool", f"The {tool['name']} can't clear this plant. {wrong_hint}")
        return
    game.ask(
        "Clear Planter",
        f"Clear planter {planter_index + 1} with the {tool['name']}? The plant will be lost.",
        [
            ("Yes", "clear_planter", {"index": planter_index, "item_name": tool["name"]}),
            ("No", None, None),
        ],
    )


@choice_handler("clear_planter")
def clear_planter(game, index, item_name):
    if _may_tend(game):
        game.player_data["botany"]["planters"][index] = empty_planter()
        game.add_note(f"Cleared planter {index + 1} with the {item_name}.")


def announce_planter_changes(game):
    """Refresh every planter on the clock, reporting each plant that died and noting each one that matured.

    A planter's "announced" field records the status already told, so a change that another
    refresh found first is still told here exactly once.
    """
    elapsed_seconds = get_elapsed_seconds(game.player_data)
    for index, planter in enumerate(game.player_data["botany"]["planters"]):
        growth_stage = refresh_planter_growth(planter, elapsed_seconds)
        if not planter["occupied"] or planter["announced"] or planter["tended_by"]:
            continue
        where = f"The {planter['plant']} in planter {index + 1}"
        if planter["dead"]:
            planter["announced"] = "dead"
            game.alert("Plant Died", f"{where} died for lack of water.", kind="warning", note=True)
        elif growth_stage >= GROWTH_STAGES:
            planter["announced"] = "mature"
            game.alert("Plant Ready", f"{where} is ready to harvest.", note=True)


def _vending_stock(game):
    return restock_vending(game.player_data["botany"], get_elapsed_seconds(game.player_data))


@register_panel("botany_vending", "Botany Vending Machine")
def botany_vending_panel(game, state):
    kind = state.get("filter", "all")
    stock = _vending_stock(game)
    available = []
    for item_id, (price, _) in BOTANY_VEND_CATALOG.items():
        item = get_item_definition(item_id)
        if kind == "all" or kind in item["attributes"]["vend_kinds"]:
            available.append({"id": item_id, "name": item["name"], "price": price, "stock": stock[item_id]})
    return {
        "filters": VEND_FILTERS,
        "filter": kind,
        "credits": game.player_data["credits"],
        "available": available,
        "owned": [
            format_inventory_label(item)
            for item in game.player_data["inventory"]
            if item["id"] in BOTANY_VEND_CATALOG
        ],
    }


@panel_action("botany_vending", "filter")
def vending_filter(game, state, args):
    if args["kind"] in dict(VEND_FILTERS):
        state["filter"] = args["kind"]


@panel_action("botany_vending", "buy")
def buy_vending_item(game, state, args):
    item_id = args["item_id"]
    if item_id in BOTANY_VEND_CATALOG:
        sell_from_stock(game, item_id, BOTANY_VEND_CATALOG[item_id][0], "the botany vending machine",
                        _vending_stock(game), f"The machine is out of {item_name(item_id)}. "
                                              f"It restocks one every {VEND_RESTOCK_SECONDS // 60} minutes.")


register_stand("botany_stand", "Produce Stand", "The botanist sells fresh produce from the lab.",
               BOTANIST_STAND_PRICES, "the Botanist")
