import datetime

import pytest

from helpers import messages, new_game
from space_online.game.character_methods.character_creation import new_shift
from space_online.game.helper_methods import game_clock
from space_online.game.helper_methods.alcohol_helper import (
    ALCOHOL_DECAY_AMOUNT,
    ALCOHOL_DECAY_SECONDS,
    apply_alcohol_tick,
    fall_chance,
    sober_up_cost,
    stumble_chance,
)
from space_online.game.helper_methods.door_control import ACCESS_ERROR, can_control_door, toggle_door_lock
from space_online.game.helper_methods.game_clock import format_elapsed
from space_online.game.helper_methods.health_bands import (
    change_limb,
    damage_band,
    health_band,
    new_body,
    overall_health,
    reduce_damage,
)
from space_online.game.helper_methods.lighting_helper import (
    battery_lighting_band,
    clamp_lighting_for_battery,
    lighting_style,
)
from space_online.game.helper_methods.oxygen_helper import (
    DOCTOR_REQUIRED_FLOOR,
    RECOVERY_SECONDS_PER_PERCENT,
    apply_oxygen_tick,
    damage_for_tick,
)
from space_online.game.helper_methods.power_constants import (
    battery_band,
    calculate_discharge,
    default_station_power,
    fault_system,
)
from space_online.game.helper_methods.station_power import repair_system
from space_online.game.helper_methods.ui_panels import current_feedback, set_feedback
from space_online.game.maps.donut import BRIDGE_KEY, DEPARTURES_KEY, LOCKABLE_ROOM_KEYS, MEDBAY_KEY


@pytest.mark.parametrize("alcohol, stumble, fall", [
    (5, 0, 0), (6, 10, 0), (10, 15, 0), (15, 20, 0), (20, 25, 0),
    (25, 35, 25), (50, 55, 35), (75, 75, 50), (100, 80, 75),
])
def test_stumbling_and_falling_get_likelier_with_drink(alcohol, stumble, fall):
    assert (stumble_chance(alcohol), fall_chance(alcohol)) == (stumble, fall)


@pytest.mark.parametrize("alcohol, cost", [(24.9, 0), (25, 25), (60.7, 60)])
def test_sobering_up_costs_a_credit_a_percent_from_the_doctor_floor(alcohol, cost):
    assert sober_up_cost(alcohol) == cost


def test_alcohol_wears_off_over_time():
    player = new_shift("Ada", "Staff Assistant")
    player["alcohol_percent"] = 3 * ALCOHOL_DECAY_AMOUNT
    apply_alcohol_tick(player, 2 * ALCOHOL_DECAY_SECONDS + 1)
    assert player["alcohol_percent"] == ALCOHOL_DECAY_AMOUNT
    apply_alcohol_tick(player, ALCOHOL_DECAY_SECONDS)
    assert player["alcohol_percent"] == 0
    assert player["damage_timers"]["alcohol_decay_acc"] == 0


@pytest.mark.parametrize("value, band", [(100, "Healthy"), (99.9, "Minor injuries"), (76, "Minor injuries"),
                                         (75, "Injured"), (41, "Injured"), (40, "Critical")])
def test_health_bands(value, band):
    assert health_band(value)[0] == band


@pytest.mark.parametrize("value, band", [(9, "Clear"), (10, "Mild"), (29, "Mild"), (30, "Moderate"),
                                         (59, "Moderate"), (60, "Severe")])
def test_damage_bands(value, band):
    assert damage_band(value)[0] == band


def test_limbs_stay_between_0_and_100():
    body = new_body()
    assert change_limb(body, "head", 30) == (100, 100)
    assert change_limb(body, "head", -130) == (100, 0)


def test_damage_heals_down_to_zero():
    body = new_body()
    body["damage"]["burn"] = 20
    assert reduce_damage(body, "burn", 50) == (20, 0)


def test_overall_health_scales_the_limbs_by_the_damage_taken():
    body = new_body()
    assert overall_health(body) == 100
    body["damage"] = {"burn": 50, "poison": 50, "oxygen": 50}
    assert overall_health(body) == 50


@pytest.mark.parametrize("battery, band", [(5, "emergency"), (6, "dim"), (15, "dim"), (16, "normal")])
def test_battery_lighting_bands(battery, band):
    assert battery_lighting_band(battery) == band


def test_lighting_is_pulled_into_the_band_only_when_the_band_changes():
    power = default_station_power()
    power["battery_level"] = 4
    clamp_lighting_for_battery(power)
    assert power["system_levels"]["hallway_lighting"] == 2
    power["system_levels"]["hallway_lighting"] = 8
    clamp_lighting_for_battery(power)
    assert power["system_levels"]["hallway_lighting"] == 8
    power["battery_level"] = 12
    clamp_lighting_for_battery(power)
    assert power["system_levels"]["hallway_lighting"] == 5


def test_the_lighting_from_before_a_dim_follows_the_battery_bands_too():
    power = default_station_power()
    power["dimmed_from"] = 8
    clamp_lighting_for_battery(power)
    assert power["dimmed_from"] == 8
    power["battery_level"] = 12
    clamp_lighting_for_battery(power)
    assert power["dimmed_from"] == 5


def test_faulted_lighting_ignores_the_battery_lighting_bands():
    power = new_game().player_data["station_power"]
    fault_system(power, "hallway_lighting")
    band = power["last_lighting_battery_band"]
    power["battery_level"] = 80
    clamp_lighting_for_battery(power)
    assert (power["system_levels"]["hallway_lighting"], power["last_lighting_battery_band"]) == (0, band)


def test_a_battery_band_crossed_while_lighting_is_faulted_is_applied_after_the_repair():
    game = new_game()
    power = game.player_data["station_power"]
    power.update(battery_level=50, last_lighting_battery_band="normal")
    power["system_levels"]["hallway_lighting"] = 7
    fault_system(power, "hallway_lighting")
    power["battery_level"] = 4.5
    clamp_lighting_for_battery(power)
    repair_system(game, "hallway_lighting")
    assert power["system_levels"]["hallway_lighting"] == 7
    clamp_lighting_for_battery(power)
    assert (power["system_levels"]["hallway_lighting"], power["last_lighting_battery_band"]) == (2, "emergency")


def test_lighting_styles():
    assert "eerie red glow" in lighting_style(2)["light"]
    assert "dimmed" in lighting_style(5)["light"]
    assert lighting_style(7)["light"] == ""
    assert lighting_style(9)["light"].endswith("This hallway is very well lit.")
    assert lighting_style(10, place="room")["light"].endswith("This room is very well lit.")


@pytest.mark.parametrize("level, band", [(0, "outage"), (10, "critical"), (11, "low"), (50, "low"), (51, "normal")])
def test_battery_bands(level, band):
    assert battery_band(level) == band


def test_switched_off_systems_draw_no_power():
    levels = {"life_support": 0, "hallway_lighting": 10, "security_systems": 0, "communication_array": 0}
    assert calculate_discharge(levels, 60) == pytest.approx(0.3)


@pytest.mark.parametrize("seconds, shown", [(-5, "0s"), (59.9, "59s"), (61, "1m 1s"), (3725, "1h 2m 5s")])
def test_durations_read_largest_unit_first(seconds, shown):
    assert format_elapsed(seconds) == shown


def test_feedback_shows_until_its_time_is_up(monkeypatch):
    now = 1000.0
    monkeypatch.setattr(game_clock, "now", lambda: now)
    state = {}
    assert current_feedback(state) is None
    set_feedback(state, "Bought 1 share.", seconds=3)
    assert current_feedback(state)["text"] == "Bought 1 share."
    now += 3
    assert current_feedback(state) is None
    assert "feedback" not in state


def test_feedback_without_a_time_limit_stays(monkeypatch):
    state = {}
    set_feedback(state, "Pick a seed.", seconds=None)
    monkeypatch.setattr(game_clock, "now", lambda: 10 ** 12)
    assert current_feedback(state)["text"] == "Pick a seed."


def test_one_clock_times_the_tick_the_feedback_and_the_notes(monkeypatch):
    now = datetime.datetime(2026, 12, 23, 16, 5, 9, 250000).timestamp()
    monkeypatch.setattr(game_clock, "now", lambda: now)
    game = new_game()
    clock = game.player_data["game_clock"]
    state = {}
    set_feedback(state, "Saved.", seconds=3)
    now += 2
    game.tick()
    game.add_note("Checked the time.")
    assert (clock["elapsed_seconds"], clock["last_real_time"], clock["last_npc_move_real"]) == (2, now, now)
    assert (current_feedback(state)["text"], game.player_data["notes"][-1]["timestamp"]) == (
        "Saved.", "2026-12-23T16:05:11.250000")
    now += 1
    assert current_feedback(state) is None


def test_doors_lock_and_unlock_for_the_jobs_allowed_to():
    game = new_game("Medical", "Doctor")
    assert toggle_door_lock(game, MEDBAY_KEY)
    assert game.ship_map[MEDBAY_KEY]["locked"]
    assert toggle_door_lock(game, MEDBAY_KEY)
    assert not game.ship_map[MEDBAY_KEY]["locked"]
    assert [message for _, message in messages(game)] == ["The MedBay door has been locked.",
                                                          "The MedBay door has been unlocked."]


@pytest.mark.parametrize("door_key", [BRIDGE_KEY, "not-a-door"])
def test_other_doors_refuse(door_key):
    game = new_game("Medical", "Doctor")
    assert not toggle_door_lock(game, door_key)
    assert game._messages == [("Door Control", ACCESS_ERROR, "info")]


def test_door_control_follows_job():
    captain = new_shift("Cap", "Captain")
    doctor = new_shift("Doc", "Doctor")
    assistant = new_shift("Sam", "Staff Assistant")

    assert [key for key in LOCKABLE_ROOM_KEYS if not can_control_door(captain, key)] == [DEPARTURES_KEY]
    assert [key for key in LOCKABLE_ROOM_KEYS if can_control_door(doctor, key)] == [MEDBAY_KEY]
    assert not any(can_control_door(assistant, key) for key in LOCKABLE_ROOM_KEYS)
    assert not can_control_door(captain, "no-such-door")


def test_fresh_air_does_no_breathing_damage():
    game = new_game()
    apply_oxygen_tick(game.player_data, 600)
    assert {tuple(member["damage"].values()) for member in [game.player_data, *game.station_crew]} == {(0, 0, 0)}


@pytest.mark.parametrize("before, after", [(40, DOCTOR_REQUIRED_FLOOR), (DOCTOR_REQUIRED_FLOOR, DOCTOR_REQUIRED_FLOOR),
                                           (20, 0)])
def test_oxygen_recovers_by_itself_only_down_to_the_doctor_floor(before, after):
    game = new_game()
    for member in [game.player_data, *game.station_crew]:
        member["damage"]["oxygen"] = before
    apply_oxygen_tick(game.player_data, RECOVERY_SECONDS_PER_PERCENT * 100)
    assert {member["damage"]["oxygen"] for member in [game.player_data, *game.station_crew]} == {after}


def test_breathing_damage_adds_up_over_short_ticks():
    short = {}
    total = sum(damage_for_tick(short, "oxygen_damage_acc", 1, 1.0) for _ in range(120))
    once = damage_for_tick({}, "oxygen_damage_acc", 1, 120.0)
    assert once > 0
    assert abs(total - once) <= 1
