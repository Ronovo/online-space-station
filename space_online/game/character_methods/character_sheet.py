import datetime

from space_online.game.helper_methods.alcohol_helper import DOCTOR_SOBER_FLOOR
from space_online.game.helper_methods.station_air import tank_on
from space_online.game.helper_methods.health_bands import (
    DAMAGE_TYPES,
    LIMBS,
    average_damage,
    average_limb_health,
    damage_band,
    health_band,
    limb_label,
)
from space_online.game.helper_methods.ui_panels import panel_action, register_panel
from space_online.game.objects.items import inventory_item_count, tank_pressure


@register_panel("character_sheet", "Character Sheet")
def character_sheet_panel(game, state):
    player_data = game.player_data
    alcohol_value = player_data["alcohol_percent"]

    damage_rows = []
    for key in DAMAGE_TYPES:
        value = player_data["damage"][key]
        status, tone = damage_band(value)
        damage_rows.append({"name": key.title(), "value": value, "tone": tone,
                            "effect": None if status == "Clear" else status})

    limbs = [
        {
            "name": limb_label(limb),
            "health": player_data["limbs"][limb],
            "tone": health_band(player_data["limbs"][limb])[1],
        }
        for limb in LIMBS
    ]

    needs = [{"name": need.title(), "value": value, "tone": damage_band(value)[1]}
             for need, value in player_data["needs"].items()]

    tank = tank_on(player_data)
    limb_health = average_limb_health(player_data)
    damage_health = 100 - average_damage(player_data)

    return {
        "name": player_data["name"],
        "job": player_data["job"],
        "department": player_data["department"],
        "credits": player_data["credits"],
        "alcohol": alcohol_value,
        "alcohol_tone": damage_band(alcohol_value)[1],
        "sober_hint": alcohol_value >= DOCTOR_SOBER_FLOOR,
        "inventory_count": inventory_item_count(player_data),
        "holdings_count": len(player_data["stock_holdings"]),
        "notes_count": len(player_data["notes"]),
        "needs": needs,
        "damage": damage_rows,
        "limbs": limbs,
        "damage_health": damage_health,
        "damage_health_tone": health_band(damage_health)[1],
        "limb_health": limb_health,
        "limb_health_tone": health_band(limb_health)[1],
        "tank_kpa": tank_pressure(tank["attributes"]["contents"]) if tank else None,
    }


@panel_action("character_sheet", "inventory")
def open_inventory(game, state, args):
    game.open_panel("inventory")


@panel_action("character_sheet", "holdings")
def open_holdings(game, state, args):
    game.open_panel("holdings")


@panel_action("character_sheet", "notes")
def open_notes(game, state, args):
    game.open_panel("notes")


@register_panel("holdings", "Stock Holdings")
def holdings_panel(game, state):
    return {"holdings": list(game.player_data["stock_holdings"].items())}


@register_panel("notes", "Character Notes")
def notes_panel(game, state):
    notes = []
    for note in reversed(game.player_data["notes"]):
        formatted_time = datetime.datetime.fromisoformat(note["timestamp"]).strftime("%Y-%m-%d %H:%M:%S")
        notes.append({"time": formatted_time, "text": note["text"]})
    return {"notes": notes}
