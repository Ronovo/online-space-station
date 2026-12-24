import subprocess
import sys
from pathlib import Path

import pytest

from helpers import buttons, crew, hurt_badly, in_room, last_message, new_game, nobody_covers
from space_online.game.helper_methods.hazards import set_hazard
from space_online.game.helper_methods.posts import ASLEEP, AWAY, HAZARD, HURT, JAILED, PLAYER, VACANT, post_status
from space_online.game.maps.donut import BOTANY_KEY


def test_posts_imports_on_its_own():
    result = subprocess.run([sys.executable, "-c", "import space_online.game.helper_methods.posts"],
                            cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def jailed(game, holder):
    holder["in_jail"] = True


def hurt(game, holder):
    hurt_badly(holder)


def away(game, holder):
    holder["on_duty"] = False


def asleep(game, holder):
    """Station air puts the whole crew to sleep at once."""
    for npc in game.station_crew:
        npc["asleep"] = True


def on_fire(game, holder):
    set_hazard(game.player_data, holder["post_key"], "fire")


def gone(game, holder):
    game.station_crew.remove(holder)


def taken_by_the_player(game, holder):
    game.player_data["job"] = holder["job"]


def captain_jailed(game, holder):
    crew(game, "Captain")["in_jail"] = True


def cover_away(game, holder):
    nobody_covers(game)


@pytest.mark.parametrize("job, states, reason, worker", [
    pytest.param("Doctor", [], None, "Doctor", id="the holder works it"),
    pytest.param("Doctor", [taken_by_the_player], PLAYER, None, id="the player holds it, even beside an NPC"),
    pytest.param("Doctor", [gone], VACANT, "Captain", id="nobody holds it"),
    pytest.param("Doctor", [jailed], JAILED, "Captain", id="jailed"),
    pytest.param("Doctor", [hurt], HURT, "Captain", id="too hurt"),
    pytest.param("Doctor", [on_fire], HAZARD, None, id="hazard"),
    pytest.param("Doctor", [away], AWAY, None, id="away"),
    pytest.param("Doctor", [asleep], ASLEEP, None, id="asleep at the post"),
    pytest.param("Doctor", [asleep, away], AWAY, None, id="asleep away from the post"),
    pytest.param("Doctor", [jailed, hurt, on_fire, away, asleep], JAILED, None, id="jailed comes first"),
    pytest.param("Doctor", [hurt, on_fire, away, asleep], HURT, None, id="then too hurt"),
    pytest.param("Doctor", [on_fire, away, asleep], HAZARD, None, id="then the hazard"),
    pytest.param("Engineer", [on_fire], HAZARD, "Engineer", id="the Engineer works through a hazard"),
    pytest.param("Doctor", [jailed, on_fire], JAILED, None, id="nobody covers a room with a hazard"),
    pytest.param("Doctor", [jailed, cover_away], JAILED, None, id="cover has to be at its own post"),
    pytest.param("Engineer", [jailed, captain_jailed], JAILED, "Head of Personnel",
                 id="the Head of Personnel covers when the Captain cannot"),
    pytest.param("Security Guard", [jailed, captain_jailed], JAILED, None,
                 id="the Head of Personnel has no access to Security"),
    pytest.param("Captain", [jailed], JAILED, "Head of Personnel", id="the Captain's own post"),
])
def test_who_holds_a_post_why_they_are_not_working_it_and_who_does_its_work(job, states, reason, worker):
    game = new_game()
    holder = crew(game, job)
    for state in states:
        state(game, holder)
    assert post_status(game, job, holder["post_key"]) == (
        None if reason in (PLAYER, VACANT) else holder, reason, crew(game, worker) if worker else None)


def test_a_holder_asleep_at_their_post_is_not_away_and_cannot_be_called():
    game = in_room(BOTANY_KEY)
    botanist = crew(game, "Botanist")
    asleep(game, botanist)
    line = f"{botanist['name']} is asleep at their post."
    assert buttons(game) == [("View Plants", "room.view_plants"), (line, None)]
    game.perform("room.call_npc", {"job": "Botanist"})
    assert last_message(game) == ("Asleep", line)


def test_a_holder_asleep_away_from_their_post_is_shown_as_away():
    game = in_room(BOTANY_KEY)
    botanist = crew(game, "Botanist")
    asleep(game, botanist)
    away(game, botanist)
    assert buttons(game)[1:] == [("The botanist is away from the lab.", None),
                                 (f"Call {botanist['name']}", "room.call_npc")]
