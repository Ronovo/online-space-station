import math

from space_online.game.helper_methods.alcohol_helper import (
    ALCOHOL_DECAY_AMOUNT,
    ALCOHOL_DECAY_SECONDS,
    DOCTOR_SOBER_FLOOR,
    sober_up_cost,
)
from space_online.game.helper_methods.oxygen_helper import DOCTOR_REQUIRED_FLOOR
from space_online.game.helper_methods.errands import finish_duty, open_duties
from space_online.game.helper_methods.health_bands import (
    DAMAGE_TYPES,
    average_limb_health,
    damage_band,
    heal_fully,
    health_band,
    limb_label,
)
from space_online.game.helper_methods.crew_work import next_work_in
from space_online.game.helper_methods.game_clock import format_elapsed
from space_online.game.helper_methods.npc_movement import crew_named
from space_online.game.helper_methods.station_status import crew_health_status
from space_online.game.helper_methods.stores import take_from_stores
from space_online.game.special_rooms.shared import (
    SpecialRoomBase,
    available_npc,
    button,
    npc_contact_widgets,
    room_action,
    text_line,
)
from space_online.game.helper_methods.ui_panels import choice_handler, panel_action, register_panel
from space_online.game.maps.donut import CHEMISTRY_KEY, MEDBAY_KEY

OUT_OF_REMEDIES = "MedBay is out of remedies. Nobody can be treated until Chemistry sends more."

COST_MULTIPLIERS = {
    "blunt": 1,
    "poison": 2,
    "oxygen": 2,
    "burn": 3,
}


def assess_injuries(player_data):
    """Return limb/non-limb damage breakdown and treatment costs."""
    limbs = player_data["limbs"]
    damage = player_data["damage"]

    limb_details = []
    blunt_points = 0
    injured_limbs = []
    critical_limbs = []

    for limb, health in limbs.items():
        limb_name = limb_label(limb)
        points = max(0, 100 - health)
        blunt_points += points
        status = health_band(health)[0]
        limb_details.append({
            "key": limb,
            "name": limb_name,
            "health": health,
            "points": points,
            "status": status,
        })
        if status == "Injured":
            injured_limbs.append(limb_name)
        elif status == "Critical":
            critical_limbs.append(limb_name)

    non_limb = {}
    for dtype in DAMAGE_TYPES:
        value = damage.get(dtype, 0) or 0
        non_limb[dtype] = {
            "value": value,
            "status": damage_band(value)[0],
            "multiplier": COST_MULTIPLIERS[dtype],
            "cost": math.ceil(value * COST_MULTIPLIERS[dtype]) if value > 0 else 0,
        }

    blunt_cost = math.ceil(blunt_points * COST_MULTIPLIERS["blunt"]) if blunt_points > 0 else 0
    total_cost = blunt_cost + sum(info["cost"] for info in non_limb.values())

    overall_limb_health = average_limb_health(player_data)

    active_damage_types = [
        dtype.title() for dtype in DAMAGE_TYPES if non_limb[dtype]["value"] > 0
    ]

    return {
        "limbs": limbs,
        "limb_details": limb_details,
        "injured_limbs": injured_limbs,
        "critical_limbs": critical_limbs,
        "overall_limb_health": overall_limb_health,
        "blunt_points": blunt_points,
        "blunt_cost": blunt_cost,
        "non_limb": non_limb,
        "active_damage_types": active_damage_types,
        "total_cost": total_cost,
    }


def format_cost_breakdown(assessment):
    """Itemized treatment cost lines for popups."""
    lines = []
    if assessment["blunt_points"] > 0:
        lines.append(
            f"- Blunt: {assessment['blunt_points']:.0f} pts × {COST_MULTIPLIERS['blunt']} "
            f"= {assessment['blunt_cost']} credits"
        )
    for dtype in DAMAGE_TYPES:
        info = assessment["non_limb"][dtype]
        if info["value"] > 0:
            lines.append(
                f"- {dtype.title()}: {info['value']:.0f} pts × {info['multiplier']} "
                f"= {info['cost']} credits"
            )
    return lines


def format_damage_sections(assessment):
    """Limb and other-damage sections shared by health check and doctor dialogs."""
    sections = []

    limb_lines = ["Limb Status:"]
    for limb in assessment["limb_details"]:
        limb_lines.append(
            f"- {limb['name']}: {limb['health']}% ({limb['status']})"
        )
    sections.append("\n".join(limb_lines))

    damage_lines = ["Other Damage:"]
    for dtype in DAMAGE_TYPES:
        info = assessment["non_limb"][dtype]
        damage_lines.append(
            f"- {dtype.title()}: {info['value']:.1f}% ({info['status']})"
        )
    sections.append("\n".join(damage_lines))

    return "\n\n".join(sections)


def build_treatment_cost_block(assessment, alcohol):
    """Cost totals and breakdown lines shared by the health check and doctor dialogs."""
    sober_cost = sober_up_cost(alcohol)
    total_cost = assessment["total_cost"] + sober_cost
    lines = format_cost_breakdown(assessment)
    if sober_cost > 0:
        lines.append(f"- Sober up: {sober_cost} credits")
    lines.append(f"Total: {total_cost} credits")
    return {"sober_cost": sober_cost, "total_cost": total_cost, "lines": lines}


def build_health_check_report(player_data):
    """Full health-check report text (scan results + recommendation + costs)."""
    assessment = assess_injuries(player_data)
    overall_health = assessment["overall_limb_health"]
    has_non_limb = bool(assessment["active_damage_types"])
    alcohol = player_data["alcohol_percent"]
    cost = build_treatment_cost_block(assessment, alcohol)

    health_report = "Health Check Results:\n\n"
    health_report += f"Overall Limb Health: {overall_health:.1f}%\n\n"
    health_report += format_damage_sections(assessment)

    if alcohol > 0:
        health_report += f"\n\nBlood Alcohol: {alcohol:.1f}%"
        if alcohol >= DOCTOR_SOBER_FLOOR:
            health_report += (
                f"\n• Intoxication is at or above {DOCTOR_SOBER_FLOOR}%. "
                f"Doctor treatment is required to sober up "
                f"({cost['sober_cost']} credits)."
            )
        else:
            health_report += (
                f"\n• Alcohol will metabolize over time "
                f"(about {ALCOHOL_DECAY_AMOUNT}% every {ALCOHOL_DECAY_SECONDS // 60} minutes)."
            )

    needs_attention = overall_health < 60 or has_non_limb or alcohol >= DOCTOR_SOBER_FLOOR
    health_report += "\n\nRecommendation: "
    if needs_attention:
        health_report += "Medical attention recommended."
    elif cost["total_cost"] > 0:
        health_report += "Minor injuries only. Treatment is optional."
    else:
        health_report += "No immediate medical attention required."

    if overall_health < 100 or has_non_limb:
        health_report += "\n\nDetailed Notes:"

        if assessment["critical_limbs"]:
            health_report += f"\n• Critical damage detected in {', '.join(assessment['critical_limbs'])}. "
            health_report += "Immediate treatment required."

        if assessment["injured_limbs"]:
            health_report += f"\n• Moderate trauma detected in {', '.join(assessment['injured_limbs'])}. "
            health_report += "Rest and treatment advised."

        if has_non_limb:
            health_report += (
                f"\n• Non-limb damage detected: {', '.join(assessment['active_damage_types'])}."
            )

        oxygen_damage = assessment["non_limb"]["oxygen"]["value"]
        if oxygen_damage > 0:
            if oxygen_damage >= DOCTOR_REQUIRED_FLOOR:
                health_report += (
                    f"\n• Oxygen damage is at {oxygen_damage:.0f}% "
                    f"(at or above {DOCTOR_REQUIRED_FLOOR}%). "
                    "You must be healed by the doctor to fully recover."
                )
            else:
                health_report += (
                    f"\n• Oxygen damage is at {oxygen_damage:.0f}% "
                    f"(below {DOCTOR_REQUIRED_FLOOR}%). "
                    "You can rest to restore yourself while life support is functional."
                )

        if overall_health < 75:
            health_report += "\n• Movement and performance significantly impaired."
        elif overall_health < 90:
            health_report += "\n• Some physical activities may be difficult."

    if cost["total_cost"] > 0:
        health_report += "\n\nEstimated Treatment Cost:\n" + "\n".join(cost["lines"])
        health_report += "\n(Talk to Doctor to receive treatment)"
    else:
        health_report += "\n\nNo treatment needed."

    return health_report


def build_doctor_exam_message(player_data):
    """Doctor dialog body + cost totals for treatment confirmation."""
    assessment = assess_injuries(player_data)
    alcohol = player_data["alcohol_percent"]
    cost = build_treatment_cost_block(assessment, alcohol)

    if cost["total_cost"] == 0:
        return {
            **cost,
            "message": "The doctor examines you. 'You're in perfect health! No treatment needed.'",
            "needs_treatment": False,
        }

    message = "The doctor examines you.\n\n"
    message += format_damage_sections(assessment)
    if alcohol > 0:
        message += f"\n\nBlood Alcohol: {alcohol:.1f}%"
    message += "\n\nTreatment Cost:\n" + "\n".join(cost["lines"])
    message += "\n\nWould you like to proceed with treatment?"
    return {
        **cost,
        "message": message,
        "needs_treatment": True,
    }


class MedBay(SpecialRoomBase):
    ROOM_TITLE = "MedBay"
    ROOM_HEADING = "Station Medical Bay"
    ROOM_DESCRIPTION = (
        "The medical bay is clean and orderly. Various medical equipment lines the walls, and a few "
        "examination beds are visible. The station's medical staff handle everything from routine "
        "checkups to emergency trauma care."
    )
    DOOR_KEY = MEDBAY_KEY
    STATION_ENTRIES = ({"label": "Enter MedBay Station", "mode": "medbay_station"},)
    CONTACT_POSTS = {"Doctor": DOOR_KEY, "Scientist": CHEMISTRY_KEY}

    def room_options(self):
        widgets = [button("Request Health Check", "room.health_check")]
        widgets += npc_contact_widgets(
            self.game,
            "Doctor",
            self.DOOR_KEY,
            talk_label="Talk to Doctor",
            talk_action="talk_to_doctor",
            absent_flavor="The doctor is currently away from MedBay.",
        )
        return widgets + self.back_to_station_menu()

    def mode_buttons(self, mode):
        if mode != "medbay_station" or not self.station_allowed(mode):
            return None
        remedies = f"Remedies in stock: {self.player_data['stores']['remedies']}."
        next_remedy = next_work_in(self.game, "Scientist", CHEMISTRY_KEY)
        if next_remedy is not None:
            remedies += f" Next one in {format_elapsed(next_remedy)}."
        return [
            text_line(remedies, style="italic"),
            *npc_contact_widgets(self.game, "Scientist", CHEMISTRY_KEY,
                                 absent_flavor="The scientist is away from the Chemistry Lab."),
            button("Heal Injuries", "room.heal_player"),
            button("Check Crew Vitals", "room.show_crew_vitals"),
            button("Back to Station Menu", "room.set_mode", mode="menu"),
        ]

    @room_action
    def health_check(self):
        self.game.alert("Medical Scan", build_health_check_report(self.player_data))

    @room_action
    def talk_to_doctor(self):
        if available_npc(self.game, "Doctor", self.DOOR_KEY) is None:
            return
        exam = build_doctor_exam_message(self.player_data)
        if not exam["needs_treatment"]:
            self.game.alert("Doctor", exam["message"])
            return

        self.game.ask(
            "Doctor",
            exam["message"],
            [
                (f"Yes ({exam['total_cost']} credits)", "doctor_treatment", {"quoted": exam["total_cost"]}),
                ("No", None, None),
            ],
        )

    @room_action(station="medbay_station")
    def heal_player(self):
        if assess_injuries(self.player_data)["total_cost"] == 0:
            self.game.alert("Medical Treatment", "You have nothing that needs treating.")
            return
        if not take_from_stores(self.player_data, "remedies"):
            self.game.alert("Medical Treatment", OUT_OF_REMEDIES)
            return
        original_health = self.player_data["limbs"].copy()
        original_damage = self.player_data["damage"].copy()
        heal_fully(self.player_data)

        healing_report = "Medical Treatment Results:\n\n"
        healing_report += "All limbs restored to full health and all burn, poison and oxygen damage cleared.\n\n"
        healing_report += "Previous Status:\n"

        injury_details = []
        for limb, health in original_health.items():
            limb_name = limb_label(limb)
            healing_report += f"- {limb_name}: {health}% → 100%\n"
            if health < 100:
                injury_details.append(f"{limb_name} ({health}% → 100%)")
        for damage_type, value in original_damage.items():
            healing_report += f"- {damage_type.title()}: {value:.0f}% → 0%\n"
            if value > 0:
                injury_details.append(f"{damage_type.title()} ({value:.0f}% → 0%)")

        self.game.alert(
            "Medical Treatment",
            healing_report,
            note=f"Received advanced medical treatment at MedBay Station. Healed: {', '.join(injury_details)}",
        )

    @room_action(station="medbay_station")
    def show_crew_vitals(self):
        self.game.open_panel("crew_vitals")


@choice_handler("doctor_treatment")
def pay_for_healing(game, quoted):
    """Charges what treatment costs now, which can differ from the quoted price: injuries can get worse, or oxygen
    damage recover, while the question is open."""
    player_data = game.player_data
    exam = build_doctor_exam_message(player_data)
    if not exam["needs_treatment"]:
        game.alert("Doctor", exam["message"])
        return
    total_cost, sober_cost = exam["total_cost"], exam["sober_cost"]
    if player_data["credits"] < total_cost:
        game.alert(
            "Doctor",
            "You don't have enough credits for treatment. Come back when you can afford it.",
        )
        return
    if not take_from_stores(player_data, "remedies"):
        game.alert("Doctor", OUT_OF_REMEDIES)
        return

    player_data["credits"] -= total_cost

    original_health = player_data["limbs"].copy()
    original_damage = player_data["damage"].copy()
    original_alcohol = player_data["alcohol_percent"]

    heal_fully(player_data)

    sobered = sober_cost > 0
    if sobered:
        player_data["alcohol_percent"] = 0
        player_data["damage_timers"]["alcohol_decay_acc"] = 0.0

    injured_limbs = [
        limb_label(limb) for limb, health in original_health.items() if health < 100
    ]
    injured_damage = [dtype.title() for dtype, value in original_damage.items() if value > 0]
    has_injuries = bool(injured_limbs) or bool(injured_damage)

    paid = f"{total_cost} credits" + (f" (quoted {quoted}; your condition changed)" if total_cost != quoted else "")
    message = f"You pay {paid}. The doctor treats you.\n\n"
    if has_injuries:
        message += "Healed:\n"
        if injured_limbs:
            message += f"- Blunt damage: {', '.join(injured_limbs)}\n"
        if injured_damage:
            message += f"- Other damage: {', '.join(injured_damage)}\n"
    if sobered:
        message += f"- Intoxication cleared (was {original_alcohol:.1f}%).\n"
    message += "\nYou feel much better now."
    game.alert("Treatment Complete", message)

    healed_parts = []
    if injured_limbs:
        healed_parts.append(f"Blunt Damage ({', '.join(injured_limbs)}) fully healed.")
    if injured_damage:
        healed_parts.append(f"Other Damage ({', '.join(injured_damage)}) fully healed.")
    if sobered:
        healed_parts.append(f"Sobered up from {original_alcohol:.1f}% alcohol.")
    game.add_note(f"Paid {paid} for medical treatment. {' '.join(healed_parts)}")


VITALS_DAMAGE_ICONS = {"burn": "🔥", "poison": "☣️", "oxygen": "💨"}


@register_panel("crew_vitals", "Crew Vitals Monitor")
def crew_vitals_panel(game, state):
    crew = []
    for crew_member in [game.player_data] + game.station_crew:
        status, status_color = crew_health_status(crew_member)
        limbs = crew_member.get("limbs", {})
        damage = crew_member.get("damage", {})
        crew.append({
            "name": crew_member.get("name", "N/A"),
            "job": crew_member.get("job", "N/A"),
            "is_player": crew_member is game.player_data,
            "can_treat": (not state.get("read_only") and crew_member is not game.player_data
                          and assess_injuries(crew_member)["total_cost"] > 0),
            "status": status,
            "status_color": status_color,
            "limbs": [
                {"name": limb_label(limb), "health": health, "color": health_band(health)[1]}
                for limb, health in limbs.items()
            ],
            "damage": [
                {
                    "icon": icon,
                    "name": dtype.title(),
                    "value": damage.get(dtype, 0),
                    "color": damage_band(damage.get(dtype, 0))[1],
                }
                for dtype, icon in VITALS_DAMAGE_ICONS.items()
            ],
        })
    return {"crew": crew, "details": bool(state.get("details"))}


@panel_action("crew_vitals")
def toggle_details(game, state, args):
    state["details"] = not state.get("details")


@panel_action("crew_vitals")
def treat(game, state, args):
    """Heal an injured crew member, who pays the treatment cost from their own credits. The monitor on a PDA
    only shows the crew: treating them takes MedBay."""
    patient = crew_named(game.station_crew, args["name"])
    if patient is None or state.get("read_only"):
        return
    cost = assess_injuries(patient)["total_cost"]
    if cost == 0:
        return
    if not take_from_stores(game.player_data, "remedies"):
        game.alert("Treatment", OUT_OF_REMEDIES)
        return
    paid = min(cost, patient["credits"])
    patient["credits"] -= paid
    game.player_data["credits"] += paid
    heal_fully(patient)

    name = patient.get("name", "The patient")
    note = f"Treated {name} for {paid} credits."
    message = f"You treat {name}. They pay you {paid} credits."
    duty = next((duty for duty in open_duties(game.player_data, ("treat",)) if duty["patient"] == patient["name"]),
                None)
    if duty is not None:
        finish_duty(game, duty, note, message)
        return
    game.alert("Treatment", message, note=note)
