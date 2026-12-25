"""Captain's Station Status: aggregate live station data for the briefing panel."""

import collections

from space_online.game.helper_methods import gas_mix
from space_online.game.helper_methods.access_requests import pending_access_request
from space_online.game.helper_methods.health_bands import health_band, overall_health
from space_online.game.helper_methods.antagonists import alert_level, sightings
from space_online.game.helper_methods.rounds import shuttle_status
from space_online.game.helper_methods.game_clock import format_elapsed, get_elapsed_seconds
from space_online.game.helper_methods.hazards import hazard_lines
from space_online.game.helper_methods.jail import has_fine, is_jailed, warrant_reason_text
from space_online.game.helper_methods.npc_movement import at_post, can_work, everyone, is_posted
from space_online.game.helper_methods.oxygen_helper import WARNING_THRESHOLDS
from space_online.game.helper_methods.power_constants import (
    BATTERY_BAND_TONES,
    SYSTEM_NAMES,
    battery_band,
    system_online,
)
from space_online.game.helper_methods.station_air import air_threat, reservoir_share
from space_online.game.objects.gases import STATION_AIR
from space_online.game.helper_methods.ui_panels import register_panel
from space_online.game.maps import donut
from space_online.game.objects.botany_items import GROWTH_STAGES, needs_water, refresh_all_planters_growth

OXYGEN_STRESS_THRESHOLD = WARNING_THRESHOLDS[0]

OVERALL_TONES = {"NOMINAL": "ok", "CAUTION": "caution", "CRITICAL": "bad"}
SEVERITY_TONES = {"critical": "bad", "caution": "caution"}


def crew_health_status(member):
    """(Healthy / Minor injuries / Injured / Critical, tone) for a crew member's overall health."""
    return health_band(overall_health(member))


def _is_on_duty(member, player_data):
    """Posted NPCs are on duty at their post; everyone else is unless they are jailed or too hurt to work."""
    if not can_work(member):
        return False
    return member is player_data or not is_posted(member) or at_post(member)


def power_status(player_data):
    """The battery, every system and the station air, as Station Status and the Power Readout show them."""
    power = player_data["station_power"]
    band = battery_band(power["battery_level"])
    atmos = player_data["atmos"]
    threat = air_threat(atmos["air"])
    systems = []
    for key, label in SYSTEM_NAMES.items():
        if key in power["faults"]:
            status, tone = "Fault", "warn"
        else:
            status, tone = ("Online", "ok") if system_online(player_data, key) else ("Offline", "bad")
        systems.append({"name": label, "level": power["system_levels"][key], "status": status,
                        "status_tone": tone})
    return {
        "battery_level": power["battery_level"],
        "battery_band": band.title(),
        "battery_tone": BATTERY_BAND_TONES[band],
        "solar_charging": power["solar_charging"],
        "power_mode": power["power_mode"],
        "systems": systems,
        "oxygen_threat": threat,
        "air": {
            "oxygen": 100 * gas_mix.fractions(atmos["air"]).get("Oxygen", 0),
            "pressure": gas_mix.pressure(atmos["air"], STATION_AIR["volume"]),
            "reservoir": 100 * reservoir_share(atmos["reservoir"]),
            "tone": "ok" if threat == "safe" else "bad",
        },
    }


def _crew_status(player_data):
    all_crew = everyone(player_data)
    health = collections.Counter(crew_health_status(member)[0] for member in all_crew)
    on_duty = sum(1 for member in all_crew if _is_on_duty(member, player_data))
    return {
        "complement": len(all_crew),
        "on_duty": on_duty,
        "away": len(all_crew) - on_duty,
        "healthy": health["Healthy"],
        "minor": health["Minor injuries"],
        "injured": health["Injured"],
        "critical": health["Critical"],
        "oxygen_stress": sum(1 for member in all_crew if member["damage"]["oxygen"] >= OXYGEN_STRESS_THRESHOLD),
    }


def _security_status(player_data):
    wanted, jailed, fined = [], [], []
    for member in everyone(player_data):
        name = member["name"]
        if member["warrant"]:
            wanted.append({"text": f"{name} - {warrant_reason_text(member)} (wanted)", "tone": "bad"})
        if is_jailed(member):
            reason = member["warrant_reason"] or member["fine_reason"] or "detained"
            jailed.append({"text": f"{name} - {reason} (jailed)", "tone": "warn"})
        if has_fine(member):
            fined.append({"text": f"{name} - {member['fine_reason'] or 'unpaid fine'} ({member['fine_amount']:.0f} cr)",
                          "tone": "caution"})
    return {
        "wanted_count": len(wanted),
        "jailed_count": len(jailed),
        "fines_count": len(fined),
        "details": wanted + jailed + fined,
        "security_systems_online": system_online(player_data, "security_systems"),
    }


def _facilities_status(player_data):
    planters = refresh_all_planters_growth(player_data, get_elapsed_seconds(player_data))
    occupied = [planter for planter in planters if planter["occupied"]]
    return {
        "stores": player_data["stores"],
        "locked_rooms": [donut.ROOMS[key].name for key in donut.LOCKABLE_ROOM_KEYS
                         if player_data["ship_map"][key]["locked"]],
        "botany_occupied": len(occupied),
        "botany_total": len(planters),
        "botany_mature": sum(1 for planter in occupied if planter["growth_stage"] >= GROWTH_STAGES),
        "botany_dead": sum(1 for planter in occupied if planter["dead"]),
        "botany_thirsty": sum(1 for planter in occupied if not planter["tended_by"] and needs_water(planter)),
    }


def _alert(text, critical=False):
    severity = "critical" if critical else "caution"
    return {"text": text, "severity": severity, "tone": SEVERITY_TONES[severity]}


def _alerts(player_data, power, crew, security, facilities):
    """Everything that needs attention, in the order the panel lists it."""
    air = power["oxygen_threat"]
    band = battery_band(power["battery_level"])
    alerts = []
    if air == "emergency":
        alerts.append(_alert("Station air unbreathable: breathing emergency active", critical=True))
    elif air == "damaging":
        alerts.append(_alert("Station air unhealthy: breathing damage active"))
    if band in ("outage", "critical"):
        alerts.append(_alert(f"Battery critical ({power['battery_level']:.0f}%)", critical=True))
    elif band == "low":
        alerts.append(_alert(f"Battery low ({power['battery_level']:.0f}%)"))
    if crew["critical"]:
        alerts.append(_alert(f"{crew['critical']} crew in critical condition", critical=True))
    elif crew["injured"]:
        alerts.append(_alert(f"{crew['injured']} crew injured"))
    if crew["oxygen_stress"]:
        alerts.append(_alert(f"Oxygen stress affecting {crew['oxygen_stress']} crew", critical=air == "emergency"))
    for announcement in player_data.get("announcements", []):
        if all(alert["text"] != announcement["text"] for alert in alerts):
            alerts.append(_alert(announcement["text"], critical=True))
    if security["wanted_count"]:
        alerts.append(_alert(f"{security['wanted_count']} wanted crew on station"))
    if security["jailed_count"]:
        alerts.append(_alert(f"{security['jailed_count']} crew currently jailed"))
    if security["fines_count"]:
        alerts.append(_alert(f"{security['fines_count']} crew with unpaid fines"))
    if facilities["locked_rooms"]:
        alerts.append(_alert(f"Locked rooms: {', '.join(facilities['locked_rooms'])}"))
    request = pending_access_request(player_data)
    if request:
        alerts.append(_alert(f"Pending access request: {request['requester_name']} → {request['requested_job']}"))
    alerts += [_alert(line, critical=True) for _, line in hazard_lines(player_data)]
    level, _ = alert_level(player_data)
    if level != "Green":
        red = level == "Red"
        alerts.append(_alert(f"Station alert level: {level}", critical=red))
        alerts += [_alert(sighting, critical=red) for sighting in sightings(player_data)]
    shuttle = shuttle_status(player_data)
    if shuttle:
        alerts.append(_alert(f"Crew shuttle: {shuttle}"))
    alerts += [_alert(f"Duty waiting: {duty['summary']}") for duty in player_data["duties"]]
    faulted = [system["name"] for system in power["systems"] if system["status"] == "Fault"]
    if faulted:
        alerts.append(_alert(f"System fault: {', '.join(faulted)}"))
    if facilities["botany_thirsty"]:
        alerts.append(_alert(f"Botany planters needing water: {facilities['botany_thirsty']}"))
    if facilities["botany_dead"]:
        alerts.append(_alert(f"Botany planters with dead plants: {facilities['botany_dead']}"))
    return alerts


def collect_station_status(player_data):
    """What the Station Status panel shows. The alert list decides the headline: CRITICAL with a critical alert on
    it, CAUTION with any other, NOMINAL with none."""
    power = power_status(player_data)
    crew = _crew_status(player_data)
    security = _security_status(player_data)
    facilities = _facilities_status(player_data)
    alerts = _alerts(player_data, power, crew, security, facilities)
    if any(alert["severity"] == "critical" for alert in alerts):
        overall = "CRITICAL"
    else:
        overall = "CAUTION" if alerts else "NOMINAL"
    return {
        "elapsed_display": format_elapsed(get_elapsed_seconds(player_data)),
        "cycle_number": player_data["stock_market"]["cycle_number"],
        "overall": overall,
        "overall_tone": OVERALL_TONES[overall],
        "alerts": alerts,
        "power": power,
        "crew": crew,
        "security": security,
        "facilities": facilities,
    }


@register_panel("station_status", "Station Status")
def station_status_panel(game, state):
    return collect_station_status(game.player_data)
