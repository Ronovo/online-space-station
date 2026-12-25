"""The events each job brings its holder on the clock."""

import random

from space_online.game.character_methods.character_creation import REQUESTABLE_JOBS
from space_online.game.helper_methods.access_requests import new_access_request, pending_access_request
from space_online.game.helper_methods.artifacts import artifact_of, new_artifact
from space_online.game.helper_methods.bombs import RANGE_BOUNTY
from space_online.game.helper_methods.errands import (
    DUTY_EXPIRY_SECONDS,
    add_duty,
    duties_full,
    duty_by_id,
    finish_duty,
    open_duties,
)
from space_online.game.helper_methods.game_clock import get_elapsed_seconds
from space_online.game.helper_methods.health_bands import LIMBS, change_limb, limb_label
from space_online.game.helper_methods.jail import LAW_ABIDING_JOBS, PETTY_CRIMES, is_jailed, set_warrant
from space_online.game.helper_methods.npc_movement import able_holder, can_work, crew_named
from space_online.game.helper_methods.power_constants import FAULTABLE_SYSTEMS, SYSTEM_NAMES, fault_system
from space_online.game.helper_methods.random_events import event, run_event
from space_online.game.helper_methods.rounds import JOB_EVENT_INTERVAL_RANGE
from space_online.game.helper_methods.station_power import (
    apply_power_mode,
    power_up_blocked,
    set_system_level,
    switch_solar,
)
from space_online.game.helper_methods.ui_panels import panel_action
from space_online.game.helper_methods.window_stock import other_side
from space_online.game.helper_methods.wording import with_article
from space_online.game.maps.donut import (
    ATMOSPHERICS_KEY,
    BAR_KEY,
    BOTANY_KEY,
    BRIDGE_KEY,
    CHEMISTRY_KEY,
    DEPARTURES_KEY,
    ENGINEERING_KEY,
    KITCHEN_KEY,
    LOCKABLE_ROOM_KEYS,
    MEDBAY_KEY,
    RESEARCH_KEY,
    ROOMS,
    SECURITY_KEY,
)
from space_online.game.objects.botany_items import refresh_all_planters_growth, seconds_to_mature
from space_online.game.objects.food import PRODUCE
from space_online.game.objects.items import (
    ALL_ITEMS,
    GAS_TANK_ID,
    carried_or_held,
    get_item_definition,
    held_items,
    item_name,
    item_with_article,
)
from space_online.game.special_rooms.bar import BAR_COUNTER
from space_online.game.special_rooms.kitchen import KITCHEN_COUNTER
from space_online.game.special_rooms.research import ANALYSIS_REWARD, MAX_BENCH
from space_online.game.special_rooms.service_window import SIDES, window_partner

CROP_REQUEST_MIN_REWARD = 50
CROP_REQUEST_MAX_REWARD = 150
ERRAND_MIN_REWARD = 25
ERRAND_MAX_REWARD = 75
ITEM_REQUEST_MIN_REWARD = 60
ITEM_REQUEST_MAX_REWARD = 160
WINDOW_REQUEST_CHANCE = 0.3
WINDOW_REQUEST_MAX = 3
PATIENT_MIN_DAMAGE = 15
PATIENT_MAX_DAMAGE = 35
SOLAR_TRIP_COOLDOWN_SECONDS = 6 * 60

# (giver job, room key, item id) a crew member may ask the Scientist in Chemistry or the Miner for.
COMPOUND_REQUESTS = (
    ("Doctor", MEDBAY_KEY, "burn_salve"),
    ("Doctor", MEDBAY_KEY, "antitoxin"),
    ("Doctor", MEDBAY_KEY, "healing_gel"),
    ("Doctor", MEDBAY_KEY, "oxygen_tonic"),
    ("Bartender", BAR_KEY, "sober_up"),
    ("Botanist", BOTANY_KEY, "miracle_grow"),
)
SUPPLY_REQUESTS = (
    ("Doctor", MEDBAY_KEY, "medkit"),
    ("Engineer", ENGINEERING_KEY, "fire_extinguisher"),
    ("Engineer", ENGINEERING_KEY, "repair_tool"),
    ("Botanist", BOTANY_KEY, "watering_can"),
    ("Chef", KITCHEN_KEY, "emergency_rations"),
    ("Bartender", BAR_KEY, "snack"),
)
ORE_REQUESTS = (
    ("Engineer", ENGINEERING_KEY, "iron_ore"),
    ("Engineer", ENGINEERING_KEY, "copper_ore"),
    ("Scientist", CHEMISTRY_KEY, "iron_ore"),
    ("Doctor", MEDBAY_KEY, "quartz"),
)
GAS_REQUESTS = (
    ("Doctor", MEDBAY_KEY, GAS_TANK_ID, "Oxygen"),
    ("Engineer", ENGINEERING_KEY, GAS_TANK_ID, "Nitrogen"),
    ("Botanist", BOTANY_KEY, GAS_TANK_ID, "Carbon Dioxide"),
)

# A deliver duty with no item brings a random piece of produce.
STAFF_ASSISTANT_ERRANDS = (
    {"request": "The Botanist needs water for the planters.",
     "giver": "Botanist", "room": BOTANY_KEY, "kind": "help", "label": "water the planters"},
    {"request": "The Engineer needs a hand in Engineering.",
     "giver": "Engineer", "room": ENGINEERING_KEY, "kind": "help", "label": "sort spare parts"},
    {"request": "The Bartender needs an ingredient for a drink.",
     "giver": "Bartender", "room": BAR_KEY, "kind": "deliver"},
    {"request": "The Doctor needs someone to restock bandages.",
     "giver": "Doctor", "room": MEDBAY_KEY, "kind": "deliver", "item": "medkit"},
    {"request": "Security needs help filing paperwork.",
     "giver": "Security Guard", "room": SECURITY_KEY, "kind": "help", "label": "file paperwork"},
)

# {suspect} is filled with a crew member's name, and {room} with the room a lockdown would lock.
CAPTAIN_REQUESTS = {
    "life_support": "Engineering needs approval to divert power to life support.",
    "lockdown": "Security requests permission to lock down the {room}.",
    "power_saving": "Engineering requests permission to switch the station to Power Saving mode.",
    "warrant": "Security requests a warrant for {suspect} on suspicion of smuggling.",
}
# Department doors a sector lockdown can close. Departures stays open so the crew can always reach the shuttle.
LOCKDOWN_DOOR_KEYS = tuple(key for key in LOCKABLE_ROOM_KEYS
                           if key not in (BRIDGE_KEY, SECURITY_KEY, DEPARTURES_KEY))


def _duty_event(game, title, desc, effect):
    """An event that puts a duty on the board, so it doesn't come while the board is full."""
    return None if duties_full(game.player_data) else event(title, desc, effect)


def _room_errand(giver, room, kind, label, reward, item=None):
    """The fields of a deliver or help duty, with its summary."""
    room_name = ROOMS[room].name
    if kind == "deliver":
        summary = f"Bring {label} to the {giver} in the {room_name} ({reward} cr)"
    else:
        summary = f"Help the {giver} {label} in the {room_name} ({reward} cr)"
    return {"kind": kind, "giver": giver, "room": room, "item": item, "label": label, "reward": reward,
            "summary": summary}


def _random_produce():
    """(item_id, 'a tomato') for a random piece of food produce."""
    produce_id = random.choice(list(PRODUCE))
    return produce_id, with_article(PRODUCE[produce_id]["name"].lower())


def _available_crew(game):
    return [npc for npc in game.station_crew if can_work(npc)]


def _hop_event(game):
    if pending_access_request(game.player_data):
        return None
    candidates = [npc for npc in _available_crew(game) if npc["job"] != "Captain"]
    if not candidates:
        return None
    npc = random.choice(candidates)
    requested_job = random.choice([job for job in REQUESTABLE_JOBS if job != npc["job"]])
    requester = npc["name"]
    desc = (
        f"{requester} ({npc['job']}) has submitted an access request "
        f"to become {requested_job}. Review it at the HoP Access Control console."
    )

    def effect():
        game.player_data["access_request"] = new_access_request(requested_job, requester)
        game.add_note(
            f"Access request: {requester} requested assignment as {requested_job}."
        )

    return event("Access Request", desc, effect)


def _can_bring(player_data, item_id):
    """Whether the player carries item_id or has one in their Quarters locker."""
    return (carried_or_held(player_data, (item_id,)) is not None
            or any(item.get("id") == item_id for item in player_data["locker_inventory"]))


def _staff_assistant_event(game):
    player_data = game.player_data
    offered = [errand for errand in STAFF_ASSISTANT_ERRANDS if able_holder(game.station_crew, errand["giver"])
               and ("item" not in errand or _can_bring(player_data, errand["item"]))]
    if not offered:
        return None
    request = random.choice(offered)
    reward = random.randint(ERRAND_MIN_REWARD, ERRAND_MAX_REWARD)
    room_name = ROOMS[request["room"]].name
    if request["kind"] == "deliver":
        item = request.get("item")
        if item:
            label = item_with_article(get_item_definition(item))
        else:
            item, label = _random_produce()
        errand = _room_errand(request["giver"], request["room"], "deliver", label, reward, item)
        desc = f"{request['request']} Bring {label} to the {room_name} for {reward} credits."
    else:
        errand = _room_errand(request["giver"], request["room"], "help", request["label"], reward)
        desc = f"{request['request']} Report to the {room_name} for {reward} credits."

    def effect():
        add_duty(game.player_data, **errand)
        game.add_note(desc)

    return _duty_event(game, "Job Request", desc, effect)


def _engineer_event(game):
    power = game.player_data["station_power"]
    working = [key for key in FAULTABLE_SYSTEMS if key not in power["faults"] and power["system_levels"][key] > 0]
    elapsed = get_elapsed_seconds(game.player_data)
    tripped_at = power["solar_tripped_at"]
    solar = power["solar_charging"] and (tripped_at is None or elapsed - tripped_at >= SOLAR_TRIP_COOLDOWN_SECONDS)
    troubles = (["solar"] if solar else []) + (["fault"] if working else [])
    if not troubles:
        return None
    trouble = random.choice(troubles)
    if trouble == "solar":
        desc = (
            "The solar panels have shut down unexpectedly. "
            "They must be restarted from the Engineering Panel."
        )

        def effect():
            switch_solar(power, False)
            power["solar_tripped_at"] = elapsed
            game.add_note("Solar arrays went offline and need to be restarted.")

        return event("Solar Panels Offline", desc, effect)

    system_key = random.choice(working)
    name = SYSTEM_NAMES[system_key]
    desc = (
        f"A fault has shut down the {name}. Repair it from the Engineering Panel "
        "with Basic Tools or a Repair Tool."
    )

    def effect():
        fault_system(power, system_key)
        game.add_note(f"The {name} faulted and needs repairing.")

    return event("System Fault", desc, effect)


def _produce_on_hand(player_data):
    """{produce id: seconds until the player can have it} for the produce they carry or are growing."""
    elapsed = get_elapsed_seconds(player_data)
    waits = {}
    for planter in refresh_all_planters_growth(player_data, elapsed):
        if planter["occupied"] and not planter["dead"] and not planter["tended_by"] and planter["produces"] in PRODUCE:
            wait = seconds_to_mature(planter, elapsed)
            waits[planter["produces"]] = min(wait, waits.get(planter["produces"], wait))
    for item in player_data["inventory"] + held_items(player_data):
        if item.get("id") in PRODUCE:
            waits[item["id"]] = 0
    return waits


def _botanist_event(game):
    """The Bartender asks for produce the player has or is growing, with time to grow it."""
    waits = _produce_on_hand(game.player_data)
    if able_holder(game.station_crew, "Bartender") is None or not waits:
        return None
    produce_id = random.choice(sorted(waits))
    label = with_article(PRODUCE[produce_id]["name"].lower())
    reward = random.randint(CROP_REQUEST_MIN_REWARD, CROP_REQUEST_MAX_REWARD)
    desc = f"The Bartender needs {label} from the botany lab. Deliver it to the Bar for {reward} credits."

    def effect():
        add_duty(game.player_data, lasts=waits[produce_id] + DUTY_EXPIRY_SECONDS,
                 **_room_errand("Bartender", BAR_KEY, "deliver", label, reward, produce_id))
        game.add_note(f"Bartender requested {label} from botany for {reward} credits.")

    return _duty_event(game, "Crop Request", desc, effect)


def _window_request_event(game, side):
    """The crew member on the other side of the service window asks the player's side for an ingredient.

    It is a favour, not a duty: nothing is paid and it never runs out.
    """
    asking = other_side(side)
    job = SIDES[asking].job
    requests = game.player_data["service_window"]["requests"][asking]
    if requests or window_partner(game, side) is None:
        return None
    ingredient = random.choice(SIDES[asking].window_wants)
    name = item_name(ingredient)
    amount = random.randint(1, WINDOW_REQUEST_MAX)
    desc = (f"The {job} asks for {amount} {name} at the service window. "
            f"Put it on the window from the {SIDES[side].job} Station when you can.")

    def effect():
        requests[ingredient] = amount
        game.add_note(f"The {job} asked for {amount} {name} at the service window.")

    return event("Window Request", desc, effect)


def _order_event(game, counter, title):
    """A crew member orders something made at counter, served from its stock for the menu price."""
    patrons = _available_crew(game)
    if not patrons:
        return None
    patron = random.choice(patrons)["name"]
    item = random.choice(counter.made)
    price = ALL_ITEMS[item]["attributes"]["price"]
    label = with_article(item_name(item))
    desc = (f"{patron} orders {label}. {counter.make_verb} one and serve it from the "
            f"{counter.job} Station for {price} credits.")

    def effect():
        add_duty(game.player_data, kind="serve", room=counter.room, item=item, patron=patron, reward=price,
                 summary=f"Serve {label} to {patron} ({price} cr)")
        game.add_note(f"{patron} ordered {label} for {price} credits.")

    return _duty_event(game, title, desc, effect)


def _service_event(game, counter, side, title):
    """A Bartender's or Chef's job event: usually an order, sometimes a request through the service window."""
    if random.random() < WINDOW_REQUEST_CHANCE:
        request = _window_request_event(game, side)
        if request:
            return request
    return _order_event(game, counter, title)


def _bartender_event(game):
    return _service_event(game, BAR_COUNTER, "bar", "Drink Order")


def _chef_event(game):
    return _service_event(game, KITCHEN_COUNTER, "kitchen", "Food Order")


def _item_request_event(game, title, requests):
    """A crew member asks for one of requests ((giver job, room key, item id[, gas]), ...), delivered for a reward.
    A request with a gas wants the item, a Gas Tank, filled with that gas."""
    offered = [request for request in requests if able_holder(game.station_crew, request[0], request[1])]
    if not offered:
        return None
    giver, room, item, *gas = random.choice(offered)
    label = item_with_article(get_item_definition(item)) + (f" of {gas[0]}" if gas else "")
    reward = random.randint(ITEM_REQUEST_MIN_REWARD, ITEM_REQUEST_MAX_REWARD)
    room_name = ROOMS[room].name
    desc = f"The {giver} needs {label}. Deliver it to the {room_name} for {reward} credits."

    def effect():
        add_duty(game.player_data, **_room_errand(giver, room, "deliver", label, reward, item),
                 **({"gas": gas[0]} if gas else {}))
        game.add_note(f"The {giver} requested {label} for {reward} credits.")

    return _duty_event(game, title, desc, effect)


def _compound_request_event(game):
    return _item_request_event(game, "Compound Request", COMPOUND_REQUESTS)


def _miner_event(game):
    return _item_request_event(game, "Ore Request", ORE_REQUESTS)


def _gas_request_event(game):
    return _item_request_event(game, "Gas Request", GAS_REQUESTS)


def _bomb_test_event(game):
    """Central Command wants a blast of one size tested on the Atmospherics test range."""
    size = random.choice(list(RANGE_BOUNTY))
    reward = RANGE_BOUNTY[size]
    desc = (f"Central Command wants a {size} blast tested on the Atmospherics test range. Build a transfer valve "
            f"bomb that size and run it there for {reward} credits.")

    def effect():
        add_duty(game.player_data, kind="bomb_test", room=ATMOSPHERICS_KEY, size=size, reward=reward,
                 summary=f"Test a {size} bomb on the range ({reward} cr)")
        game.add_note(f"Central Command asked for a {size} bomb test for {reward} credits.")

    return _duty_event(game, "Bomb Test", desc, effect)


def _atmospherics_event(game):
    events = [built for built in (_gas_request_event(game), _bomb_test_event(game)) if built]
    return random.choice(events) if events else None


def _quartermaster_event(game):
    return _item_request_event(game, "Supply Request", SUPPLY_REQUESTS)


def _artifact_delivery_event(game):
    """Central Command sends an artifact up to be worked out, while there is room for it on the bench."""
    bench = game.player_data["research"]["bench"]
    if len(bench) >= MAX_BENCH:
        return None
    desc = ("Central Command has sent up an artifact it can't make sense of. It is on the bench in the Research "
            f"Lab. Work out what it is and what sets it off for {ANALYSIS_REWARD} credits.")

    def effect():
        artifact = new_artifact()
        duty = add_duty(game.player_data, kind="analyse", room=RESEARCH_KEY, reward=ANALYSIS_REWARD,
                        summary=f"Analyse an artifact on the bench ({ANALYSIS_REWARD} cr)")
        artifact_of(artifact)["duty"] = duty["id"]
        bench.append(artifact)
        game.add_note("Central Command sent an artifact to the Research Lab for analysis.")

    return _duty_event(game, "Artifact Delivery", desc, effect)


def _doctor_event(game):
    patients = _available_crew(game)
    if not patients:
        return None
    patient = random.choice(patients)
    name = patient["name"]
    limb = random.choice(LIMBS)
    damage = random.randint(PATIENT_MIN_DAMAGE, PATIENT_MAX_DAMAGE)
    desc = (
        f"{name} ({patient['job']}) hurt their {limb_label(limb).lower()} in an accident. "
        "Treat them from Crew Vitals at the MedBay Station."
    )

    def effect():
        change_limb(patient, limb, -damage)
        add_duty(game.player_data, kind="treat", room=MEDBAY_KEY, patient=name,
                 summary=f"Treat {name} from Crew Vitals")
        game.add_note(f"{name} was hurt and needs treatment.")

    return _duty_event(game, "Patient", desc, effect)


def _suspects(game):
    """Crew who could be up to no good: free to act, not in a law-abiding job, and not already wanted."""
    return [npc for npc in _available_crew(game) if npc["job"] not in LAW_ABIDING_JOBS and not npc["warrant"]]


def _security_event(game):
    """A Guard out in the hallways sees a crime and who did it."""
    if game.current_room() is not None:
        return None
    suspects = _suspects(game)
    if not suspects:
        desc = "You witness a crime! You do not catch who it is."

        def effect():
            game.add_note("Witnessed a crime; perpetrator unidentified.")

        return event("Witness a Crime", desc, effect)

    culprit = random.choice(suspects)
    name = culprit["name"]
    charge = random.choice(PETTY_CRIMES)
    desc = f"You witness a crime! {name} is involved. A warrant is out for {charge.lower()}."

    def effect():
        set_warrant(culprit, charge)
        game.add_note(f"Witnessed {name} committing {charge.lower()}. A warrant has been issued.")

    return event("Witness a Crime", desc, effect)


def _captain_event(game):
    """A department asks the Captain to approve something. It waits on the Duties board for Approve or Deny."""
    suspects = _suspects(game)
    power = game.player_data["station_power"]
    engineer = able_holder(game.station_crew, "Engineer") is not None
    unlocked = [key for key in LOCKDOWN_DOOR_KEYS if not game.ship_map[key]["locked"]]
    can_ask = {
        "life_support": engineer and power["system_levels"]["life_support"] < 10,
        "power_saving": engineer and power["power_mode"] != "low",
        "lockdown": able_holder(game.station_crew, "Security Guard") is not None and bool(unlocked),
        "warrant": bool(suspects),
    }
    already_open = {duty["request"] for duty in open_duties(game.player_data, ("command",))}
    requests = [key for key in CAPTAIN_REQUESTS if can_ask[key] and key not in already_open]
    if not requests:
        return None
    request = random.choice(requests)
    suspect = random.choice(suspects)["name"] if request == "warrant" else None
    door = random.choice(unlocked) if request == "lockdown" else None
    text = CAPTAIN_REQUESTS[request].format(suspect=suspect, room=ROOMS[door].name if door else None)
    desc = f"Command request: {text}"

    def effect():
        add_duty(game.player_data, kind="command", room=None, reward=0, summary=text.rstrip("."), request=request,
                 text=text,
                 suspect=suspect, door=door)
        game.add_note(desc)

    return _duty_event(game, "Command Request", desc, effect)


def _lock_down(game, door_key):
    door = game.ship_map[door_key]
    name = ROOMS[door_key].name
    if door["locked"]:
        return f"The {name} door is already locked."
    door["locked"] = True
    return f"The {name} door is now locked."


def _warrant_for(game, suspect):
    npc = crew_named(game.station_crew, suspect)
    if npc is None or npc["warrant"] or is_jailed(npc):
        return f"{suspect} is no longer a suspect."
    set_warrant(npc, "Suspected smuggling")
    return f"A warrant has been issued for {suspect}."


def _command_duty(game, args):
    """The Command Request duty args names, or None."""
    duty = duty_by_id(game.player_data, args.get("duty_id"))
    return duty if duty is not None and duty["kind"] == "command" else None


@panel_action("duties", "approve_request")
def approve_request(game, state, args):
    duty = _command_duty(game, args)
    if duty is not None:
        approve_command_request(game, duty)


@panel_action("duties", "deny_request")
def deny_request(game, state, args):
    duty = _command_duty(game, args)
    if duty is not None:
        deny_command_request(game, duty)


def approve_command_request(game, duty):
    """Do what a Command Request asked for, which takes it off the board as a duty done."""
    request, text = duty["request"], duty["text"]
    if request == "life_support":
        blocked = power_up_blocked(game.player_data["station_power"], "life_support")
        if blocked:
            result = blocked[1]
        else:
            set_system_level(game, "life_support", 10)
            result = "Life support is now at full power."
    elif request == "power_saving":
        changed = apply_power_mode(game, "low")
        result = "The station is now in Power Saving mode."
        if changed:
            result += f" {', '.join(changed)}."
    elif request == "lockdown":
        result = _lock_down(game, duty["door"])
    else:
        result = _warrant_for(game, duty["suspect"])
    finish_duty(game, duty, f"Approved: {text} {result}", f"Approved. {result}", title="Command Request")


def deny_command_request(game, duty):
    """Turn a Command Request down, which takes it off the board as a duty done."""
    text = duty["text"]
    finish_duty(game, duty, f"Denied: {text}", f"Denied. {text}", title="Command Request")


LAB_EVENT_BUILDERS = {
    CHEMISTRY_KEY: _compound_request_event,
    RESEARCH_KEY: _artifact_delivery_event,
    ATMOSPHERICS_KEY: _atmospherics_event,
}


def _scientist_event(game):
    """The event of the lab the player is posted to this shift."""
    return LAB_EVENT_BUILDERS[game.player_data["post_key"]](game)


JOB_EVENT_BUILDERS = {
    "Head of Personnel": _hop_event,
    "Staff Assistant": _staff_assistant_event,
    "Engineer": _engineer_event,
    "Botanist": _botanist_event,
    "Bartender": _bartender_event,
    "Chef": _chef_event,
    "Scientist": _scientist_event,
    "Miner": _miner_event,
    "Quartermaster": _quartermaster_event,
    "Doctor": _doctor_event,
    "Security Guard": _security_event,
    "Captain": _captain_event,
}


def build_job_event(game):
    """The next event for the player's current job, or None when it has nothing for them right now."""
    return JOB_EVENT_BUILDERS[game.player_data["job"]](game)


def tick_job_events(game):
    """Bring the player's job its next event when one is due. A fight, a jail cell, or the shuttle at the dock or
    in flight, puts it off until the next one is due."""
    player_data = game.player_data
    round_ = player_data["round"]
    elapsed = get_elapsed_seconds(player_data)
    if elapsed < round_["next_job_event_at"]:
        return
    round_["next_job_event_at"] = elapsed + random.randint(*JOB_EVENT_INTERVAL_RANGE)
    leaving = round_["shuttle"]["state"] in ("docked", "transit")
    held_up = player_data["fight"] or is_jailed(player_data) or leaving
    job_event = None if held_up else build_job_event(game)
    if job_event is not None:
        run_event(game, job_event)
