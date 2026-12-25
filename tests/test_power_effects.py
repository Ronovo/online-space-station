import pytest

from helpers import at, crew, fix_random, last_message, messages, new_game, notes, only_working, reports, tick_after
from space_online.game.helper_methods import random_events
from space_online.game.helper_methods.crew_work import ENGINEER_WORK_SECONDS, tick_crew_work
from space_online.game.helper_methods.jail import (
    arrest_wanted_in_room,
    hallway_security_encounter,
    is_jailed,
    offer_player_arrest_choice,
    warrants_enforced,
)
from space_online.game.helper_methods.power_constants import fault_system, system_online
from space_online.game.helper_methods.rounds import SHUTTLE_LOCKOUT_SECONDS, call_shuttle
from space_online.game.maps.donut import BAR_KEY, ENGINEERING_KEY, MEDBAY_KEY, location_from_key


def power(game):
    return game.player_data["station_power"]


def test_a_system_is_online_while_it_has_power():
    game = new_game()
    assert system_online(game.player_data, "communication_array")
    fault_system(power(game), "communication_array")
    assert not system_online(game.player_data, "communication_array")


def test_station_announcements_only_get_through_while_the_communication_array_is_up():
    game = new_game()
    game.announce("Crew Shuttle", "Docked.", "warning")
    assert game._messages == [("Crew Shuttle", "Docked.", "warning")]
    fault_system(power(game), "communication_array")
    game.announce("Crew Shuttle", "Leaving.")
    game.player_data["game_clock"]["elapsed_seconds"] = SHUTTLE_LOCKOUT_SECONDS
    assert call_shuttle(game, "the shift is over")
    assert len(messages(game)) == 1
    assert notes(game)[-1].endswith("It docks at Departures in 5m 0s.")
    game.alert("Door Control", "Still works.")
    assert len(messages(game)) == 2


@pytest.mark.parametrize("array_up", [True, False])
def test_an_announcement_leaves_its_note_once_whether_or_not_it_gets_through(array_up):
    game = new_game()
    if not array_up:
        fault_system(power(game), "communication_array")
    game.announce("Crew Shuttle", "Docked.", "warning", note=True)
    game.announce("Crew Shuttle", "Leaving.", note="The shuttle left.")
    game.announce("Crew Shuttle", "Gone.")
    heard = [("Crew Shuttle", "Docked.", "warning"), ("Crew Shuttle", "Leaving.", "info"),
             ("Crew Shuttle", "Gone.", "info")]
    assert (game._messages, notes(game)) == (heard if array_up else [], ["Docked.", "The shuttle left."])


def test_nobody_can_be_called_while_the_communication_array_is_down():
    game = new_game()
    doctor = crew(game, "Doctor")
    doctor.update(on_duty=False, location={"x": 2, "y": 5})
    game.player_data["location"] = location_from_key(MEDBAY_KEY)
    fault_system(power(game), "communication_array")
    game.perform("room.call_npc", {"job": "Doctor"})
    assert last_message(game) == ("No Signal", "The Communication Array is down. Nobody can be called.")
    assert not doctor["on_duty"]


def test_locked_doors_open_while_the_security_systems_are_down():
    game = new_game()
    game.ship_map[BAR_KEY]["locked"] = True
    game.player_data["location"] = {"x": 0, "y": 3}
    game.perform("game.enter_room", {"room_key": BAR_KEY})
    assert last_message(game) == ("Locked", "The Bar door is locked.")
    fault_system(power(game), "security_systems")
    game.perform("game.enter_room", {"room_key": BAR_KEY})
    assert game.location_key() == BAR_KEY


def test_nobody_is_scanned_for_warrants_while_the_security_systems_are_down():
    game = new_game("Security", "Security Guard")
    doctor, engineer = crew(game, "Doctor"), crew(game, "Engineer")
    doctor["warrant"] = True
    fault_system(power(game), "security_systems")
    assert not warrants_enforced(game.player_data)
    assert not offer_player_arrest_choice(game, doctor)
    arrest_wanted_in_room(game, MEDBAY_KEY, engineer)
    assert not is_jailed(doctor)


def wanted_with_security_systems_down():
    game = new_game()
    game.player_data.update(warrant=True)
    fault_system(power(game), "security_systems")
    return game


def test_a_guard_walks_past_a_wanted_player_while_the_security_systems_are_down():
    game = wanted_with_security_systems_down()
    assert hallway_security_encounter(game, crew(game, "Security Guard")) is False


def test_a_security_bot_lets_a_wanted_player_go_while_the_security_systems_are_down(monkeypatch):
    game = wanted_with_security_systems_down()
    fix_random(monkeypatch, random_events, pick=lambda options: "security")
    random_events.bot_moves_by(game)
    assert not is_jailed(game.player_data)
    assert last_message(game) == ("Security Bot", "A security bot scans you briefly and continues on its patrol.")


def test_a_dead_battery_takes_life_support_down_with_it():
    game = new_game()
    power(game).update(battery_level=0.01, solar_charging=False)
    game.player_data["engine"]["running"] = False
    tick_after(game, 60)
    assert (power(game)["battery_level"], power(game)["system_levels"]["life_support"]) == (0, 0)
    titles = reports(game)
    assert titles[0] == "Power Outage" and game.ui["panels"][-1]["type"] == "oxygen_announcement"
    assert notes(game)[-1] == "CRITICAL: Station suffered complete power failure. Life support shut down."


def test_life_support_cannot_be_brought_back_until_the_battery_has_charge():
    game = new_game("Engineering", "Engineer")
    power(game).update(battery_level=0)
    power(game)["system_levels"]["life_support"] = 0
    game.player_data["location"] = location_from_key(ENGINEERING_KEY)
    game.open_panel("engineering_panel")
    game.perform("panel.set_level", {"system": "life_support", "value": 10})
    assert last_message(game) == ("No Power", "The battery is dead. Life support can't run until it has some charge.")
    game.perform("panel.set_power_mode", {"mode": "high"})
    levels = power(game)["system_levels"]
    assert (levels["life_support"], levels["hallway_lighting"]) == (0, 10)
    power(game)["battery_level"] = 5
    game.perform("panel.set_level", {"system": "life_support", "value": 10})
    assert levels["life_support"] == 10


def test_the_npc_engineer_brings_life_support_back_once_there_is_power():
    game = new_game()
    engineer = crew(game, "Engineer")
    power(game).update(battery_level=0, solar_charging=True)
    power(game)["system_levels"]["life_support"] = 0
    only_working(game, "Engineer")
    at(game, ENGINEER_WORK_SECONDS, tick_crew_work)
    assert power(game)["system_levels"]["life_support"] == 0 and messages(game) == []
    power(game)["battery_level"] = 3
    at(game, 2 * ENGINEER_WORK_SECONDS, tick_crew_work)
    assert power(game)["system_levels"]["life_support"] == 10
    assert last_message(game) == ("Engineering", f"{engineer['name']} brings life support back up.")


def test_bringing_life_support_back_leaves_the_other_systems_as_they_were_set():
    game = new_game()
    power(game).update(battery_level=3, solar_charging=True)
    power(game)["system_levels"].update(life_support=0, hallway_lighting=2, security_systems=0, communication_array=9)
    only_working(game, "Engineer")
    at(game, ENGINEER_WORK_SECONDS, tick_crew_work)
    assert power(game)["system_levels"] == {"life_support": 10, "hallway_lighting": 2, "security_systems": 0,
                                            "communication_array": 9}
