import subprocess
import sys
from pathlib import Path

import pytest

from helpers import new_game
from space_online.game.helper_methods.station_power import switch_solar


def test_station_power_imports_on_its_own():
    result = subprocess.run([sys.executable, "-c", "import space_online.game.helper_methods.station_power"],
                            cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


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
