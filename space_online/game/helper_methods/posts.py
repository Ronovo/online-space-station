"""The state of a post, a job in a room: who holds it, why they are not there working it, and who does its work.

A holder does the post's work while they are at the post and able to work. A hazard in the room stops that work for
everyone but the Engineer, whose work is to deal with it. When the holder is jailed, asleep or too badly hurt, or the
post is empty, the Captain covers it, and failing that the Head of Personnel covers the rooms a HoP has access to.
Nobody covers a post the player holds: that work is the player's to do.
"""

from typing import NamedTuple

from space_online.game.helper_methods.hazards import room_hazard
from space_online.game.helper_methods.health_bands import is_incapacitated
from space_online.game.helper_methods.jail import is_jailed
from space_online.game.helper_methods.npc_movement import can_work, on_duty_npc_for_job, player_holds_post, post_holder
from space_online.game.maps.donut import ROOMS

# Why no NPC is at a post working it as its holder.
PLAYER = "player"  # the player holds it
VACANT = "vacant"  # nobody holds it
JAILED = "jailed"
HURT = "hurt"
HAZARD = "hazard"
AWAY = "away"
ASLEEP = "asleep"

# The jobs that stand in for a post nobody can work, in the order they are tried, with the door access that lets
# them: None is any room.
COVER_JOBS = (("Captain", None), ("Head of Personnel", "HoP"))


class PostStatus(NamedTuple):
    holder: dict  # the NPC who holds the post, wherever they are; None when the player holds it or nobody does
    reason: str  # why the holder is not there working it, or None when they are
    worker: dict  # the NPC doing the post's work right now, its holder or whoever covers for them, or None


def holder_reason(player_data, holder):
    """Why an NPC who holds a post is not there working it, or None when they are. Asleep is only the reason for a
    holder who is at the post: one who is asleep somewhere else is away."""
    if is_jailed(holder):
        return JAILED
    if is_incapacitated(holder):
        return HURT
    if room_hazard(player_data, holder["post_key"]):
        return HAZARD
    if not holder["on_duty"]:
        return AWAY
    if holder["asleep"]:
        return ASLEEP
    return None


def _worker(player_data, crew, job, room_key, holder):
    if job != "Engineer" and room_hazard(player_data, room_key):
        return None
    if holder is not None and can_work(holder):
        return holder if holder["on_duty"] else None
    for cover_job, access in COVER_JOBS:
        cover = on_duty_npc_for_job(crew, cover_job)
        if cover is not None and cover_job != job and (access is None or access in ROOMS[room_key].access):
            return cover
    return None


def post_status(game, job, room_key):
    """The PostStatus of job's post in room_key."""
    player_data, crew = game.player_data, game.station_crew
    if player_holds_post(player_data, job, room_key):
        return PostStatus(None, PLAYER, None)
    holder = post_holder(crew, job, room_key)
    reason = VACANT if holder is None else holder_reason(player_data, holder)
    return PostStatus(holder, reason, _worker(player_data, crew, job, room_key, holder))
