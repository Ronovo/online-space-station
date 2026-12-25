import pytest

from helpers import (
    CALL_AT,
    add_ingredients,
    at,
    board_shuttle,
    buttons,
    choose,
    crew,
    ctx,
    docked,
    fix_random,
    go,
    in_departures,
    item_action,
    labels,
    last_message,
    listed,
    menu_widgets,
    messages,
    panel,
    reports,
    seat,
    seated,
    shift,
    stowaway,
    threat,
)
from space_online.game.character_methods.character_creation import JOBS
from space_online.game.helper_methods import jail, shuttle_talk
from space_online.game.helper_methods.hazards import set_hazard
from space_online.game.helper_methods.jail import (
    in_shuttle_cell,
    is_jailed,
    security_room_location,
    set_warrant,
    tick_jail_releases,
)
from space_online.game.helper_methods.needs import DEFAULT_QUENCHES
from space_online.game.helper_methods.npc_movement import crew_aboard, step_crew
from space_online.game.helper_methods.power_constants import BATTERY_CRITICAL
from space_online.game.helper_methods.rounds import (
    ANTAGONIST,
    PEACEFUL,
    SHUTTLE_ARRIVAL_SECONDS,
    SHUTTLE_DOCKED_SECONDS,
    round_over,
    tick_round,
)
from space_online.game.maps.donut import BAR_KEY, DEPARTURES_KEY, SECURITY_KEY, location_from_key
from space_online.game.special_rooms import shuttle
from space_online.game.special_rooms.quarters import SHUTTLE_BED_HEAL_PER_MINUTE, tick_rest
from space_online.game.special_rooms.shuttle import SECTIONS

DEPARTS = CALL_AT + SHUTTLE_ARRIVAL_SECONDS + SHUTTLE_DOCKED_SECONDS
ASSISTANT = ("Civilian", "Staff Assistant")
GUARD = ("Security", "Security Guard")
CAPTAIN = ("Administration", "Captain")
HOP = ("Administration", "Head of Personnel")


def aboard(job=ASSISTANT, mode=PEACEFUL):
    return board_shuttle(shift(*job, mode), called_at=CALL_AT)


def section(game):
    return game.player_data["round"]["section"]


def strap(game):
    game.perform("room.strap", {})
    return game


def depart(game):
    return at(game, DEPARTS, tick_round)


def only_crew(game, count):
    """Keep the first count crew members, settled where they are with no goal, so a test knows who is where."""
    del game.station_crew[count:]
    for npc in game.station_crew:
        npc["npc_goal"] = None
        npc.pop("stays_behind", None)
    return game.station_crew


def test_boarding_puts_the_player_on_their_feet_in_the_common_area():
    game = docked(in_departures(shift()))
    game.player_data["round"].update(section="medical", strapped=True)
    game.perform("room.board", {})
    assert (section(game), game.player_data["round"]["strapped"]) == ("common", False)
    assert game.view()["screen"]["description"].startswith("Rows of harnessed seats run down the cabin")


@pytest.mark.parametrize("job, allowed", [
    (ASSISTANT, ["medical", "break_room"]),
    (GUARD, ["command", "medical", "security", "break_room"]),
    (CAPTAIN, ["command", "medical", "security", "break_room"]),
    (HOP, ["command", "medical", "break_room"]),
])
def test_who_can_go_into_each_section(job, allowed):
    game = aboard(job)
    assert [w["args"]["section"] for w in menu_widgets(game) if w.get("action") == "room.go_to"] == allowed
    for key, entry in SECTIONS.items():
        go(game, key)
        assert section(game) == (key if key in allowed else "common")
        if key in allowed:
            screen = game.view()["screen"]
            assert (screen["title"], screen["heading"]) == ("Crew Shuttle", f"Crew Shuttle {entry.name}")
            assert buttons(game)[-1] == ("Back to the Common Area", "room.go_to")
            game.perform("room.exit", {})
            assert section(game) == "common"


def test_the_sections_are_reached_through_the_common_area():
    game = go(aboard(CAPTAIN), "medical")
    for elsewhere in ("break_room", "medical", "the_cargo_hold"):
        go(game, elsewhere)
        assert section(game) == "medical"
    assert section(go(game, "common")) == "common"


def test_a_section_only_takes_its_own_actions():
    game = aboard(CAPTAIN)
    logged = reports(game)
    for action in ("lie_down", "coffee_machine", "head_count", "scan_passengers", "toggle_door"):
        game.perform(f"room.{action}", {})
    assert (game.player_data["resting"], game.ui["panels"], game.ship_map[DEPARTURES_KEY]["locked"]) == (
        False, [], False)
    assert reports(game) == logged
    go(game, "medical")
    lines = len(messages(game))
    for action in ("strap", "talk_to_crew", "step_off"):
        game.perform(f"room.{action}", {})
    assert (game.player_data["round"]["strapped"], game.player_data["round"]["aboard"]) == (False, True)
    assert len(messages(game)) == lines


def test_the_lounge_has_none_of_the_shuttles_actions():
    game = docked(in_departures(shift()))
    lines = len(messages(game))
    for action, args in (("strap", {}), ("talk_to_crew", {}), ("go_to", {"section": "medical"})):
        game.perform(f"room.{action}", args)
    assert (game.player_data["round"]["strapped"], section(game), len(messages(game))) == (False, "common", lines)


def test_step_off_only_works_from_the_common_area_and_not_strapped_in():
    game = go(aboard(), "medical")
    assert ("Step Off the Shuttle", "room.step_off") not in buttons(game)
    game.perform("room.step_off", {})
    assert game.player_data["round"]["aboard"]

    strap(go(game, "common"))
    assert last_message(game) == ("Crew Shuttle", "You strap into a seat.")
    assert buttons(game)[-1] == ("Unstrap to get up.", None)
    game.perform("room.step_off", {})
    go(game, "medical")
    assert (game.player_data["round"]["aboard"], section(game)) == (True, "common")
    assert last_message(game) == ("Crew Shuttle", "Unstrap to get up.")

    strap(game)
    assert last_message(game) == ("Crew Shuttle", "You unstrap from your seat.")
    game.perform("room.step_off", {})
    assert not game.player_data["round"]["aboard"]


def test_the_shuttle_warns_once_before_it_leaves():
    game = aboard()
    warning = ("Crew Shuttle", "The shuttle leaves in 15 seconds. Take your seats.", "warning")
    at(game, DEPARTS - 16, tick_round)
    assert warning not in game._messages
    at(game, DEPARTS - 15, tick_round)
    assert game._messages[-1] == warning
    at(game, DEPARTS - 5, tick_round)
    assert game._messages.count(warning) == 1


def lie_down(game):
    go(game, "medical").perform("room.lie_down", {})
    return game


@pytest.mark.parametrize("secure", [strap, lie_down])
def test_a_player_strapped_in_or_in_the_bed_rides_out_the_launch(secure):
    game = secure(aboard())
    limbs = dict(game.player_data["limbs"])
    depart(game)
    assert game.player_data["limbs"] == limbs
    assert not any("throws you across the cabin" in message for _, message in messages(game))


def test_launching_without_strapping_in_hurts_one_limb_even_in_a_peaceful_round():
    game = aboard()
    depart(game)
    hurt = {limb: health for limb, health in game.player_data["limbs"].items() if health < 100}
    ((limb, health),) = hurt.items()
    assert 80 <= health <= 90
    assert last_message(game) == ("Crew Shuttle", "You weren't strapped in, and the launch throws you across the "
                                                  f"cabin. Your {limb.replace('_', ' ').title()} took {100 - health}% "
                                                  f"damage and is now at {health}%.")
    assert not round_over(game.player_data)


def test_after_launch_the_player_can_unstrap_and_walk_the_sections_but_not_step_off():
    game = strap(depart(strap(aboard())))
    assert ("Step Off the Shuttle", "room.step_off") not in buttons(game)
    game.perform("room.step_off", {})
    assert section(go(game, "break_room")) == "break_room"
    assert game.player_data["round"]["aboard"]


def talking(monkeypatch, job=ASSISTANT):
    """Aboard with the whole crew in the seats. The first crew member who hasn't spoken is the one who does."""
    fix_random(monkeypatch, shuttle_talk)
    game = aboard(job)
    seat(*game.station_crew)
    return game


def talk(game):
    game.perform("room.talk_to_crew", {})
    return last_message(game)


def said_by(npc, line):
    return "Crew Shuttle", f"{npc['name']}, the {npc['job']}, says: \"{line}\""


TOPIC_LINES = [
    (lambda game: game.player_data.update(threats=[threat("Alien", acts=3, revealed=True)]),
     "The Alien is still out there somewhere. I won't relax until we're away."),
    (lambda game: game.player_data["round"].update(resolved_at=600),
     "Security says whatever was loose on the station has been dealt with. Not a moment too soon."),
    (lambda game: game.player_data["incidents"].append({"at": 60, "where": "Bar", "what": "Ann was found badly hurt.",
                                                        "away": []}),
     "I read the Incident Log before we left. The last entry: Ann was found badly hurt."),
    (lambda game: set_hazard(game.player_data, BAR_KEY, "fire"),
     "Did anyone deal with the fire in the Bar? We're leaving it behind either way."),
    (lambda game: game.player_data["station_power"].update(battery_level=BATTERY_CRITICAL),
     "The battery is nearly flat. Whoever has the next shift is in for a dark one."),
    (lambda game: game.player_data["station_power"]["system_levels"].update(life_support=0),
     "Life support is down back there. I could taste the air going stale."),
    (lambda game: game.player_data["round"].update(duties_done=1),
     "I heard you got 1 job done this shift. Not bad."),
    (lambda game: game.player_data["round"].update(duties_done=3),
     "I heard you got 3 jobs done this shift. Not bad."),
    (lambda game: game.player_data["round"].update(duties_missed=2),
     "I heard 2 jobs went undone on your watch. It happens."),
    (lambda game: game.player_data.update(warrant=True),
     "Word is there's a warrant out on you. Keep your head down at Central Command."),
]


@pytest.mark.parametrize("happened, line", TOPIC_LINES)
def test_the_crew_talk_about_what_happened_on_the_shift(monkeypatch, happened, line):
    game = talking(monkeypatch)
    happened(game)
    assert talk(game) == said_by(game.station_crew[0], line)


def test_the_crew_wonder_where_someone_is_and_ignore_threats_nobody_has_seen(monkeypatch):
    game = talking(monkeypatch)
    game.player_data["threats"] = [threat("Alien", acts=3)]
    missing = game.station_crew[-1]
    missing["location"] = location_from_key(BAR_KEY)
    assert talk(game) == said_by(game.station_crew[0],
                                 f"Has anyone seen {missing['name']}? I thought they'd be on this shuttle.")


def test_every_job_has_something_to_say():
    assert set(shuttle_talk.JOB_LINES) == set(JOBS)


def test_each_crew_member_speaks_once_and_each_topic_comes_up_once(monkeypatch):
    game = talking(monkeypatch)
    first, second, third = only_crew(game, 3)
    game.player_data["warrant"] = True
    game.player_data["round"]["duties_done"] = 2
    assert [talk(game) for _ in range(4)] == [
        said_by(first, TOPIC_LINES[-1][1]),
        said_by(second, "I heard you got 2 jobs done this shift. Not bad."),
        said_by(third, shuttle_talk.JOB_LINES[third["job"]]),
        ("Crew Shuttle", "Nobody has anything more to say."),
    ]


def test_crew_in_the_cell_or_left_behind_say_nothing(monkeypatch):
    game = talking(monkeypatch)
    prisoner, behind, sitting = only_crew(game, 3)
    prisoner["in_jail"] = True
    behind["location"] = location_from_key(BAR_KEY)
    assert talk(game)[1].startswith(f"{sitting['name']}, the {sitting['job']}, says: ")
    assert talk(game) == ("Crew Shuttle", "Nobody has anything more to say.")


def test_talking_works_strapped_in_and_in_flight(monkeypatch):
    game = strap(talking(monkeypatch))
    depart(game)
    speaker = game.station_crew[0]
    assert talk(game)[1].startswith(f"{speaker['name']}, the {speaker['job']}, says: ")


def head_count(game):
    go(game, "command").perform("room.head_count", {})
    return [(row["text"], row["page"]) for row in ctx(game)["rows"]]


def test_the_head_count_lists_where_every_crew_member_is():
    game = aboard(HOP)
    sitting, coming, missed, jailed, celled, hurt = crew = only_crew(game, 6)
    seat(sitting, celled)
    coming["npc_goal"] = "board"
    missed["stays_behind"] = True
    jailed.update(in_jail=True, location=location_from_key(SECURITY_KEY))
    celled["in_jail"] = True
    hurt["limbs"] = {limb: 30 for limb in hurt["limbs"]}
    where = ["aboard", "on the way", "hasn't noticed the call", "in the station's jail", "in the shuttle's cell",
             "too hurt to move"]
    assert head_count(game) == [(f"{npc['name']} ({npc['job']}): {place}", place == "hasn't noticed the call")
                                for npc, place in zip(crew, where)]

    game.ui["panels"] = []
    go(game, "common")
    depart(strap(game))
    strap(game)
    where = ["aboard", "left behind", "left behind", "in the shuttle's cell", "in the shuttle's cell", "left behind"]
    assert head_count(game) == [(f"{npc['name']} ({npc['job']}): {place}", False) for npc, place in zip(crew, where)]


def test_paging_a_crew_member_who_missed_the_call_gets_them_aboard():
    game = aboard(HOP)
    only_crew(game, 14)
    captain_npc = crew(game, "Captain")
    captain_npc["stays_behind"] = True
    head_count(game)
    game.perform("panel.page", {"name": captain_npc["name"]})
    assert (captain_npc["npc_goal"], "stays_behind" in captain_npc) == ("board", False)
    assert last_message(game) == ("Head Count", f"You page {captain_npc['name']}. They drop what they are doing and "
                                                "head for Departures.")
    for _ in range(30):
        step_crew(game)
    game.ui["panels"] = []
    depart(strap(go(game, "common")))
    assert captain_npc in crew_aboard(game.station_crew)


def test_paging_needs_the_communication_array():
    game = aboard(HOP)
    missed = only_crew(game, 1)[0]
    missed["stays_behind"] = True
    game.player_data["station_power"]["system_levels"]["communication_array"] = 0
    head_count(game)
    game.perform("panel.page", {"name": missed["name"]})
    assert last_message(game) == ("No Signal", "The Communication Array is down. Nobody can be called.")
    assert (missed["npc_goal"], missed["stays_behind"]) == (None, True)


def test_only_the_crew_who_missed_the_call_can_be_paged_and_only_while_docked():
    game = aboard(HOP)
    sitting, missed = only_crew(game, 2)
    seat(sitting)
    missed["stays_behind"] = True
    head_count(game)
    lines = len(messages(game))
    for name in (sitting["name"], "Nobody At All"):
        game.perform("panel.page", {"name": name})
    assert (sitting["npc_goal"], len(messages(game))) == (None, lines)

    game.player_data["game_clock"]["elapsed_seconds"] = DEPARTS
    game.player_data["round"]["shuttle"]["state"] = "transit"
    game.perform("panel.page", {"name": missed["name"]})
    assert missed["npc_goal"] is None


def test_the_shuttle_bed_mends_limbs_fast_and_leaves_other_damage_alone():
    game = lie_down(aboard())
    assert last_message(game) == ("Bed", "You lie down to rest. Your limbs will mend while you stay in bed.")
    assert buttons(game)[1:] == [("Get Up", "room.lie_down"), ("Get up to leave the bed.", None)]
    player = game.player_data
    player["limbs"].update(head=50, left_leg=95)
    player["damage"].update(burn=20, poison=20, oxygen=20)
    credits, inventory = player["credits"], list(player["inventory"])
    tick_rest(game, 60)
    assert (player["limbs"]["head"], player["limbs"]["left_leg"]) == (50 + SHUTTLE_BED_HEAL_PER_MINUTE, 100)
    assert player["damage"] == {"burn": 20, "poison": 20, "oxygen": 20}
    assert (player["credits"], player["inventory"], player["resting"]) == (credits, inventory, True)


def test_getting_up_is_needed_to_leave_the_bed():
    game = lie_down(aboard())
    go(game, "common")
    assert (section(game), last_message(game)) == ("medical", ("Crew Shuttle", "Get up to leave the bed."))
    game.perform("room.lie_down", {})
    assert last_message(game) == ("Bed", "You get out of bed.")
    assert section(go(game, "common")) == "common"


@pytest.mark.parametrize("away", [
    lambda game: game.player_data["round"].update(section="common"),
    lambda game: game.player_data["round"].update(aboard=False),
    stowaway,
])
def test_leaving_the_medical_bay_stepping_off_or_a_fight_ends_the_rest(away):
    game = lie_down(aboard())
    game.player_data["limbs"]["head"] = 50
    away(game)
    tick_rest(game, 60)
    assert (game.player_data["resting"], game.player_data["limbs"]["head"]) == (False, 50)


def brew(game, *ingredients):
    add_ingredients(game, *ingredients)
    game.perform("panel.mix", {})
    return ctx(game)["result"]


def test_the_coffee_machine_brews_coffee_from_grounds_and_water():
    game = go(aboard(), "break_room")
    game.perform("room.coffee_machine", {})
    assert (panel(game)["template"], panel(game)["title"], listed(ctx(game)["ingredients"])) == (
        "mixer", "Coffee Machine", ["Coffee Grounds", "Water"])
    assert brew(game, "Water", "Water") == {"text": "The water runs through clear. It needs coffee grounds.",
                                            "tone": "warn"}
    assert brew(game, "Coffee Grounds") == {"text": "The grounds scorch on the hot plate. It needs water.",
                                            "tone": "warn"}
    assert game.player_data["inventory"] == []
    assert brew(game, "Coffee Grounds", "Water", "Water")["text"] == ("The machine gurgles and fills a cup. You take "
                                                                      "a coffee.")
    assert last_message(game) == ("Coffee Machine", "The machine is full.")
    (coffee,) = game.player_data["inventory"]
    assert (coffee["id"], coffee["category"], coffee["attributes"]["quenches"]) == (
        "drink_coffee", "Drink", DEFAULT_QUENCHES)


def test_coffee_drinks_like_any_other_drink():
    game = go(aboard(), "break_room")
    game.perform("room.coffee_machine", {})
    brew(game, "Coffee Grounds", "Water")
    game.player_data["needs"]["thirst"] = 80
    item_action(game, 0, "drink")
    assert (game.player_data["needs"]["thirst"], game.player_data["inventory"]) == (80 - DEFAULT_QUENCHES, [])


def test_the_coffee_machine_has_a_card_taped_to_it():
    game = go(aboard(), "break_room")
    game.perform("room.coffee_machine", {})
    game.perform("panel.recipes", {})
    assert (panel(game)["template"], panel(game)["title"]) == ("recipes", "Card Taped to the Coffee Machine")
    assert ctx(game)["sections"] == [{"title": "COFFEE", "recipes": [
        {"name": "Coffee", "ingredients": "Coffee Grounds, Water", "price": None,
         "desc": "A cup of hot black coffee from the shuttle's machine."}]}]


def scan_and_choose(game, label):
    go(go(game, "common"), "security").perform("room.scan_passengers", {})
    message = game.ui["choices"][0]["message"]
    choose(game, label)
    return message


def test_scanning_the_passengers_arrests_the_wanted_into_the_shuttles_cell(monkeypatch):
    fix_random(monkeypatch, jail, roll=0.99)
    game = aboard(GUARD)
    (chef,) = seated(game, "Chef")
    set_warrant(chef, "Brawling")
    message = scan_and_choose(game, "Arrest")
    assert message == (f"You scan the passengers and spot {chef['name']} (Chef).\nThey have an active warrant.\n"
                       "Charge: Brawling\n\nWhat do you do?")
    assert last_message(game) == ("Arrest", f"You arrest {chef['name']} and lock them in the shuttle's cell.\n"
                                            "Charge: Brawling")
    assert (is_jailed(chef), in_shuttle_cell(chef), chef in crew_aboard(game.station_crew)) == (True, True, True)
    assert labels(game)[1:4] == ["The Cell", f"{chef['name']} (Chef): Brawling", "Scan the Passengers"]


def test_letting_a_passenger_go_leaves_them_in_their_seat(monkeypatch):
    fix_random(monkeypatch, jail, roll=0.99)
    game = aboard(GUARD)
    (chef,) = seated(game, "Chef")
    set_warrant(chef, "Brawling")
    scan_and_choose(game, "Let Go")
    assert last_message(game) == ("Let Go", f"You look the other way. {chef['name']} stays in their seat.")
    assert not is_jailed(chef)


def test_a_scan_that_finds_nobody_says_so():
    game = go(aboard(CAPTAIN), "security")
    assert labels(game)[1:3] == ["The Cell", "The cell is empty."]
    game.perform("room.scan_passengers", {})
    assert last_message(game) == ("Scan the Passengers", "The scan turns up nobody to arrest.")


def test_a_passenger_who_cannot_pay_a_fine_goes_to_the_shuttles_cell(monkeypatch):
    fix_random(monkeypatch, jail, roll=0.99)
    game = go(aboard(GUARD), "security")
    (chef,) = seated(game, "Chef")
    chef.update(fine_amount=50, fine_reason="Littering", credits=0)
    game.perform("room.scan_passengers", {})
    assert (in_shuttle_cell(chef), last_message(game)[1].endswith("arrests them for non-payment.")) == (True, True)


def test_a_prisoner_in_the_shuttles_cell_is_not_released_when_their_time_runs_out():
    game = aboard(GUARD)
    celled, jailed = seated(game, "Chef")[0], crew(game, "Doctor")
    for prisoner in (celled, jailed):
        prisoner.update(in_jail=True, jail_release_at_seconds=0)
    jailed["location"] = security_room_location()
    tick_jail_releases(game)
    assert (is_jailed(celled), is_jailed(jailed)) == (True, False)


def test_the_stations_prisoners_ride_in_the_shuttles_cell():
    game = aboard(GUARD)
    doctor = crew(game, "Doctor")
    doctor.update(in_jail=True, jail_release_at_seconds=10 ** 6, location=security_room_location(),
                  warrant_reason="Smuggling")
    game.perform("room.strap", {})
    game.player_data["game_clock"]["elapsed_seconds"] = game.player_data["round"]["shuttle"]["until"]
    tick_round(game)
    game.perform("room.strap", {})
    assert f"{doctor['name']} (Doctor): Smuggling" in labels(go(game, "security"))


@pytest.mark.parametrize("job, watches", [(GUARD, True), (CAPTAIN, True), (HOP, False)])
def test_only_security_and_the_captain_watch_the_passengers_and_issue_warrants(job, watches):
    game = go(aboard(job), "command")
    (chef,) = seated(game, "Staff Assistant")
    shown = labels(game)
    assert ("Watch the Passengers" in shown, "Issue a Warrant" in shown) == (watches, watches)
    if not watches:
        lines = len(messages(game))
        for action, args in (("watch_passengers", {}), ("choose_suspect", {}),
                             ("issue_warrant", {"crew_name": chef["name"]})):
            game.perform(f"room.{action}", args)
        assert (len(messages(game)), game.ui["room_mode"], chef["warrant"]) == (lines, "menu", False)


def watch(game):
    game.perform("room.watch_passengers", {})
    return last_message(game)


def test_a_tell_only_ever_points_at_a_real_host(monkeypatch):
    game = go(aboard(GUARD, ANTAGONIST), "command")
    chef, doctor = seated(game, "Chef", "Doctor")

    fix_random(monkeypatch, shuttle)
    game.player_data["threats"] = []
    assert watch(game) == ("Watch the Passengers", shuttle.ODD_LINES[0].format(name=doctor["name"]))
    game.player_data["threats"] = [threat("Changeling", chef["name"], acts=1)]
    assert watch(game) == ("Watch the Passengers", shuttle.TELLS[0].format(name=chef["name"]))

    fix_random(monkeypatch, shuttle, roll=shuttle.TELL_CHANCE)
    assert watch(game) == ("Watch the Passengers", shuttle.INNOCENT_LINES[0].format(name=doctor["name"]))
    doctor["location"] = security_room_location()
    assert watch(game) == ("Watch the Passengers", shuttle.INNOCENT_LINES[0].format(name=chef["name"]))


def test_watching_needs_someone_in_the_seats_and_the_shuttle_docked():
    game = go(aboard(GUARD), "command")
    assert watch(game) == ("Watch the Passengers", "The seats are empty.")
    seated(game, "Chef")
    game.player_data["round"]["shuttle"]["state"] = "transit"
    lines = len(messages(game))
    game.perform("room.watch_passengers", {})
    assert ("Watch the Passengers" not in labels(game), len(messages(game))) == (True, lines)


def warrant_on(game, npc):
    game.perform("room.choose_suspect", {})
    assert f"{npc['name']} ({npc['job']})" in labels(game)
    game.perform("room.issue_warrant", {"crew_name": npc["name"]})


def test_a_warrant_on_the_host_and_a_scan_end_the_threat_before_the_shuttle_leaves(monkeypatch):
    fix_random(monkeypatch, jail, roll=0.99)
    game = go(aboard(GUARD, ANTAGONIST), "command")
    (chef,) = seated(game, "Chef")
    game.player_data["threats"] = [threat("Changeling", chef["name"], acts=1)]
    warrant_on(game, chef)
    assert (chef["warrant_reason"], chef["warrant_by_player"], game.ui["room_mode"]) == (
        "Suspicious behaviour aboard the shuttle", True, "menu")
    assert last_message(game) == ("Warrant Issued", f"Warrant issued for {chef['name']}.\n"
                                                    "Reason: Suspicious behaviour aboard the shuttle")
    scan_and_choose(game, "Arrest")
    assert (game.player_data["threats"][0]["fate"], chef["held"]) == ("found out and jailed before it could strike",
                                                                       True)


def test_a_warrant_on_an_innocent_jails_them_and_changes_nothing_else(monkeypatch):
    fix_random(monkeypatch, jail, roll=0.99)
    game = go(aboard(GUARD, ANTAGONIST), "command")
    chef, doctor = seated(game, "Chef", "Doctor")
    game.player_data["threats"] = [threat("Changeling", chef["name"], acts=1)]
    credits = game.player_data["credits"]
    warrant_on(game, doctor)
    scan_and_choose(game, "Arrest")
    assert (in_shuttle_cell(doctor), doctor.get("held"), game.player_data["threats"][0]["fate"]) == (True, None, None)
    assert game.player_data["credits"] == credits


def test_the_warrant_list_leaves_out_the_wanted_and_can_be_cancelled():
    game = go(aboard(GUARD), "command")
    game.perform("room.choose_suspect", {})
    assert labels(game)[-3:] == ["Nobody in the seats to put a warrant on.", "Cancel", "Back to the Common Area"]
    game.perform("room.choose_suspect", {})
    assert game.ui["room_mode"] == "menu"

    chef, doctor = seated(game, "Chef", "Doctor")
    set_warrant(chef, "Brawling")
    game.perform("room.choose_suspect", {})
    assert f"{chef['name']} (Chef)" not in labels(game) and f"{doctor['name']} (Doctor)" in labels(game)
    for name in (chef["name"], "Nobody At All"):
        game.perform("room.issue_warrant", {"crew_name": name})
    assert (chef["warrant_reason"], game.ui["room_mode"]) == ("Brawling", "warrant")
