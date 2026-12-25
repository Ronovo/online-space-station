import pytest

from helpers import fix_random
from space_online.game.character_methods import character_creation
from space_online.game.character_methods.character_creation import (
    JOBS,
    MAX_NAME_LENGTH,
    NPC_NAMES,
    group_jobs_by_department,
    new_shift,
)


def test_every_job_is_listed_under_exactly_one_department():
    listed = [job for _, jobs in group_jobs_by_department() for job in jobs]
    assert sorted(listed) == sorted(JOBS)


def test_a_shift_starts_with_the_jobs_details():
    player = new_shift("  Ada  ", "Doctor")
    assert player["name"] == "Ada"
    assert player["credits"] == JOBS["Doctor"]["credits"]
    assert player["subdepartment"] == "Doctor"


@pytest.mark.parametrize("name, job, message", [
    ("   ", "Staff Assistant", "Please enter a character name."),
    ("x" * (MAX_NAME_LENGTH + 1), "Staff Assistant", "at most"),
    ("Ada", "Not A Job", "Please select a job."),
])
def test_a_shift_rejects_a_bad_name_or_job(name, job, message):
    with pytest.raises(ValueError, match=message):
        new_shift(name, job)


def test_no_crew_member_shares_the_players_name(monkeypatch):
    fix_random(monkeypatch, character_creation)
    player = new_shift(NPC_NAMES[0], "Staff Assistant")
    assert NPC_NAMES[0] not in [npc["name"] for npc in player["station_crew"]]
