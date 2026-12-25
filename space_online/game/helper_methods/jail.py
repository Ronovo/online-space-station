"""Jail / arrest helpers: sentences, release, and prisoner lookups.

Sentences are tracked as absolute deadlines on the universal master game
clock (``jail_release_at_seconds``) rather than wall-clock timestamps.
"""

import random

from space_online.game.maps import donut
from space_online.game.helper_methods.credits import can_afford, pay_credits, take_credits
from space_online.game.helper_methods.door_control import can_control_door
from space_online.game.helper_methods.errands import record_duty_done
from space_online.game.helper_methods.game_clock import format_elapsed, get_elapsed_seconds
from space_online.game.helper_methods.npc_movement import (
    ROOM_ENTRY_HOOKS,
    WANDER_HOOKS,
    crew_named,
    everyone,
    in_departures,
    is_jailed,
    is_posted,
    return_to_post,
)
from space_online.game.helper_methods.power_constants import system_online
from space_online.game.helper_methods.ui_panels import choice_handler
from space_online.game.objects.items import has_tool

DEFAULT_SENTENCE_SECONDS = 5 * 60
ADD_TIME_SECONDS = 60
BRIBE_CHANCE = 0.35
BRIBE_MIN_CREDITS = 5
BRIBE_MAX_CREDITS = 50
MAX_FINE = 1000
FINE_REFUSE_CHANCE = 0.15
NPC_CRIME_CHANCE = 0.003

DOOR_HACK_TOOL_IDS = ("screwdriver", "wirecutters")
PETTY_CRIMES = ("Vandalism", "Petty theft", "Trespassing", "Brawling", "Smuggling contraband")

# Called with (game, member) whenever someone is jailed.
ARREST_HOOKS = []

# Jobs whose NPCs never commit crimes.
LAW_ABIDING_JOBS = frozenset({"Security Guard", "Captain"})


def set_warrant(member, reason, by_player=False):
    """Put out a warrant. by_player marks one the player wrote themself, which nobody offers a bribe over."""
    member["warrant"] = True
    member["warrant_reason"] = reason
    member["warrant_by_player"] = by_player


def clear_warrant(member):
    member["warrant"] = False
    member["warrant_reason"] = ""
    member["warrant_by_player"] = False


def warrants_enforced(player_data):
    """Warrants are only acted on while the Security Systems that flag the wanted are up."""
    return system_online(player_data, "security_systems")


def can_hack_doors(player_data):
    return all(has_tool(player_data, tool_id) for tool_id in DOOR_HACK_TOOL_IDS)


@choice_handler("hack_door")
def hack_door(game, room_key):
    """Force a locked door with a screwdriver and wirecutters. Only a room that isn't yours is ever forced, since
    your own locked door lets you through, so it is a crime and the door reports it."""
    player_data = game.player_data
    door = game.ship_map[room_key]
    if not door["locked"] or not can_hack_doors(player_data):
        return
    door["locked"] = False
    set_warrant(player_data, "Breaking and entering")
    message = (f"You short the lock on the {donut.ROOMS[room_key].name} door, and it slides open. "
               "The door logs the break-in: there is a warrant out for you.")
    game.alert("Door Hacked", message, kind="warning", note=True)


def can_player_arrest(player_data):
    """Whoever can work the Security door can scan warrants and offer Arrest / Let Go."""
    return can_control_door(player_data, donut.SECURITY_KEY)


def security_room_location():
    return donut.location_from_key(donut.SECURITY_KEY)


def security_hallway_location():
    return donut.location_from_tile(donut.ROOMS[donut.SECURITY_KEY].hallway)


def _reason_text(member, field):
    return member[field].strip() or "No reason on file"


def warrant_reason_text(member):
    return _reason_text(member, "warrant_reason")


def has_fine(member):
    return member["fine_amount"] > 0


def is_held(member):
    """Whether a prisoner is being kept for Central Command: no release, no pardon."""
    return bool(member.get("held"))


def jailed_away_text(member, elapsed_seconds):
    """What someone sees when they look for, or call, a crew member who is locked up."""
    if is_held(member):
        return f"{member['name']} is in jail, held for Central Command."
    remaining = format_elapsed(jail_seconds_remaining(member, elapsed_seconds))
    return f"{member['name']} is in jail and will be released in {remaining}."


def player_jail_text(player_data):
    remaining = format_elapsed(jail_seconds_remaining(player_data, get_elapsed_seconds(player_data)))
    return f"You are in jail. Time remaining: {remaining}."


def _clear_fine(member):
    member["fine_amount"] = 0
    member["fine_reason"] = ""


def _jail_for_fine(member, *, game, guard_name, amount, reason, name, refuse=False, cell=None):
    """Arrest someone over an unpaid/refused fine. Returns 'jailed'."""
    if member is game.player_data:
        jail_message = (f"{guard_name} demands your unpaid fine of {amount:.0f} credits ({reason}), but you "
                        + ("refuse to pay.\nYou are under arrest!" if refuse
                           else "cannot pay.\nYou are under arrest for non-payment!"))
    else:
        jail_message = (f"{name} refuses to pay their {amount:.0f}-credit fine ({reason}), even though they have the "
                        f"credits.\n{guard_name} arrests them." if refuse
                        else f"{name} cannot pay their {amount:.0f}-credit fine ({reason}).\n"
                             f"{guard_name} arrests them for non-payment.")
    note = f"{name} was jailed for {'refusing' if refuse else 'failing'} to pay a {amount:.0f}-credit fine."

    _clear_fine(member)
    arrest_member(member, reason=jail_message, game=game, cell=cell)
    game.add_note(note)
    return "jailed"


def resolve_fine_with_guard(member, *, game, guard_name="Security", cell=None):
    """Collect an unpaid fine when the member meets a security guard.

    Pays if they can afford it, unless they refuse (FINE_REFUSE_CHANCE) and
    go to jail even with enough credits. Cannot afford -> jail, in cell (see arrest_member).
    Returns 'paid', 'jailed', or None if there was no fine.
    """
    if not has_fine(member) or is_jailed(member):
        return None

    amount = member["fine_amount"]
    reason = _reason_text(member, "fine_reason")
    name = member["name"]

    if can_afford(member, amount):
        if random.random() < FINE_REFUSE_CHANCE:
            return _jail_for_fine(member, game=game, guard_name=guard_name, amount=amount, reason=reason, name=name,
                                  refuse=True, cell=cell)

        take_credits(member, amount)
        _clear_fine(member)
        message = (
            f"{guard_name} collects your unpaid fine of {amount:.0f} credits.\n"
            f"Reason: {reason}"
            if member is game.player_data
            else (
                f"{guard_name} collects {name}'s unpaid fine of {amount:.0f} credits.\n"
                f"Reason: {reason}"
            )
        )
        game.alert("Fine Paid", message, note=f"{name} paid a {amount:.0f}-credit fine ({reason}).")
        return "paid"

    return _jail_for_fine(member, game=game, guard_name=guard_name, amount=amount, reason=reason, name=name,
                          cell=cell)


def jail_seconds_remaining(member, elapsed_seconds=0.0):
    """Return whole seconds left on a sentence, or 0 if not jailed / expired.

    ``elapsed_seconds`` is the current master game clock value (see
    ``game_clock.get_elapsed_seconds``).
    """
    if not is_jailed(member):
        return 0
    return max(0, int(member["jail_release_at_seconds"] - elapsed_seconds))


def player_in_room(player_data, room_key):
    """Whether the player is standing in room_key, where a guard can reach them: not down on the planet, aboard
    the crew shuttle or in a fight."""
    return (donut.location_key(player_data["location"]) == room_key
            and not player_data["mining"]["expedition"]
            and not player_data["round"]["aboard"]
            and not player_data["fight"])


def members_in_room(station_crew, room_key, *, exclude=None):
    """Return non-jailed NPCs whose location matches room_key."""
    found = []
    for npc in station_crew:
        if exclude is not None and npc is exclude:
            continue
        if is_jailed(npc):
            continue
        if donut.location_key(npc["location"]) == room_key:
            found.append(npc)
    return found


def wanted_in_room(station_crew, room_key):
    """Return wanted, non-jailed NPCs currently in room_key (excludes player)."""
    return [npc for npc in members_in_room(station_crew, room_key) if npc["warrant"]]


def fined_in_room(station_crew, room_key, *, exclude=None):
    """Return non-jailed NPCs in room_key who have an unpaid fine."""
    return [
        npc for npc in members_in_room(station_crew, room_key, exclude=exclude)
        if has_fine(npc)
    ]


def arrest_member(member, *, reason="", game, show_message=True, cell=None):
    """Send a crew member to jail for the default sentence.

    Returns True if the arrest was applied, False if they were already jailed.
    Warrant stays active until release.
    ``cell`` is the location they are locked up in, the station's Security room unless it says otherwise.
    """
    if is_jailed(member):
        return False

    member["in_jail"] = True
    member["jail_release_at_seconds"] = get_elapsed_seconds(game.player_data) + DEFAULT_SENTENCE_SECONDS
    member["room_visit_remaining"] = 0

    name = member["name"]
    game.add_note(f"{name} was arrested and sent to jail.")

    if member is game.player_data:
        if show_message:
            game.alert("Arrested", reason or "You have been arrested and sent to jail for "
                                             f"{format_elapsed(DEFAULT_SENTENCE_SECONDS)}.")
        game.place_player(cell or security_room_location())
    else:
        member["location"] = cell or security_room_location()
        if is_posted(member):
            member["on_duty"] = False
        if show_message and reason:
            game.alert("Arrest", reason)

    for hook in ARREST_HOOKS:
        hook(game, member)
    return True


def release_member(member, *, game):
    """Release a prisoner: clear jail state and warrant. Crew with a post go back to it, unless they were on their
    way to the shuttle. Everyone else is put outside Security."""
    if not is_jailed(member):
        return False

    name = member["name"]
    member["in_jail"] = False
    member["jail_release_at_seconds"] = None
    clear_warrant(member)
    member["room_visit_remaining"] = 0

    is_player = member is game.player_data
    if is_player:
        game.place_player(security_hallway_location())
    elif is_posted(member) and member["npc_goal"] != "board":
        return_to_post(member)
    else:
        member["location"] = security_hallway_location()

    game.add_note(f"{name} was released from jail.")

    if is_player:
        game.alert("Released", "Your sentence is over. You are free to go.")

    return True


def add_jail_time(member, elapsed_seconds=0.0, seconds=ADD_TIME_SECONDS):
    """Extend an active sentence. Returns True if time was added."""
    if not is_jailed(member):
        return False

    remaining = jail_seconds_remaining(member, elapsed_seconds)
    member["jail_release_at_seconds"] = elapsed_seconds + remaining + seconds
    return True


def list_prisoners(player_data):
    """Everyone currently in jail, the player first."""
    return [member for member in everyone(player_data) if is_jailed(member)]


def shuttle_cell_location():
    return donut.location_from_key(donut.DEPARTURES_KEY)


def in_shuttle_cell(member):
    """Whether a prisoner is locked in the crew shuttle's cell, where they ride to Central Command."""
    return is_jailed(member) and in_departures(member)


def tick_jail_releases(game):
    """Release anyone whose sentence has expired, except the prisoners in the shuttle's cell."""
    elapsed_seconds = get_elapsed_seconds(game.player_data)
    for member in list_prisoners(game.player_data):
        if (not is_held(member) and not in_shuttle_cell(member)
                and jail_seconds_remaining(member, elapsed_seconds) <= 0):
            release_member(member, game=game)


def arrest_wanted_in_room(game, room_key, guard):
    """Arrest the wanted crew, and the player, a guard finds in room_key."""
    player_data = game.player_data
    if not warrants_enforced(player_data):
        return
    wanted = members_in_room(game.station_crew, room_key, exclude=guard)
    if player_in_room(player_data, room_key):
        wanted.append(player_data)
    for member in wanted:
        if not member["warrant"] or is_jailed(member):
            continue
        charge = warrant_reason_text(member)
        found = ("A security guard found you while you were wanted. You are under arrest!" if member is player_data
                 else f"{member['name']} was arrested by security and sent to jail.")
        arrest_member(member, reason=f"{found}\nCharge: {charge}", game=game)


def _guard_enters_room(npc, room_key, game):
    """A Security Guard walking into a room collects the fines of whoever is there and arrests the wanted."""
    if npc["job"] != "Security Guard":
        return
    player_data = game.player_data
    if player_in_room(player_data, room_key):
        resolve_fine_with_guard(player_data, game=game, guard_name=npc["name"])
    for other in fined_in_room(game.station_crew, room_key, exclude=npc):
        resolve_fine_with_guard(other, game=game, guard_name=npc["name"])
    arrest_wanted_in_room(game, room_key, npc)


def _maybe_commit_petty_crime(npc):
    """A wandering NPC now and then earns a warrant for a petty crime, unless they uphold the law or are already
    wanted."""
    if npc["job"] in LAW_ABIDING_JOBS or npc["warrant"] or random.random() >= NPC_CRIME_CHANCE:
        return
    set_warrant(npc, random.choice(PETTY_CRIMES))


ROOM_ENTRY_HOOKS.append(_guard_enters_room)
WANDER_HOOKS.append(_maybe_commit_petty_crime)


def hallway_security_encounter(game, npc):
    """The player and npc pass in a hallway. A guard collects the player's fine and arrests a wanted player, and a
    player who can arrest collects npc's fine and is offered a wanted npc. Returns whether any of that happened."""
    player_data = game.player_data
    npc_is_guard = npc["job"] == "Security Guard"
    player_can_enforce = can_player_arrest(player_data)
    handled = False

    if npc_is_guard and has_fine(player_data) and not is_jailed(player_data):
        result = resolve_fine_with_guard(player_data, game=game, guard_name=npc["name"])
        if result == "jailed":
            return True

    if player_can_enforce and has_fine(npc) and not is_jailed(npc):
        resolve_fine_with_guard(npc, game=game, guard_name=player_data["name"])
        handled = True

    if npc_is_guard and player_data["warrant"] and not is_jailed(player_data) and warrants_enforced(player_data):
        arrest_member(player_data, game=game,
                      reason=f"{npc['name']} stops you in the hall. You are under arrest!\n"
                             f"Charge: {warrant_reason_text(player_data)}")
        return True

    if player_can_enforce and npc["warrant"] and not is_jailed(npc):
        return offer_player_arrest_choice(game, npc, place="hall") or handled
    return handled


def scan_room_for_warrants(game, room_key, place="room", cell=None):
    """As Security Guard or Captain, collect fines and offer Arrest/Let Go for wanted people. Whoever is jailed
    goes to cell (see arrest_member). Returns whether anyone was fined or offered for arrest."""
    fined = fined_in_room(game.station_crew, room_key)
    for npc in fined:
        resolve_fine_with_guard(npc, game=game, guard_name=game.player_data["name"], cell=cell)
    offered = [offer_player_arrest_choice(game, npc, place=place)
               for npc in wanted_in_room(game.station_crew, room_key)]
    return bool(fined) or any(offered)


_ARREST_PLACE_TEXT = {
    "room": {
        "lines": "You scan the room and spot {name} ({job}).\nThey have an active warrant.\nCharge: {charge}",
        "arrest": "You arrest {name} in the room and send them to jail.\nCharge: {charge}",
        "let_go_note": "Let wanted crew member {name} go after scanning a room.",
        "let_go_plain": "You look the other way. {name} stays in the room.",
    },
    "call": {
        "lines": (
            "{name} ({job}) answers your call and arrives.\n"
            "Your scan shows they have an active warrant.\nCharge: {charge}"
        ),
        "arrest": "You arrest {name} after calling them back and send them to jail.\nCharge: {charge}",
        "let_go_note": "Let wanted crew member {name} go after calling them back.",
        "let_go_plain": "You look the other way. {name} remains at their post.",
    },
    "hall": {
        "lines": "You stop {name} ({job}) in the hall.\nThey have an active warrant.\nCharge: {charge}",
        "arrest": "You arrest {name} in the hallway and send them to jail.\nCharge: {charge}",
        "let_go_note": "Let wanted crew member {name} go in the hallway.",
        "let_go_plain": "You wave {name} on. They disappear down the hallway.",
    },
    "shuttle": {
        "lines": "You scan the passengers and spot {name} ({job}).\nThey have an active warrant.\nCharge: {charge}",
        "arrest": "You arrest {name} and lock them in the shuttle's cell.\nCharge: {charge}",
        "let_go_note": "Let wanted crew member {name} go aboard the shuttle.",
        "let_go_plain": "You look the other way. {name} stays in their seat.",
    },
}


def _arrest_choice_eligible(player_data, npc):
    return (
        can_player_arrest(player_data)
        and warrants_enforced(player_data)
        and not is_jailed(player_data)
        and not is_jailed(npc)
        and npc["warrant"]
    )


def _may_bribe(player_data, npc):
    """Nobody offers a bribe over a warrant the player wrote, and an antagonist's host never does."""
    hosts_a_threat = any(threat["crew_name"] == npc["name"] for threat in player_data["threats"])
    return not npc["warrant_by_player"] and not hosts_a_threat


def offer_player_arrest_choice(game, npc, *, place="hall"):
    """Ask a Security Guard or Captain player to Arrest or Let Go a wanted crew member.

    place is a key of _ARREST_PLACE_TEXT. Returns True if a choice was queued.
    """
    if not _arrest_choice_eligible(game.player_data, npc):
        return False

    text = _ARREST_PLACE_TEXT[place]
    name = npc["name"]
    fields = {"name": name, "job": npc["job"], "charge": warrant_reason_text(npc)}
    bribe_amount = None
    if _may_bribe(game.player_data, npc) and random.random() < BRIBE_CHANCE:
        bribe_amount = random.randint(BRIBE_MIN_CREDITS, BRIBE_MAX_CREDITS)

    lines = [text["lines"].format(**fields)]
    if bribe_amount is not None:
        lines.append(
            f'{name} leans in and whispers, "Look the other way and I\'ll make it '
            f'worth your while - {bribe_amount} credits."'
        )
    lines.append("\nWhat do you do?")

    common = {"crew_name": npc["name"], "place": place, "bribe_amount": bribe_amount}
    game.ask(
        "Wanted Crew",
        "\n".join(lines),
        [
            ("Arrest", "resolve_arrest_choice", dict(common, choice="arrest")),
            ("Let Go", "resolve_arrest_choice", dict(common, choice="let_go")),
        ],
    )
    return True


@choice_handler("resolve_arrest_choice")
def resolve_player_arrest_choice(game, crew_name, choice, place, bribe_amount):
    npc = crew_named(game.station_crew, crew_name)
    if npc is None or not _arrest_choice_eligible(game.player_data, npc):
        return

    text = _ARREST_PLACE_TEXT[place]
    name = npc["name"]
    fields = {"name": name, "charge": warrant_reason_text(npc)}

    if choice == "arrest":
        arrest_member(npc, reason=text["arrest"].format(**fields), game=game,
                      cell=shuttle_cell_location() if place == "shuttle" else None)
        record_duty_done(game.player_data)
        return

    if bribe_amount is not None:
        pay_credits(game.player_data, bribe_amount)
        clear_warrant(npc)
        game.alert(
            "Let Go",
            f"You look the other way. {name} slips you {bribe_amount} credits and hurries off.\n"
            "Their warrant has been quietly cleared.",
            note=f"Accepted a {bribe_amount}-credit bribe from {name}, cleared their warrant, and let them go.",
        )
    else:
        game.alert("Let Go", text["let_go_plain"].format(**fields), note=text["let_go_note"].format(**fields))
