"""Changing a crew member's job: the one rule Job Assignment and access requests go through, and the NPC Head of
Personnel's answer to the player's own request."""

import random

from space_online.game.character_methods.character_creation import JOBS, UNIQUE_JOBS
from space_online.game.helper_methods.access_requests import pending_access_request
from space_online.game.helper_methods.errands import leave_duties_behind
from space_online.game.helper_methods.game_clock import get_elapsed_seconds
from space_online.game.helper_methods.npc_movement import (
    able_holder,
    everyone,
    has_several_posts,
    open_post,
    reassign_npc_post,
)
from space_online.game.helper_methods.station_power import switch_solar
from space_online.game.helper_methods.wording import with_article

# Giving away one of the UNIQUE_JOBS moves its holder to this job.
RELIEVED_JOB = "Staff Assistant"
# Taking one of these jobs away from someone asks first.
CONFIRMED_DEMOTIONS = ("Head of Personnel", "Doctor", "Engineer", "Security Guard")
ACCESS_APPROVAL_CHANCE = 0.5


def job_title(job):
    """'the Captain', 'an Engineer': job as it reads after "is now"."""
    return f"the {job}" if job in UNIQUE_JOBS else with_article(job)


def _holders(game, job, besides):
    """Everyone aboard, the player included, who holds job, other than besides."""
    return [member for member in everyone(game.player_data) if member["job"] == job and member is not besides]


def assignment_question(game, member, job):
    """What to confirm before giving member job, or None when it can go ahead."""
    name, old_job = member["name"], member["job"]
    if job == old_job:
        return None
    lines = []
    if member is game.player_data and old_job == "Captain":
        lines.append("You are about to give up the Captain's post.")
    elif old_job in CONFIRMED_DEMOTIONS:
        lines.append(f"{name} will no longer be the {old_job}.")
    if job in UNIQUE_JOBS:
        lines += [f"{holder['name']} is the {job} and will become {job_title(RELIEVED_JOB)}."
                  for holder in _holders(game, job, member)]
    return " ".join(lines + ["Continue?"]) if lines else None


def _move_to_job(game, member, job):
    """Give member job. The player takes an open post of it when it has more than one, and no post_key for a
    one-room job, and leaves the old job's duties behind. An NPC settles into the new post."""
    is_player = member is game.player_data
    if is_player:
        member["post_key"] = open_post(member, game.station_crew, job) if has_several_posts(job) else None
    member.update(job=job, department=JOBS[job]["department"], subdepartment=JOBS[job]["subdepartment"])
    if is_player:
        leave_duties_behind(game)
    else:
        reassign_npc_post(game, member)


def change_job(game, member, job):
    """Give member job. Whoever already holds a unique job becomes a Staff Assistant, and a new Engineer turns the
    solar array on. Returns (those relieved, whether the solar array came on). Being given the job already held
    changes nothing."""
    if job == member["job"]:
        return [], False
    relieved = _holders(game, job, member) if job in UNIQUE_JOBS else []
    _move_to_job(game, member, job)
    for holder in relieved:
        _move_to_job(game, holder, RELIEVED_JOB)
    return relieved, job == "Engineer" and switch_solar(game.player_data["station_power"], True)


def solar_suffix(solar_activated):
    return " Solar arrays are now active." if solar_activated else ""


def tick_access_request(game):
    """The NPC Head of Personnel answers the player's own access request once it is due and they can work: approved
    or denied at even odds, on the PDA and in the log."""
    player_data = game.player_data
    request = pending_access_request(player_data)
    if request is None or request["decide_at"] is None or get_elapsed_seconds(player_data) < request["decide_at"]:
        return
    if able_holder(game.station_crew, "Head of Personnel") is None:
        return
    job = request["requested_job"]
    del player_data["access_request"]
    if random.random() < ACCESS_APPROVAL_CHANCE:
        _, solar_activated = change_job(game, player_data, job)
        message = f"The HoP approved your request. You are now {job}.{solar_suffix(solar_activated)}"
    else:
        message = f"The HoP denied your request for {job}."
    game.alert("Head of Personnel", message)
    game.page("Head of Personnel", message)
