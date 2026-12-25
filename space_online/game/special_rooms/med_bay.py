import math

from space_online.game.helper_methods.alcohol_helper import (
    ALCOHOL_DECAY_AMOUNT,
    ALCOHOL_DECAY_SECONDS,
    DOCTOR_SOBER_FLOOR,
    sober_up_cost,
)
from space_online.game.helper_methods.credits import can_afford, pay_credits, take_credits, take_credits_up_to
from space_online.game.helper_methods.crew_work import next_work_in
from space_online.game.helper_methods.errands import finish_duty, open_duties
from space_online.game.helper_methods.game_clock import format_elapsed
from space_online.game.helper_methods.health_bands import (
    DAMAGE_TYPES,
    average_limb_health,
    damage_band,
    heal_fully,
    health_band,
    limb_label,
)
from space_online.game.helper_methods.npc_movement import crew_named, everyone
from space_online.game.helper_methods.oxygen_helper import DOCTOR_REQUIRED_FLOOR
from space_online.game.helper_methods.station_status import crew_health_status
from space_online.game.helper_methods.stores import take_from_stores
from space_online.game.helper_methods.ui_panels import choice_handler, panel_action, register_panel
from space_online.game.maps.donut import CHEMISTRY_KEY, MEDBAY_KEY
from space_online.game.special_rooms.shared import (
    SpecialRoomBase,
    button,
    npc_contact_widgets,
    room_action,
    text_line,
)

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
        limb_details.append({"name": limb_name, "health": health, "status": status})
        if status == "Injured":
            injured_limbs.append(limb_name)
        elif status == "Critical":
            critical_limbs.append(limb_name)

    non_limb = {}
    for dtype in DAMAGE_TYPES:
        value = damage[dtype]
        non_limb[dtype] = {
            "value": value,
            "status": damage_band(value)[0],
            "multiplier": COST_MULTIPLIERS[dtype],
            "cost": math.ceil(value * COST_MULTIPLIERS[dtype]),
        }

    blunt_cost = math.ceil(blunt_points * COST_MULTIPLIERS["blunt"])
    total_cost = blunt_cost + sum(info["cost"] for info in non_limb.values())

    overall_limb_health = average_limb_health(player_data)

    active_damage_types = [
        dtype.title() for dtype in DAMAGE_TYPES if non_limb[dtype]["value"] > 0
    ]

    return {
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
    sober_cost = sober_up_cost(alcohol)
    total_cost = assessment["total_cost"] + sober_cost
    lines = format_cost_breakdown(assessment)
    if sober_cost > 0:
        lines.append(f"- Sober up: {sober_cost} credits")
    lines.append(f"Total: {total_cost} credits")
    return {"sober_cost": sober_cost, "total_cost": total_cost, "lines": lines}


def _detail_notes(assessment):
    """What a health check has to say about each problem it found."""
    notes = []
    if assessment["critical_limbs"]:
        notes.append(f"Critical damage detected in {', '.join(assessment['critical_limbs'])}. "
                     "Immediate treatment required.")
    if assessment["injured_limbs"]:
        notes.append(f"Moderate trauma detected in {', '.join(assessment['injured_limbs'])}. "
                     "Rest and treatment advised.")
    if assessment["active_damage_types"]:
        notes.append(f"Non-limb damage detected: {', '.join(assessment['active_damage_types'])}.")

    oxygen_damage = assessment["non_limb"]["oxygen"]["value"]
    if oxygen_damage >= DOCTOR_REQUIRED_FLOOR:
        notes.append(f"Oxygen damage is at {oxygen_damage:.0f}% (at or above {DOCTOR_REQUIRED_FLOOR}%). "
                     "You must be healed by the doctor to fully recover.")
    elif oxygen_damage > 0:
        notes.append(f"Oxygen damage is at {oxygen_damage:.0f}% (below {DOCTOR_REQUIRED_FLOOR}%). "
                     "You can rest to restore yourself while life support is functional.")

    if assessment["overall_limb_health"] < 75:
        notes.append("Movement and performance significantly impaired.")
    elif assessment["overall_limb_health"] < 90:
        notes.append("Some physical activities may be difficult.")
    return notes


def _bulleted(heading, bullets):
    return "\n• ".join([heading, *bullets])


def build_health_check_report(player_data):
    assessment = assess_injuries(player_data)
    overall_health = assessment["overall_limb_health"]
    alcohol = player_data["alcohol_percent"]
    needs_sobering = alcohol >= DOCTOR_SOBER_FLOOR
    cost = build_treatment_cost_block(assessment, alcohol)

    sections = [
        "Health Check Results:",
        f"Overall Limb Health: {overall_health:.1f}%",
        format_damage_sections(assessment),
    ]

    if needs_sobering:
        sections.append(_bulleted(f"Blood Alcohol: {alcohol:.1f}%", [
            f"Intoxication is at or above {DOCTOR_SOBER_FLOOR}%. Doctor treatment is required to sober up "
            f"({cost['sober_cost']} credits)."]))
    elif alcohol > 0:
        sections.append(_bulleted(f"Blood Alcohol: {alcohol:.1f}%", [
            f"Alcohol will metabolize over time (about {ALCOHOL_DECAY_AMOUNT}% every "
            f"{ALCOHOL_DECAY_SECONDS // 60} minutes)."]))

    if overall_health < 60 or assessment["active_damage_types"] or needs_sobering:
        sections.append("Recommendation: Medical attention recommended.")
    elif cost["total_cost"] > 0:
        sections.append("Recommendation: Minor injuries only. Treatment is optional.")
    else:
        sections.append("Recommendation: No immediate medical attention required.")

    notes = _detail_notes(assessment)
    if notes:
        sections.append(_bulleted("Detailed Notes:", notes))

    if cost["total_cost"] > 0:
        sections.append("\n".join(["Estimated Treatment Cost:", *cost["lines"],
                                   "(Talk to Doctor to receive treatment)"]))
    else:
        sections.append("No treatment needed.")
    return "\n\n".join(sections)


def build_doctor_exam_message(player_data):
    """A total_cost of 0 is nothing to treat."""
    assessment = assess_injuries(player_data)
    alcohol = player_data["alcohol_percent"]
    cost = build_treatment_cost_block(assessment, alcohol)

    if cost["total_cost"] == 0:
        return {**cost, "message": "The doctor examines you. 'You're in perfect health! No treatment needed.'"}

    message = "The doctor examines you.\n\n"
    message += format_damage_sections(assessment)
    if alcohol > 0:
        message += f"\n\nBlood Alcohol: {alcohol:.1f}%"
    message += "\n\nTreatment Cost:\n" + "\n".join(cost["lines"])
    message += "\n\nWould you like to proceed with treatment?"
    return {**cost, "message": message}


def _treat(game, patient, title):
    """Heal patient fully with a remedy from the stores. Returns the (limbs, damage) they had, or None once it has
    said under title that there is no remedy."""
    if not take_from_stores(game.player_data, "remedies"):
        game.alert(title, OUT_OF_REMEDIES)
        return None
    before = patient["limbs"].copy(), patient["damage"].copy()
    heal_fully(patient)
    return before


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
        return widgets

    def station_buttons(self, mode):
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
        ]

    @room_action
    def health_check(self):
        self.game.alert("Medical Scan", build_health_check_report(self.player_data))

    @room_action(npc="Doctor")
    def talk_to_doctor(self):
        exam = build_doctor_exam_message(self.player_data)
        if exam["total_cost"] == 0:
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
        before = _treat(self.game, self.player_data, "Medical Treatment")
        if before is None:
            return
        limbs, damage = before
        changes = ([(limb_label(limb), f"{health}% → 100%", health < 100) for limb, health in limbs.items()]
                   + [(dtype.title(), f"{value:.0f}% → 0%", value > 0) for dtype, value in damage.items()])
        self.game.alert(
            "Medical Treatment",
            "Medical Treatment Results:\n\n"
            "All limbs restored to full health and all burn, poison and oxygen damage cleared.\n\n"
            "Previous Status:\n" + "".join(f"- {name}: {change}\n" for name, change, _ in changes),
            note="Received advanced medical treatment at MedBay Station. Healed: "
                 + ", ".join(f"{name} ({change})" for name, change, was_hurt in changes if was_hurt),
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
    total_cost = exam["total_cost"]
    if total_cost == 0:
        game.alert("Doctor", exam["message"])
        return
    if not can_afford(player_data, total_cost):
        game.alert(
            "Doctor",
            "You don't have enough credits for treatment. Come back when you can afford it.",
        )
        return
    before = _treat(game, player_data, "Doctor")
    if before is None:
        return
    limbs, damage = before
    take_credits(player_data, total_cost)

    injured_limbs = ", ".join(limb_label(limb) for limb, health in limbs.items() if health < 100)
    injured_damage = ", ".join(dtype.title() for dtype, value in damage.items() if value > 0)
    healed = [(f"- {kind} damage: {names}\n", f"{kind} Damage ({names}) fully healed.")
              for kind, names in (("Blunt", injured_limbs), ("Other", injured_damage)) if names]
    lines = (["Healed:\n"] if healed else []) + [line for line, _ in healed]
    sentences = [sentence for _, sentence in healed]
    if exam["sober_cost"] > 0:
        alcohol = player_data["alcohol_percent"]
        player_data["alcohol_percent"] = 0
        player_data["damage_timers"]["alcohol_decay_acc"] = 0.0
        lines.append(f"- Intoxication cleared (was {alcohol:.1f}%).\n")
        sentences.append(f"Sobered up from {alcohol:.1f}% alcohol.")

    paid = f"{total_cost} credits" + (f" (quoted {quoted}; your condition changed)" if total_cost != quoted else "")
    game.alert("Treatment Complete",
               f"You pay {paid}. The doctor treats you.\n\n{''.join(lines)}\nYou feel much better now.")
    game.add_note(f"Paid {paid} for medical treatment. {' '.join(sentences)}")


VITALS_DAMAGE_ICONS = {"burn": "🔥", "poison": "☣️", "oxygen": "💨"}


@register_panel("crew_vitals", "Crew Vitals Monitor")
def crew_vitals_panel(game, state):
    crew = []
    for crew_member in everyone(game.player_data):
        status, status_tone = crew_health_status(crew_member)
        damage = crew_member["damage"]
        crew.append({
            "name": crew_member["name"],
            "job": crew_member["job"],
            "is_player": crew_member is game.player_data,
            "can_treat": (not state.get("read_only") and crew_member is not game.player_data
                          and assess_injuries(crew_member)["total_cost"] > 0),
            "status": status,
            "status_tone": status_tone,
            "limbs": [
                {"name": limb_label(limb), "health": health, "tone": health_band(health)[1]}
                for limb, health in crew_member["limbs"].items()
            ],
            "damage": [
                {
                    "icon": icon,
                    "name": dtype.title(),
                    "value": damage[dtype],
                    "tone": damage_band(damage[dtype])[1],
                }
                for dtype, icon in VITALS_DAMAGE_ICONS.items()
            ],
        })
    details = bool(state.get("details"))
    return {"crew": crew, "details": details,
            "header_buttons": [{"label": "Hide Details" if details else "Show Details",
                                "action": "panel.toggle_details"}]}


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
    if cost == 0 or _treat(game, patient, "Treatment") is None:
        return
    paid = take_credits_up_to(patient, cost)
    pay_credits(game.player_data, paid)

    name = patient["name"]
    note = f"Treated {name} for {paid} credits."
    message = f"You treat {name}. They pay you {paid} credits."
    duty = next((duty for duty in open_duties(game.player_data, ("treat",)) if duty["patient"] == name), None)
    if duty is not None:
        finish_duty(game, duty, note, message)
        return
    game.alert("Treatment", message, note=note)
