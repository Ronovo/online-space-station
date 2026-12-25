import pytest

from helpers import fresh_interpreter, messages, new_game, reports, tick_after
from space_online.game.helper_methods.power_constants import LOW_POWER_ALERT, POWER_OUTAGE_ALERT
from space_online.game.helper_methods.station_power import POWER_MODE_LEVELS, switch_solar, tick_power


def test_station_power_imports_on_its_own():
    fresh_interpreter("import space_online.game.helper_methods.station_power")


@pytest.mark.parametrize("was_on, on, changed", [
    (False, True, True),
    (True, True, False),
    (True, False, True),
    (False, False, False),
])
def test_switching_the_solar_array_says_whether_that_changed_it(was_on, on, changed):
    power = new_game().player_data["station_power"]
    power["solar_charging"] = was_on
    assert (switch_solar(power, on), power["solar_charging"]) == (changed, on)


def power_after_a_minute(solar, mode, battery=50.0):
    """The battery after a minute with the Combustion Engine stopped, the systems at mode's levels."""
    game = new_game()
    game.player_data["engine"]["running"] = False
    power = game.player_data["station_power"]
    power.update(solar_charging=solar, power_mode=mode, battery_level=battery,
                 system_levels=dict(POWER_MODE_LEVELS[mode]))
    tick_after(game)
    return game, power["battery_level"]


def test_solar_alone_holds_power_saving_and_emergency_and_loses_in_balanced_and_high():
    assert power_after_a_minute(True, "low")[1] == pytest.approx(50 + 0.7 - 0.63, abs=0.01)
    assert power_after_a_minute(True, "emergency")[1] == pytest.approx(50 + 0.7 - 0.64, abs=0.01)
    assert power_after_a_minute(True, "balanced")[1] == pytest.approx(50 + 0.7 - 0.99, abs=0.01)
    assert power_after_a_minute(True, "high")[1] == pytest.approx(50 + 0.7 - 1.30, abs=0.01)


def test_without_solar_the_systems_drain_the_battery():
    assert power_after_a_minute(False, "balanced")[1] == pytest.approx(50 - 0.99, abs=0.01)


def test_falling_through_the_critical_level_warns_once():
    game, level = power_after_a_minute(False, "balanced", battery=10.5)
    assert 0 < level <= 10
    assert messages(game) == [("Low Power Warning", LOW_POWER_ALERT)]
    tick_after(game)
    assert reports(game).count("Low Power Warning") == 1


def test_running_the_battery_flat_is_an_outage():
    game, level = power_after_a_minute(False, "balanced", battery=0.5)
    assert level == 0
    assert messages(game) == [("Power Outage", POWER_OUTAGE_ALERT)]
    assert game.player_data["notes"][-1]["text"].startswith("CRITICAL: Station suffered complete power failure")
    tick_power(game, 600)
    assert reports(game).count("Power Outage") == 1
