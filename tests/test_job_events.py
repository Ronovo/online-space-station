import pytest

from helpers import (
    at,
    crew,
    ctx,
    drain,
    duty,
    fix_random,
    give,
    give_duty,
    happen,
    hurt_badly,
    in_room,
    job_event,
    new_game,
    notes,
    prefer,
    recorder,
    said,
)
from space_online.game.character_methods.character_creation import REQUESTABLE_JOBS
from space_online.game.helper_methods import job_events
from space_online.game.helper_methods.errands import DUTY_EXPIRY_SECONDS, MAX_OPEN_DUTIES, tick_duty_expiry
from space_online.game.helper_methods.hazards import HAZARD_ROOM_KEYS, set_hazard
from space_online.game.helper_methods.game_clock import get_elapsed_seconds
from space_online.game.helper_methods.jail import (
    LAW_ABIDING_JOBS,
    PETTY_CRIMES,
    arrest_member,
    release_member,
    set_warrant,
)
from space_online.game.helper_methods.job_events import (
    LOCKDOWN_DOOR_KEYS,
    SOLAR_TRIP_COOLDOWN_SECONDS,
    build_job_event,
)
from space_online.game.helper_methods.power_constants import FAULTABLE_SYSTEMS, fault_system
from space_online.game.helper_methods.station_power import POWER_MODE_LEVELS
from space_online.game.helper_methods.rounds import JOB_EVENT_INTERVAL_RANGE
from space_online.game.maps.donut import BAR_KEY, BOTANY_KEY, BRIDGE_KEY, MEDBAY_KEY, ROOMS
from space_online.game.objects.botany_items import GROWTH_CLASS_SECONDS, GROWTH_STAGES, planted_from_seed
from space_online.game.objects.items import get_item_definition


def jail_crew(game, sparing=()):
    """Jail every crew member whose job is not in sparing, and free the rest."""
    for npc in game.station_crew:
        npc["in_jail"] = npc["job"] not in sparing


def giver(job):
    """A pick that chooses the Staff Assistant errand offered by job, and the first of anything else."""
    return lambda options: next((o for o in options if isinstance(o, dict) and o.get("giver") == job), options[0])


def test_a_staff_assistant_is_sent_to_help_out(monkeypatch):
    game = new_game()
    message = happen(monkeypatch, game, "Job Request")
    assert message == "The Botanist needs water for the planters. Report to the Botany Lab for 75 credits."
    assert duty(game) == {
        "kind": "help", "giver": "Botanist", "room": BOTANY_KEY, "item": None, "label": "water the planters",
        "reward": 75, "summary": "Help the Botanist water the planters in the Botany Lab (75 cr)"}
    assert notes(game) == [message]


@pytest.mark.parametrize("job, item, label, room", [
    ("Doctor", "medkit", "a medkit", "MedBay"),
    ("Bartender", "tomato", "a tomato", "Bar"),
])
def test_a_staff_assistant_is_sent_to_deliver_something(monkeypatch, job, item, label, room):
    game = new_game()
    message = happen(monkeypatch, game, "Job Request", pick=giver(job))
    assert message.endswith(f"Bring {label} to the {room} for 75 credits.")
    errand = duty(game)
    assert (errand["kind"], errand["giver"], errand["item"], errand["label"]) == ("deliver", job, item, label)
    assert errand["summary"] == f"Bring {label} to the {job} in the {room} (75 cr)"


def test_errand_rewards_come_from_their_range(monkeypatch):
    game = new_game()
    randint = recorder(lambda low, high: low)
    happen(monkeypatch, game, "Job Request", randint=randint)
    assert (randint.offered[-1], duty(game)["reward"]) == ((25, 75), 25)


def test_errands_only_come_from_crew_who_are_aboard():
    game = new_game()
    game.player_data["station_crew"] = [npc for npc in game.station_crew if npc["job"] == "Staff Assistant"]
    assert build_job_event(game) is None


@pytest.mark.parametrize("department, job", [
    ("Civilian", "Staff Assistant"), ("Civilian", "Botanist"), ("Civilian", "Bartender"), ("Medical", "Doctor"),
    ("Administration", "Captain"),
])
def test_no_new_duty_while_the_board_is_full(monkeypatch, department, job):
    game = new_game(department, job)
    give(game, "tomato")
    for _ in range(MAX_OPEN_DUTIES - 1):
        give_duty(game, kind="help", room=BAR_KEY, summary="Busy")
    assert job_event(monkeypatch, game, roll=0.99) is not None
    give_duty(game, kind="help", room=BAR_KEY, summary="Busy")
    assert job_event(monkeypatch, game, roll=0.99) is None


@pytest.mark.parametrize("department, job", [
    ("Civilian", "Staff Assistant"), ("Civilian", "Botanist"), ("Supply", "Miner"), ("Administration", "Captain"),
])
def test_crew_who_are_locked_up_send_no_duties(department, job):
    game = give(new_game(department, job), "tomato")
    assert build_job_event(game) is not None
    jail_crew(game)
    assert build_job_event(game) is None


def test_a_giver_too_hurt_to_work_sends_no_duty():
    game = botanist_holding("tomato")
    hurt_badly(crew(game, "Bartender"))
    assert build_job_event(game) is None


def test_a_job_brings_its_next_event_on_the_clock_and_not_in_a_fight(monkeypatch):
    game = new_game()
    fix_random(monkeypatch, job_events, randint=lambda low, high: low)
    round_ = game.player_data["round"]
    round_["next_job_event_at"] = 100
    game.player_data["game_clock"]["elapsed_seconds"] = 99
    job_events.tick_job_events(game)
    assert game.player_data["duties"] == []
    game.player_data["game_clock"]["elapsed_seconds"] = 100
    job_events.tick_job_events(game)
    assert len(game.player_data["duties"]) == 1
    assert round_["next_job_event_at"] == 100 + JOB_EVENT_INTERVAL_RANGE[0]
    game.player_data.update(fight={"kind": "monster"})
    game.player_data["game_clock"]["elapsed_seconds"] = 1000
    job_events.tick_job_events(game)
    assert (len(game.player_data["duties"]), round_["next_job_event_at"]) == (1, 1000 + JOB_EVENT_INTERVAL_RANGE[0])


def test_a_jailed_player_gets_no_job_event_until_the_next_one_is_due(monkeypatch):
    game = new_game()
    fix_random(monkeypatch, job_events, randint=lambda low, high: low)
    round_ = game.player_data["round"]
    arrest_member(game.player_data, game=game)
    at(game, round_["next_job_event_at"], job_events.tick_job_events)
    waited = round_["next_job_event_at"]
    assert (game.player_data["duties"], waited) == ([], get_elapsed_seconds(game.player_data)
                                                    + JOB_EVENT_INTERVAL_RANGE[0])
    release_member(game.player_data, game=game)
    at(game, waited, job_events.tick_job_events)
    assert len(game.player_data["duties"]) == 1


def test_an_engineer_finds_a_system_faulted(monkeypatch):
    game = new_game("Engineering", "Engineer")
    message = happen(monkeypatch, game, "System Fault", pick=prefer("fault"))
    assert message == ("A fault has shut down the Hallway Lighting. Repair it from the Engineering Panel "
                       "with Basic Tools or a Repair Tool.")
    power = game.player_data["station_power"]
    assert (power["faults"], power["system_levels"]["hallway_lighting"]) == (["hallway_lighting"], 0)
    assert notes(game) == ["The Hallway Lighting faulted and needs repairing."]


def fault_everything(game):
    for key in FAULTABLE_SYSTEMS:
        fault_system(game.player_data["station_power"], key)


def test_a_system_switched_off_does_not_fault(monkeypatch):
    game = new_game("Engineering", "Engineer")
    game.player_data["station_power"]["system_levels"]["hallway_lighting"] = 0
    pick = recorder(prefer("fault"))
    happen(monkeypatch, game, "System Fault", pick=pick)
    assert pick.offered[-1] == ["security_systems", "communication_array"]


def test_with_every_system_faulted_only_the_solar_array_fails(monkeypatch):
    game = new_game("Engineering", "Engineer")
    fault_everything(game)
    game.player_data["station_power"]["solar_charging"] = True
    happen(monkeypatch, game, "Solar Panels Offline", pick=prefer("fault"))


def test_solar_panels_already_down_are_not_reported_down_again(monkeypatch):
    game = new_game("Engineering", "Engineer")
    game.player_data["station_power"]["solar_charging"] = False
    happen(monkeypatch, game, "System Fault")


def test_an_engineer_with_nothing_left_to_go_wrong_gets_no_event():
    game = new_game("Engineering", "Engineer")
    fault_everything(game)
    game.player_data["station_power"]["solar_charging"] = False
    for key in HAZARD_ROOM_KEYS:
        set_hazard(game.player_data, key, "fire")
    assert build_job_event(game) is None


def botanist_holding(*produce):
    return give(new_game("Civilian", "Botanist"), *produce)


@pytest.mark.parametrize("pick, produce, wanted", [(lambda o: o[0], "apple", "an apple"),
                                                   (lambda o: o[-1], "tomato", "a tomato")])
def test_the_botanist_gets_a_crop_request(monkeypatch, pick, produce, wanted):
    game = botanist_holding("tomato", "apple")
    assert happen(monkeypatch, game, "Crop Request", pick=pick) == (
        f"The Bartender needs {wanted} from the botany lab. Deliver it to the Bar for 150 credits.")
    assert duty(game) == {
        "kind": "deliver", "giver": "Bartender", "room": BAR_KEY, "item": produce, "label": wanted, "reward": 150,
        "summary": f"Bring {wanted} to the Bartender in the Bar (150 cr)"}
    assert notes(game) == [f"Bartender requested {wanted} from botany for 150 credits."]


def test_crop_request_rewards_come_from_their_range(monkeypatch):
    game = botanist_holding("tomato")
    randint = recorder(lambda low, high: low)
    happen(monkeypatch, game, "Crop Request", randint=randint)
    assert (randint.offered[-1], duty(game)["reward"]) == ((50, 150), 50)


def test_the_botanist_gets_no_crop_request_with_no_bartender():
    game = botanist_holding("tomato")
    assert build_job_event(game) is not None
    assert build_job_event(without(game, "Bartender")) is None


def test_the_bartender_gets_a_drink_order(monkeypatch):
    game = new_game("Civilian", "Bartender")
    patron = game.station_crew[0]["name"]
    message = happen(monkeypatch, game, "Drink Order", roll=0.99)
    assert message == f"{patron} orders a Screwdriver. Mix one and serve it from the Bartender Station for 25 credits."
    assert duty(game) == {"kind": "serve", "room": BAR_KEY, "item": "drink_screwdriver", "patron": patron,
                          "reward": 25, "summary": f"Serve a Screwdriver to {patron} (25 cr)"}
    assert notes(game) == [f"{patron} ordered a Screwdriver for 25 credits."]


def test_the_doctor_gets_a_patient(monkeypatch):
    game = new_game("Medical", "Doctor")
    patient = game.station_crew[0]
    message = happen(monkeypatch, game, "Patient")
    assert message == (f"{patient['name']} ({patient['job']}) hurt their head in an accident. "
                       "Treat them from Crew Vitals at the MedBay Station.")
    assert patient["limbs"]["head"] == 100 - 35
    assert duty(game) == {"kind": "treat", "room": MEDBAY_KEY, "patient": patient["name"],
                          "summary": f"Treat {patient['name']} from Crew Vitals"}
    assert notes(game) == [f"{patient['name']} was hurt and needs treatment."]


@pytest.mark.parametrize("department, job", [("Medical", "Doctor"), ("Civilian", "Bartender")])
def test_no_patients_or_patrons_when_the_whole_crew_is_jailed(department, job):
    game = new_game(department, job)
    jail_crew(game)
    assert build_job_event(game) is None


def test_a_guard_in_the_hallways_witnesses_a_crime_by_anyone_who_could_do_it(monkeypatch):
    game = new_game("Security", "Security Guard")
    game.player_data["location"] = {"x": 2, "y": 5}
    captain = crew(game, "Captain")
    culprit = next(npc for npc in game.station_crew if npc["job"] not in LAW_ABIDING_JOBS)
    charge = PETTY_CRIMES[0]
    assert happen(monkeypatch, game, "Witness a Crime") == (
        f"You witness a crime! {culprit['name']} is involved. A warrant is out for {charge.lower()}.")
    assert (culprit["warrant"], culprit["warrant_reason"], captain["warrant"]) == (True, charge, False)
    assert notes(game) == [f"Witnessed {culprit['name']} committing {charge.lower()}. A warrant has been issued."]
    for npc in game.station_crew:
        if npc["job"] not in LAW_ABIDING_JOBS:
            set_warrant(npc, charge)
    assert happen(monkeypatch, game, "Witness a Crime") == "You witness a crime! You do not catch who it is."
    assert notes(game)[-1] == "Witnessed a crime; perpetrator unidentified."


def test_a_guard_inside_a_room_witnesses_nothing():
    assert build_job_event(in_room(BAR_KEY, "Security", "Security Guard")) is None


def command_request(monkeypatch, game, request, pick=None):
    """Make a Command Request of the given kind come in. Returns its log line and the duty it put on the board."""
    message = happen(monkeypatch, game, "Command Request", pick=pick or prefer(request))
    return message, game.player_data["duties"][-1]


def answer(game, duty, approve=True):
    game.open_panel("duties")
    game.perform("panel.approve_request" if approve else "panel.deny_request", {"duty_id": duty["id"]})


def test_a_command_request_waits_on_the_duties_board_with_no_pop_up(monkeypatch):
    game = new_game("Administration", "Captain")
    game.player_data["station_power"]["system_levels"]["life_support"] = 4
    _, request = command_request(monkeypatch, game, "life_support")
    assert game.view()["choice"] is None
    game.open_panel("duties")
    shown = ctx(game)["duties"]
    assert [(entry["summary"], entry["answer"]) for entry in shown] == [
        ("Engineering needs approval to divert power to life support", True)]
    for action in ("approve_request", "deny_request"):
        game.perform(f"panel.{action}", {"duty_id": "not-a-duty"})
    assert game.player_data["duties"] == [request]


def test_approving_a_command_request_to_power_life_support(monkeypatch):
    game = new_game("Administration", "Captain")
    game.player_data["station_power"]["system_levels"]["life_support"] = 4
    message, request = command_request(monkeypatch, game, "life_support")
    assert message == "Command request: Engineering needs approval to divert power to life support."
    answer(game, request)
    assert game.player_data["station_power"]["system_levels"]["life_support"] == 10
    assert drain(game)[-1]["message"] == "Approved. Life support is now at full power."
    assert notes(game)[-1] == ("Approved: Engineering needs approval to divert power to life support. "
                               "Life support is now at full power.")
    assert (game.player_data["duties"], game.player_data["round"]["duties_done"]) == ([], 1)


def test_approving_life_support_on_a_dead_battery_powers_nothing(monkeypatch):
    game = new_game("Administration", "Captain")
    power = game.player_data["station_power"]
    power["battery_level"] = 0
    power["system_levels"]["life_support"] = 0
    _, request = command_request(monkeypatch, game, "life_support")
    answer(game, request)
    assert power["system_levels"]["life_support"] == 0
    assert said(drain(game), "Command Request") == [
        "Approved. The battery is dead. Life support can't run until it has some charge."]
    assert game.player_data["duties"] == []


def test_denying_a_command_request_changes_nothing(monkeypatch):
    game = new_game("Administration", "Captain")
    _, request = command_request(monkeypatch, game, "power_saving")
    answer(game, request, approve=False)
    assert game.player_data["station_power"]["power_mode"] == "balanced"
    assert notes(game)[-1] == "Denied: Engineering requests permission to switch the station to Power Saving mode."
    assert said(drain(game), "Command Request") == [
        "Denied. Engineering requests permission to switch the station to Power Saving mode."]
    assert (game.player_data["duties"], game.player_data["round"]["duties_done"]) == ([], 1)


def test_approving_power_saving_says_what_it_changed(monkeypatch):
    game = new_game("Administration", "Captain")
    game.player_data["station_power"]["system_levels"].update(life_support=0, security_systems=5)
    _, request = command_request(monkeypatch, game, "power_saving")
    answer(game, request)
    power = game.player_data["station_power"]
    assert (power["power_mode"], power["system_levels"]) == ("low", POWER_MODE_LEVELS["low"])
    changes = "Life Support 0 to 7, Hallway Lighting 6 to 3, Communication Array 5 to 2."
    assert said(drain(game), "Command Request") == [f"Approved. The station is now in Power Saving mode. {changes}"]
    assert notes(game)[-1].endswith(f"The station is now in Power Saving mode. {changes}")


def test_approving_power_saving_with_the_levels_already_set_to_it_lists_no_change(monkeypatch):
    game = new_game("Administration", "Captain")
    game.player_data["station_power"]["system_levels"].update(POWER_MODE_LEVELS["low"])
    _, request = command_request(monkeypatch, game, "power_saving")
    answer(game, request)
    assert said(drain(game), "Command Request") == ["Approved. The station is now in Power Saving mode."]


def test_a_lockdown_request_names_its_room_and_approving_locks_that_room(monkeypatch):
    game = new_game("Administration", "Captain")
    for key in LOCKDOWN_DOOR_KEYS[1:]:
        game.ship_map[key]["locked"] = True
    message, request = command_request(monkeypatch, game, "lockdown")
    assert message == "Command request: Security requests permission to lock down the MedBay."
    answer(game, request)
    assert game.ship_map[MEDBAY_KEY]["locked"] and not game.ship_map[BRIDGE_KEY]["locked"]
    assert drain(game)[-1]["message"] == "Approved. The MedBay door is now locked."


def test_a_lockdown_of_a_door_locked_since_says_so_and_locks_nothing_else(monkeypatch):
    game = new_game("Administration", "Captain")
    _, request = command_request(monkeypatch, game, "lockdown")
    room = request["door"]
    game.ship_map[room]["locked"] = True
    unlocked = [key for key in LOCKDOWN_DOOR_KEYS if not game.ship_map[key]["locked"]]
    answer(game, request)
    assert drain(game)[-1]["message"] == f"Approved. The {ROOMS[room].name} door is already locked."
    assert unlocked == [key for key in LOCKDOWN_DOOR_KEYS if not game.ship_map[key]["locked"]]


def test_approving_a_warrant_request(monkeypatch):
    game = new_game("Administration", "Captain")
    suspect = next(npc for npc in game.station_crew if npc["job"] not in LAW_ABIDING_JOBS)
    message, request = command_request(monkeypatch, game, "warrant")
    assert message == f"Command request: Security requests a warrant for {suspect['name']} on suspicion of smuggling."
    answer(game, request)
    assert (suspect["warrant"], suspect["warrant_reason"]) == (True, "Suspected smuggling")
    assert drain(game)[-1]["message"] == f"Approved. A warrant has been issued for {suspect['name']}."


def test_a_warrant_for_someone_wanted_since_or_gone_is_not_issued(monkeypatch):
    game = new_game("Administration", "Captain")
    _, first = command_request(monkeypatch, game, "warrant")
    suspect = next(npc for npc in game.station_crew if npc["name"] == first["suspect"])
    set_warrant(suspect, "Brawling")
    answer(game, first)
    lines = drain(game)
    _, second = command_request(monkeypatch, game, "warrant",
                                pick=lambda options: "warrant" if "warrant" in options else options[-1])
    gone = next(npc for npc in game.station_crew if npc["name"] == second["suspect"])
    game.station_crew.remove(gone)
    answer(game, second)
    lines += drain(game)
    assert suspect["warrant_reason"] == "Brawling"
    assert said(lines, "Command Request") == [
        f"Approved. {suspect['name']} is no longer a suspect.", f"Approved. {gone['name']} is no longer a suspect."]


def test_a_command_request_already_on_the_board_is_not_asked_again_until_it_is_answered(monkeypatch):
    game = new_game("Administration", "Captain")
    _, first = command_request(monkeypatch, game, "power_saving")
    pick = recorder()
    _, second = command_request(monkeypatch, game, "lockdown", pick=pick)
    assert "power_saving" not in pick.offered[0] and second["request"] != "power_saving"
    answer(game, first, approve=False)
    answer(game, second, approve=False)
    drain(game)
    pick = recorder()
    command_request(monkeypatch, game, "lockdown", pick=pick)
    assert "power_saving" in pick.offered[0]


def test_a_missed_command_request_ends_in_one_period(monkeypatch):
    game = new_game("Administration", "Captain")
    _, request = command_request(monkeypatch, game, "power_saving")
    game.player_data["game_clock"]["elapsed_seconds"] = request["expires_at"]
    tick_duty_expiry(game)
    assert drain(game)[-1]["message"] == ("You ran out of time: Engineering requests permission to switch the station "
                                          "to Power Saving mode.")
    assert (game.player_data["duties"], game.player_data["round"]["duties_missed"]) == ([], 1)


def test_no_warrant_request_without_a_suspect(monkeypatch):
    game = new_game("Administration", "Captain")
    jail_crew(game, sparing=LAW_ABIDING_JOBS)
    pick = recorder()
    happen(monkeypatch, game, "Command Request", pick=pick)
    assert pick.offered[0] == ["lockdown"]


def test_the_hop_gets_an_access_request_from_the_crew(monkeypatch):
    game = new_game("Administration", "Head of Personnel")
    requester = next(npc for npc in game.station_crew if npc["job"] != "Captain")
    message = happen(monkeypatch, game, "Access Request")
    assert message.startswith(f"{requester['name']} ({requester['job']}) has submitted an access request to become ")
    assert game.player_data["access_request"]["requester_name"] == requester["name"]


def test_the_captain_never_asks_the_hop_for_another_job(monkeypatch):
    game = new_game("Administration", "Head of Personnel")
    pick = recorder()
    happen(monkeypatch, game, "Access Request", pick=pick)
    assert all(npc["job"] != "Captain" for npc in pick.offered[0])
    assert any(npc["job"] == "Captain" for npc in game.station_crew)


def test_the_hop_gets_no_new_request_while_one_waits_or_nobody_is_free():
    game = new_game("Administration", "Head of Personnel")
    game.player_data["access_request"] = {"requested_job": "Doctor", "requester_name": "Someone"}
    assert build_job_event(game) is None
    del game.player_data["access_request"]
    jail_crew(game)
    assert build_job_event(game) is None


def test_nobody_asks_the_hop_for_the_job_they_already_hold(monkeypatch):
    game = new_game("Administration", "Head of Personnel")
    pick = recorder()
    happen(monkeypatch, game, "Access Request", pick=pick)
    requester, jobs = pick.offered[0][0], pick.offered[1]
    assert requester["job"] not in jobs and len(jobs) == len(REQUESTABLE_JOBS) - 1


def errands_offered(monkeypatch, game):
    pick = recorder()
    happen(monkeypatch, game, "Job Request", pick=pick)
    return [errand.get("item") for errand in pick.offered[0]]


def test_the_doctor_only_asks_a_staff_assistant_for_a_medkit_they_have(monkeypatch):
    game = new_game()
    locker = game.player_data["locker_inventory"]
    assert "medkit" in errands_offered(monkeypatch, game)
    game.player_data["locker_inventory"] = [item for item in locker if item.get("id") != "medkit"]
    assert "medkit" not in errands_offered(monkeypatch, game)
    give(game, "medkit")
    assert "medkit" in errands_offered(monkeypatch, game)


@pytest.mark.parametrize("state, comes", [("idle", True), ("called", True), ("docked", False), ("transit", False)])
def test_no_job_event_once_the_shuttle_has_docked(monkeypatch, state, comes):
    game = new_game()
    fix_random(monkeypatch, job_events, randint=lambda low, high: low)
    round_ = game.player_data["round"]
    round_["shuttle"]["state"] = state
    round_["next_job_event_at"] = 0
    job_events.tick_job_events(game)
    assert (bool(game.player_data["duties"]), round_["next_job_event_at"]) == (comes, JOB_EVENT_INTERVAL_RANGE[0])


def captain_requests(monkeypatch, game):
    """The Command Requests the Captain could be sent right now."""
    pick = recorder()
    fix_random(monkeypatch, job_events, pick=pick, randint=lambda low, high: low)
    event = build_job_event(game)
    return pick.offered[0] if event else []


def without(game, job):
    game.player_data["station_crew"] = [npc for npc in game.station_crew if npc["job"] != job]
    return game


def test_life_support_is_only_asked_for_when_it_is_low_and_an_engineer_is_aboard(monkeypatch):
    game = new_game("Administration", "Captain")
    assert "life_support" not in captain_requests(monkeypatch, game)
    game.player_data["station_power"]["system_levels"]["life_support"] = 4
    assert "life_support" in captain_requests(monkeypatch, game)
    assert "life_support" not in captain_requests(monkeypatch, without(game, "Engineer"))


def test_power_saving_is_only_asked_for_once_and_with_an_engineer_aboard(monkeypatch):
    game = new_game("Administration", "Captain")
    assert "power_saving" in captain_requests(monkeypatch, game)
    game.player_data["station_power"]["power_mode"] = "low"
    assert "power_saving" not in captain_requests(monkeypatch, game)
    game.player_data["station_power"]["power_mode"] = "balanced"
    assert "power_saving" not in captain_requests(monkeypatch, without(game, "Engineer"))


def test_a_lockdown_is_only_asked_for_with_a_door_left_to_lock_and_a_guard_aboard(monkeypatch):
    game = new_game("Administration", "Captain")
    assert "lockdown" in captain_requests(monkeypatch, game)
    for key in LOCKDOWN_DOOR_KEYS:
        game.ship_map[key]["locked"] = True
    assert "lockdown" not in captain_requests(monkeypatch, game)
    game.ship_map[MEDBAY_KEY]["locked"] = False
    assert "lockdown" not in captain_requests(monkeypatch, without(game, "Security Guard"))


def test_no_command_request_when_none_makes_sense(monkeypatch):
    game = without(without(new_game("Administration", "Captain"), "Engineer"), "Security Guard")
    jail_crew(game, sparing=LAW_ABIDING_JOBS)
    assert captain_requests(monkeypatch, game) == []
    assert build_job_event(game) is None


def test_no_crop_request_with_nothing_in_hand_or_growing():
    game = new_game("Civilian", "Botanist")
    planters = game.player_data["botany"]["planters"]
    planters[0].update(planted_from_seed(get_item_definition("tomato_seeds"), 0), tended_by="npc")
    planters[1].update(planted_from_seed(get_item_definition("potato_seeds"), 0), dead=True)
    planters[2].update(planted_from_seed(get_item_definition("aloe_seeds"), 0))
    assert build_job_event(game) is None


def test_no_crop_request_for_carried_produce_the_kitchen_does_not_use():
    assert build_job_event(botanist_holding("aloe")) is None


def test_a_crop_request_for_produce_in_hand_runs_out_as_usual(monkeypatch):
    game = botanist_holding("carrot")
    happen(monkeypatch, game, "Crop Request")
    assert (duty(game)["item"], game.player_data["duties"][0]["expires_at"]) == ("carrot", DUTY_EXPIRY_SECONDS)


def test_a_crop_request_for_a_growing_plant_lasts_until_it_is_ripe_and_then_as_usual(monkeypatch):
    game = new_game("Civilian", "Botanist")
    planter = game.player_data["botany"]["planters"][0]
    planter.update(planted_from_seed(get_item_definition("apple_seeds"), 0), watered=True)
    stage = GROWTH_CLASS_SECONDS["tree"]
    game.player_data["game_clock"]["elapsed_seconds"] = 100
    happen(monkeypatch, game, "Crop Request")
    ripe_at = (GROWTH_STAGES - 1) * stage
    assert (duty(game)["item"], game.player_data["duties"][0]["expires_at"]) == (
        "apple", ripe_at + DUTY_EXPIRY_SECONDS)


def test_a_crop_request_for_a_ripe_plant_runs_out_as_usual(monkeypatch):
    game = new_game("Civilian", "Botanist")
    planter = game.player_data["botany"]["planters"][0]
    planter.update(planted_from_seed(get_item_definition("potato_seeds"), 0), growth_stage=GROWTH_STAGES)
    game.player_data["game_clock"]["elapsed_seconds"] = GROWTH_STAGES * GROWTH_CLASS_SECONDS["crop"]
    happen(monkeypatch, game, "Crop Request")
    assert game.player_data["duties"][0]["expires_at"] == (
        GROWTH_STAGES * GROWTH_CLASS_SECONDS["crop"] + DUTY_EXPIRY_SECONDS)


def test_the_solar_array_trips_at_most_once_in_its_cooldown(monkeypatch):
    game = new_game("Engineering", "Engineer")
    power = game.player_data["station_power"]
    pick = recorder()
    power["solar_charging"] = True
    happen(monkeypatch, game, "Solar Panels Offline", pick=pick)
    assert (power["solar_charging"], power["solar_tripped_at"]) == (False, 0)
    power["solar_charging"] = True
    game.player_data["game_clock"]["elapsed_seconds"] = SOLAR_TRIP_COOLDOWN_SECONDS - 1
    happen(monkeypatch, game, "System Fault", pick=pick)
    assert pick.offered[1] == ["fault"]
    game.player_data["game_clock"]["elapsed_seconds"] = SOLAR_TRIP_COOLDOWN_SECONDS
    assert happen(monkeypatch, game, "Solar Panels Offline", pick=pick).startswith("The solar panels have shut down")
