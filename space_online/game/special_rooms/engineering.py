from space_online.game.objects.items import (
    ALL_ITEMS,
    add_to_inventory,
    carried_or_held,
    get_item_definition,
    select_row,
)
from space_online.game.helper_methods.power_constants import (
    BATTERY_BAND_TONES,
    MAX_SYSTEM_LEVEL,
    SYSTEM_NAMES,
    SYSTEM_POWER_RATES,
    battery_band,
    system_draw,
)
from space_online.game.helper_methods.station_power import (
    POWER_MODE_LEVELS,
    apply_power_mode,
    power_up_blocked,
    repair_system,
    set_system_level,
    switch_solar,
)
from space_online.game.helper_methods import gas_mix
from space_online.game.helper_methods.atmos import canister_at, connect, port_canister, send_down_tube
from space_online.game.helper_methods.engine import (
    BURN_CHAMBER,
    DAMAGE_WARNINGS,
    HOT_LIMIT,
    LINES,
    SETTING_RANGES,
    engine_output,
    hint,
    wrecked,
)
from space_online.game.helper_methods.errands import record_duty_done
from space_online.game.helper_methods.stores import take_from_stores
from space_online.game.helper_methods.ui_panels import (
    current_feedback,
    panel_action,
    register_panel,
    set_feedback,
)
from space_online.game.special_rooms.shared import (
    SpecialRoomBase,
    button,
    npc_contact_widgets,
    room_action,
    text_line,
)
from space_online.game.maps.donut import ENGINEERING_KEY
from space_online.game.objects.gases import CANISTER

# What the fabricator makes, and the ore from the station stores that making each uses up. It lists them under their
# item category.
FABRICATION_ORE = {"wrench": 1, "screwdriver": 1, "wirecutters": 1, "repair_tool": 2, "fire_extinguisher": 1,
                   "basic_tools": 3, "gas_analyzer": 2, "transfer_valve": 3,
                   "welcome_guide": 0, "station_map": 0,
                   "crowbar": 2, "combat_knife": 3, "fire_axe": 4}
FABRICATOR_CATEGORIES = tuple(dict.fromkeys(ALL_ITEMS[item_id]["category"] for item_id in FABRICATION_ORE))

SYSTEM_CONTROLS = tuple(
    {"name": SYSTEM_NAMES[key], "key": key, "power_draw": power_draw, "battery": battery}
    for key, power_draw, battery in (
        ("life_support", "High", True),
        ("hallway_lighting", "Medium", True),
        ("security_systems", "Medium", False),
        ("communication_array", "Low", False),
    )
)

POWER_MODES = (
    ("Balanced (Standard Operation)", "balanced"),
    ("High Performance (Increased Draw)", "high"),
    ("Power Saving (Limited Functionality)", "low"),
    ("Emergency Only (Critical Systems)", "emergency"),
)

REPAIR_TOOL_IDS = ("basic_tools", "repair_tool")


class Engineering(SpecialRoomBase):
    ROOM_TITLE = "Engineering Bay"
    ROOM_HEADING = "Station Engineering Bay"
    ROOM_DESCRIPTION = (
        "The engineering bay is filled with equipment and tools. Various machines hum with power, "
        "and spare parts are organized on shelves. This is where the station's systems are maintained "
        "and repaired."
    )
    DOOR_KEY = ENGINEERING_KEY
    STATION_ENTRIES = ({"label": "Enter Engineering Station", "mode": "engineering_station"},)
    CONTACT_POSTS = {"Engineer": DOOR_KEY}

    def room_options(self):
        widgets = [button("Access Fabricator", "room.access_fabricator")]
        widgets += npc_contact_widgets(
            self.game,
            "Engineer",
            self.DOOR_KEY,
            talk_label="Talk to Engineer",
            talk_action="talk_to_engineer",
            absent_flavor="The engineer is away from the bay.",
        )
        return widgets

    def station_buttons(self, mode):
        return [
            text_line("Engineering Station Controls", style="title"),
            button("Engineering Panel", "room.access_engineering_panel"),
            button("Combustion Engine", "room.access_combustion_engine"),
        ]

    @room_action(npc="Engineer")
    def talk_to_engineer(self):
        self.game.alert("Engineer", "The engineer barely glances up from the console. 'Kinda busy here.'")

    @room_action
    def access_fabricator(self):
        self.game.open_panel("fabricator", category=FABRICATOR_CATEGORIES[0])

    @room_action(station="engineering_station")
    def access_engineering_panel(self):
        self.game.open_panel("engineering_panel")

    @room_action(station="engineering_station")
    def access_combustion_engine(self):
        self.game.open_panel("combustion_engine")


def fabricator_items(category):
    return [get_item_definition(item_id) for item_id in FABRICATION_ORE if ALL_ITEMS[item_id]["category"] == category]


def _fabricator_item(state):
    """The item picked on the fabricator, or None."""
    items = fabricator_items(state.get("category"))
    selected = state.get("selected")
    return items[selected] if selected is not None and 0 <= selected < len(items) else None


@register_panel("fabricator", "Fabricator")
def fabricator_panel(game, state):
    category = state.get("category")
    return {
        "categories": list(FABRICATOR_CATEGORIES),
        "category": category,
        "ore": game.player_data["stores"]["ore"],
        "item_rows": [{"id": item["id"],
                       "label": item["name"] + (f" ({FABRICATION_ORE[item['id']]} ore)"
                                                if FABRICATION_ORE[item["id"]] else "")}
                      for item in fabricator_items(category)],
        "selected": state.get("selected") if _fabricator_item(state) else None,
        "feedback": current_feedback(state),
    }


@panel_action("fabricator", "category")
def fabricator_category(game, state, args):
    if args["name"] in FABRICATOR_CATEGORIES:
        state["category"] = args["name"]
        state.pop("selected", None)
        state.pop("feedback", None)


@panel_action("fabricator", "select")
def fabricator_select(game, state, args):
    select_row(fabricator_items(state.get("category")), state, args)


def _fabricator_selection(state, prompt):
    item_def = _fabricator_item(state)
    if item_def is None:
        set_feedback(state, prompt, "warn")
    return item_def


@panel_action("fabricator")
def create(game, state, args):
    item_def = _fabricator_selection(state, "Please select a category and an item.")
    if item_def is None:
        return
    cost = FABRICATION_ORE[item_def["id"]]
    if not take_from_stores(game.player_data, "ore", cost):
        set_feedback(state, f"Not enough ore in the station stores: a {item_def['name']} takes {cost}.", "warn")
        return
    add_to_inventory(game.player_data, item_def)
    set_feedback(state, f"'{item_def['name']}' created successfully.", "info")
    game.add_note(f"Fabricated a {item_def['name']} ({item_def['id']}) in Engineering.")


@panel_action("fabricator", "examine")
def fabricator_examine(game, state, args):
    item_def = _fabricator_selection(state, "Please select a category and an item to examine.")
    if item_def is not None:
        set_feedback(state, f"Examine: {item_def['description']}", "caution", seconds=None)


def _power_draw(key, value):
    if value == 0:
        return {"text": "Power draw: None (System OFF)", "tone": "bad"}
    tone = "ok" if value <= 3 else "caution" if value <= 7 else "warn"
    return {"text": f"Power draw: {system_draw(key, value):.2f}% per minute", "tone": tone}


@register_panel("engineering_panel", "Engineering Panel", close_label="Close Panel")
def engineering_panel(game, state):
    power = game.player_data["station_power"]
    battery_level = power["battery_level"]
    band = battery_band(battery_level)
    critical = band in ("outage", "critical")
    levels = power["system_levels"]
    systems = []
    for control in SYSTEM_CONTROLS:
        value = levels[control["key"]]
        systems.append({
            **control,
            "value": value,
            "online": value > 0,
            "faulted": control["key"] in power["faults"],
            "draw": _power_draw(control["key"], value),
        })
    return {
        "battery_level": battery_level,
        "battery_tone": BATTERY_BAND_TONES[band],
        "battery_status": {"normal": "Normal operation", "low": "Low power mode"}.get(band, "Critical power level"),
        "battery_icon": "⚠️" if critical else "🔋",
        "battery_icon_tone": "bad" if critical else "ok",
        "solar": bool(power["solar_charging"]),
        "engine_output": engine_output(game.player_data["engine"]),
        "systems": systems,
        "max_level": MAX_SYSTEM_LEVEL,
        "power_modes": POWER_MODES,
        "power_mode": power["power_mode"],
    }


@panel_action("engineering_panel")
def toggle_solar(game, state, args):
    power = game.player_data["station_power"]
    switch_solar(power, not power["solar_charging"])
    game.alert(
        "Solar Control",
        "Solar arrays activated. Batteries now charging from solar power."
        if power["solar_charging"]
        else "Solar arrays deactivated. Battery charging stopped.",
    )


@panel_action("engineering_panel")
def set_level(game, state, args):
    system_key = args["system"]
    value = int(args["value"])
    if system_key not in SYSTEM_POWER_RATES or not 0 <= value <= MAX_SYSTEM_LEVEL:
        return
    power = game.player_data["station_power"]
    blocked = power_up_blocked(power, system_key)
    if value > 0 and blocked:
        game.alert(*blocked, kind="warning")
        return
    before = power["system_levels"][system_key]
    set_system_level(game, system_key, value)
    if system_key == "hallway_lighting":
        power["dimmed_from"] = None
    if before > 0 and value == 0 and system_key != "life_support":
        game.alert("Engineering Panel", f"{SYSTEM_NAMES[system_key]} switched off.")
    elif before == 0 and value > 0:
        game.alert("Engineering Panel", f"{SYSTEM_NAMES[system_key]} back on at level {value}.")


@panel_action("engineering_panel")
def set_power_mode(game, state, args):
    mode = args["mode"]
    if mode in POWER_MODE_LEVELS:
        apply_power_mode(game, mode)


@panel_action("engineering_panel")
def repair(game, state, args):
    power = game.player_data["station_power"]
    system_key = args["system"]
    if system_key in power["faults"]:
        repair_with_tools(game, SYSTEM_NAMES[system_key], lambda: repair_system(game, system_key), "It is back online.")


def repair_with_tools(game, name, fix, result):
    """Repair `name` by calling fix(), given Basic Tools or a Repair Tool carried or held. `result` is the sentence
    the log adds after saying so."""
    tool = carried_or_held(game.player_data, REPAIR_TOOL_IDS)
    if tool is None:
        game.alert("Repair", f"You need Basic Tools or a Repair Tool to repair the {name}.")
        return
    fix()
    record_duty_done(game.player_data)
    game.alert("Repair", f"You repair the {name} with the {tool['name']}. {result}",
               note=f"Repaired the {name} with the {tool['name']}.")


ENGINE_SETTINGS = (("mixer", "Mixer ratio (% fuel)"), ("injection", "Injection rate"), ("coolant", "Coolant flow"))


def _engine(game):
    return game.player_data["engine"]


def _damage_tone(damage):
    worn, failing = DAMAGE_WARNINGS
    return "bad" if damage >= failing else "caution" if damage >= worn else "ok"


@register_panel("combustion_engine", "Combustion Engine", close_label="Close Panel")
def combustion_engine_panel(game, state):
    engine = _engine(game)
    return {
        "gauge": gas_mix.readout(engine["chamber"], BURN_CHAMBER["volume"]),
        "rated": BURN_CHAMBER["rated"],
        "running": engine["running"],
        "hot": engine["hot"],
        "cold": engine["cold"],
        "difference": engine["hot"] - engine["cold"],
        "hot_limit": HOT_LIMIT,
        "output": engine_output(engine),
        "damage": engine["damage"],
        "damage_tone": _damage_tone(engine["damage"]),
        "hint": hint(engine),
        "slots": [canister and {"index": index, "label": canister["label"], "port": canister["port"],
                                "gauge": gas_mix.readout(canister["mix"], CANISTER["volume"])}
                  for index, canister in enumerate(engine["canisters"])],
        "lines": [(line, name) for line, (name, _, _) in LINES.items()],
        "settings": [{"key": key, "label": label, "value": engine["settings"][key], "max": SETTING_RANGES[key]}
                     for key, label in ENGINE_SETTINGS],
        "coolant_fault": engine["coolant_fault"],
        "repairable": engine["damage"] > 0 and not engine["running"],
        "feedback": current_feedback(state),
    }


@panel_action("combustion_engine")
def set_setting(game, state, args):
    key = args["setting"]
    if key in SETTING_RANGES:
        _engine(game)["settings"][key] = max(0, min(SETTING_RANGES[key], int(args["value"])))


@panel_action("combustion_engine")
def ignite(game, state, args):
    engine = _engine(game)
    if engine["running"]:
        set_feedback(state, "The engine is already running.")
    elif wrecked(engine):
        set_feedback(state, "The chamber is wrecked. Repair it first.", "warn")
    elif port_canister(engine, "fuel") is None:
        set_feedback(state, "Connect a canister as Fuel first.", "warn")
    else:
        engine["running"] = True
        game.add_note("Lit the combustion engine.")
        set_feedback(state, "The igniter sparks, and the chamber catches.", "ok")


@panel_action("combustion_engine")
def shut_down(game, state, args):
    engine = _engine(game)
    if not engine["running"]:
        set_feedback(state, "The engine isn't running.")
        return
    engine["running"] = False
    game.add_note("Shut the combustion engine down.")
    set_feedback(state, "The injectors close and the burn dies away.")


@panel_action("combustion_engine")
def emergency_vent(game, state, args):
    _engine(game).update(chamber=gas_mix.empty_mix(), running=False)
    game.add_note("Vented the combustion chamber to space.")
    set_feedback(state, "The chamber vents to space. Whatever was burning goes out.")


@panel_action("combustion_engine")
def set_port(game, state, args):
    engine = _engine(game)
    canister = canister_at(engine["canisters"], int(args["index"]))
    port = args.get("port") or None
    if canister is None or (port is not None and port not in LINES):
        return
    if engine["running"] and (canister["port"] or (port and port_canister(engine, port))):
        set_feedback(state, "Shut the engine down before changing a line it is drawing from.", "warn")
        return
    connect(engine, canister, port)
    set_feedback(state, f"{canister['label']} is connected as {LINES[port][0]}." if port
                 else f"{canister['label']} is disconnected.")


@panel_action("combustion_engine")
def send_to_atmospherics(game, state, args):
    bay, index = _engine(game)["canisters"], int(args["index"])
    if canister_at(bay, index) is not None:
        send_down_tube(game, state, bay, index, game.player_data["atmos"]["canisters"],
                       "the Atmospherics Canister Rack")


@panel_action("combustion_engine")
def repair_coolant_line(game, state, args):
    engine = _engine(game)
    if engine["coolant_fault"]:
        repair_with_tools(game, "coolant line", lambda: engine.update(coolant_fault=False), "Coolant flows again.")


@panel_action("combustion_engine")
def repair_chamber(game, state, args):
    engine = _engine(game)
    if engine["damage"] > 0 and not engine["running"]:
        repair_with_tools(game, "combustion chamber", lambda: engine.update(damage=0.0), "It is ready to light.")
