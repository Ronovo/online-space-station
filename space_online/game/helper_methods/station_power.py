"""The rules that change the station's power: system levels, power modes, the solar array, repairs and the battery."""

from space_online.game.helper_methods.engine import engine_output
from space_online.game.helper_methods.lighting_helper import clamp_lighting_for_battery
from space_online.game.helper_methods.oxygen_helper import (
    LIFE_SUPPORT_DAMAGE_BEGIN_MESSAGE,
    LIFE_SUPPORT_DAMAGE_BEGIN_TITLE,
    OXYGEN_DEPLETION_ANNOUNCEMENT_TEXT,
    OXYGEN_DEPLETION_FOLLOWUP_MESSAGE,
    OXYGEN_DEPLETION_FOLLOWUP_TITLE,
    OXYGEN_DEPLETION_MODAL_BODY,
    life_support_entering_damage_range,
)
from space_online.game.helper_methods.power_constants import (
    BALANCED_SYSTEM_LEVELS,
    BATTERY_CRITICAL,
    LOW_POWER_ALERT,
    POWER_OUTAGE_ALERT,
    SYSTEM_NAMES,
    calculate_discharge,
    calculate_solar_charge,
)
from space_online.game.helper_methods.ui_panels import panel_action, register_panel

POWER_MODE_LEVELS = {
    "balanced": BALANCED_SYSTEM_LEVELS,
    "high": {"life_support": 10, "hallway_lighting": 10, "security_systems": 10, "communication_array": 10},
    "low": {"life_support": 7, "hallway_lighting": 3, "security_systems": 5, "communication_array": 2},
    "emergency": {"life_support": 10, "hallway_lighting": 1, "security_systems": 3, "communication_array": 1},
}


def switch_solar(station_power, on):
    """Turn the solar array on or off. Returns whether that changed it."""
    changed = station_power["solar_charging"] != on
    station_power["solar_charging"] = on
    return changed


def power_up_blocked(station_power, system_key):
    """Why system_key can't be given power, as an alert's (title, message), or None when it can: life support can't
    run on a dead battery, and a faulted system stays off until it is repaired."""
    if system_key == "life_support" and station_power["battery_level"] <= 0:
        return "No Power", "The battery is dead. Life support can't run until it has some charge."
    if system_key in station_power["faults"]:
        return "System Fault", f"{SYSTEM_NAMES[system_key]} is faulted. Repair it before powering it back up."
    return None


def set_system_level(game, system_key, value):
    """Set a system's power level and apply life-support side effects."""
    levels = game.player_data["station_power"]["system_levels"]
    previous_value = levels[system_key]
    levels[system_key] = value

    if system_key == "life_support":
        if value == 0:
            if previous_value > 0:
                announce_oxygen_depletion(game)
            return
        game.player_data.pop("announcements", None)
        game.ui["announcement_active"] = False
        if life_support_entering_damage_range(previous_value, value):
            game.alert(LIFE_SUPPORT_DAMAGE_BEGIN_TITLE, LIFE_SUPPORT_DAMAGE_BEGIN_MESSAGE, kind="warning")


def apply_power_mode(game, mode):
    """Switch to a power mode, setting every system that isn't faulted to the mode's level. Returns a line such as
    "Life Support 0 to 7" for each level that changed. The lighting follows the mode from here on, so an
    antagonist's dim is no longer the Engineer's to undo."""
    power = game.player_data["station_power"]
    power.update(power_mode=mode, dimmed_from=None)
    changed = []
    for system_key, value in POWER_MODE_LEVELS[mode].items():
        before = power["system_levels"][system_key]
        if before != value and not power_up_blocked(power, system_key):
            set_system_level(game, system_key, value)
            changed.append(f"{SYSTEM_NAMES[system_key]} {before} to {value}")
    return changed


def repair_system(game, system_key):
    """Clear a system's fault and bring it back up to the level it had."""
    power = game.player_data["station_power"]
    power["faults"].remove(system_key)
    set_system_level(game, system_key, power["fault_levels"].pop(system_key))


def announce_oxygen_depletion(game):
    if game.ui["announcement_active"]:
        return

    game.player_data.setdefault("announcements", []).append({
        "text": OXYGEN_DEPLETION_ANNOUNCEMENT_TEXT,
        "type": "emergency",
    })
    game.ui["announcement_active"] = True
    game.open_panel("oxygen_announcement", gate=None)


@register_panel("oxygen_announcement", "STATION-WIDE EMERGENCY ANNOUNCEMENT", close_label=None)
def oxygen_announcement_panel(game, state):
    return {"body": OXYGEN_DEPLETION_MODAL_BODY}


@panel_action("oxygen_announcement")
def acknowledge(game, state, args):
    game.ui["announcement_active"] = False
    game.close_panel("oxygen_announcement")
    game.alert(OXYGEN_DEPLETION_FOLLOWUP_TITLE, OXYGEN_DEPLETION_FOLLOWUP_MESSAGE, kind="warning")


def tick_power(game, delta_seconds):
    """Charge the battery from the solar array and the Combustion Engine and drain it by what the systems draw,
    for the elapsed delta."""
    power = game.player_data["station_power"]
    net_change = (calculate_solar_charge(delta_seconds, power["solar_charging"])
                  + engine_output(game.player_data["engine"]) * delta_seconds / 60
                  - calculate_discharge(power["system_levels"], delta_seconds))

    old_level = power["battery_level"]
    new_level = max(0, min(100, old_level + net_change))
    power["battery_level"] = new_level
    clamp_lighting_for_battery(power)

    if 0 < new_level <= BATTERY_CRITICAL < old_level:
        game.alert("Low Power Warning", LOW_POWER_ALERT, kind="warning")
    elif new_level <= 0 < old_level:
        trigger_power_outage(game)


def trigger_power_outage(game):
    """The battery is flat, and life support goes down with it."""
    game.alert("Power Outage", POWER_OUTAGE_ALERT, kind="error",
               note="CRITICAL: Station suffered complete power failure. Life support shut down.")
    set_system_level(game, "life_support", 0)
