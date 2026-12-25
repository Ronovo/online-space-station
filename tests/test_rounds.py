import pytest

from helpers import (
    CALL_AT,
    at,
    buttons,
    choose,
    crew,
    ctx,
    docked,
    fix_random,
    in_departures,
    last_message,
    messages,
    notes,
    reports,
    shift,
    stale_air,
    stowaway,
    tick_after,
)
from space_online.game.helper_methods import npc_movement
from space_online.game.helper_methods.jail import tick_jail_releases
from space_online.game.helper_methods.npc_movement import step_crew
from space_online.game.helper_methods.game_clock import get_elapsed_seconds
from space_online.game.helper_methods.oxygen_helper import DEATH_THRESHOLD
from space_online.game.helper_methods.rounds import (
    ALL_CLEAR_DELAY_SECONDS,
    ANTAGONIST,
    JOB_EVENT_INTERVAL_RANGE,
    SHIFT_END_RANGE_SECONDS,
    SHUTTLE_ARRIVAL_SECONDS,
    SHUTTLE_DOCKED_SECONDS,
    SHUTTLE_LOCKOUT_SECONDS,
    SHUTTLE_RECALLS_PER_SHIFT,
    SHUTTLE_TRANSIT_SECONDS,
    SHUTTLE_URGENT_ARRIVAL_SECONDS,
    call_for_red_alert,
    call_shuttle,
    kill_player,
    new_round,
    recall_shuttle,
    round_over,
    shuttle_call_blocked,
    shuttle_recall_blocked,
    shuttle_status,
    tick_round,
)
from space_online.game.maps.donut import BRIDGE_KEY, DEPARTURES_KEY, location_from_key


def shuttle(game):
    return game.player_data["round"]["shuttle"]


def outcome(game):
    return game.player_data["round"]["outcome"]


def test_a_round_ends_its_shift_at_a_time_picked_for_it():
    round_ = new_round(ANTAGONIST, "Chef")
    assert SHIFT_END_RANGE_SECONDS[0] <= round_["call_at"] <= SHIFT_END_RANGE_SECONDS[1]
    assert JOB_EVENT_INTERVAL_RANGE[0] <= round_["next_job_event_at"] <= JOB_EVENT_INTERVAL_RANGE[1]
    assert (round_["mode"], round_["job_at_start"], round_["duties_done"], round_["duties_missed"],
            round_["outcome"]) == (ANTAGONIST, "Chef", 0, 0, None)
    assert round_["shuttle"]["state"] == "idle"


def test_the_captain_calls_the_shuttle_when_the_shift_is_over():
    game = at(shift(), CALL_AT - 1, tick_round)
    assert (shuttle(game)["state"], shuttle_status(game.player_data)) == ("idle", None)
    at(game, CALL_AT, tick_round)
    assert (shuttle(game)["state"], shuttle(game)["until"]) == ("called", CALL_AT + SHUTTLE_ARRIVAL_SECONDS)
    message = (f"{crew(game, 'Captain')['name']} (Captain) has called the crew shuttle: the shift is over. "
               "It docks at Departures in 5m 0s.")
    assert last_message(game) == ("Crew Shuttle", message)
    assert notes(game)[-1] == message
    assert shuttle_status(game.player_data) == "Shuttle docks in 5m 0s"
    at(game, CALL_AT + SHUTTLE_ARRIVAL_SECONDS - 1, tick_round)
    assert (shuttle(game)["state"], shuttle_status(game.player_data)) == ("called", "Shuttle docks in 1s")


def test_central_command_calls_it_when_the_captain_cannot():
    game = shift()
    crew(game, "Captain")["in_jail"] = True
    at(game, CALL_AT, tick_round)
    assert last_message(game)[1].startswith("Central Command has called the crew shuttle")
    game = shift()
    game.station_crew.remove(crew(game, "Captain"))
    at(game, CALL_AT, tick_round)
    assert last_message(game)[1].startswith("Central Command has called the crew shuttle")


@pytest.mark.parametrize("resolved_at, called_at", [
    (600, SHIFT_END_RANGE_SECONDS[0]),
    (SHIFT_END_RANGE_SECONDS[0], SHIFT_END_RANGE_SECONDS[0] + ALL_CLEAR_DELAY_SECONDS),
])
def test_the_shuttle_is_called_once_the_threat_is_dealt_with_but_never_before_a_full_shift(resolved_at, called_at):
    game = shift()
    game.player_data["round"].update(resolved_at=resolved_at, call_at=SHIFT_END_RANGE_SECONDS[1])
    at(game, called_at - 1, tick_round)
    assert shuttle(game)["state"] == "idle"
    at(game, called_at, tick_round)
    captain = crew(game, "Captain")["name"]
    assert last_message(game)[1].startswith(
        f"{captain} (Captain) has called the crew shuttle: the threat to the station has been dealt with.")


def test_central_command_never_calls_for_the_all_clear_only_at_the_end_of_the_shift():
    game = shift()
    crew(game, "Captain")["in_jail"] = True
    game.player_data["round"].update(resolved_at=600, call_at=SHIFT_END_RANGE_SECONDS[1])
    at(game, SHIFT_END_RANGE_SECONDS[1] - 1, tick_round)
    assert shuttle(game)["state"] == "idle"
    at(game, SHIFT_END_RANGE_SECONDS[1], tick_round)
    assert last_message(game)[1].startswith("Central Command has called the crew shuttle: the shift is over.")


def test_nothing_calls_the_shuttle_in_the_first_minutes_of_a_shift():
    game = shift()
    game.player_data["round"]["call_at"] = 0
    at(game, SHUTTLE_LOCKOUT_SECONDS - 1, tick_round)
    assert shuttle(game)["state"] == "idle"
    assert shuttle_call_blocked(game.player_data) == (
        "Central Command won't release the shuttle this early in the shift. Try again in 1s.")
    assert not call_shuttle(game, "a whim")
    at(game, SHUTTLE_LOCKOUT_SECONDS, tick_round)
    assert shuttle(game)["state"] == "called"
    assert shuttle_call_blocked(game.player_data) == "The crew shuttle has already been called."


def test_a_player_captain_decides_when_the_shift_ends_until_central_command_steps_in():
    game = at(shift("Administration", "Captain"), CALL_AT, tick_round)
    game.player_data["round"]["resolved_at"] = 600
    at(game, SHIFT_END_RANGE_SECONDS[1] - 1, tick_round)
    assert shuttle(game)["state"] == "idle"
    at(game, SHIFT_END_RANGE_SECONDS[1], tick_round)
    assert last_message(game)[1].startswith("Central Command has called the crew shuttle: the shift has run long.")


def test_an_urgent_call_gets_the_shuttle_here_sooner():
    game = at(shift(), SHUTTLE_LOCKOUT_SECONDS - 1, tick_round)
    game.player_data["game_clock"]["elapsed_seconds"] = SHUTTLE_LOCKOUT_SECONDS
    assert call_shuttle(game, "the station is at Red alert", urgent=True, caller="Captain Ada")
    assert shuttle(game)["travel"] == SHUTTLE_URGENT_ARRIVAL_SECONDS
    assert last_message(game)[1] == ("Captain Ada has called the crew shuttle: the station is at Red alert. "
                                     "It docks at Departures in 3m 0s.")


def test_recalling_the_shuttle_before_it_is_halfway():
    game = at(shift(), CALL_AT, tick_round)
    game.player_data["round"]["call_at"] = 10 ** 6
    game.player_data["game_clock"]["elapsed_seconds"] = CALL_AT + SHUTTLE_ARRIVAL_SECONDS / 2 - 1
    assert recall_shuttle(game)
    assert last_message(game) == ("Crew Shuttle", "The crew shuttle has been recalled.")
    assert (shuttle(game)["state"], shuttle(game)["until"]) == ("idle", None)
    assert shuttle_call_blocked(game.player_data) == (
        "The shuttle was recalled and is still turning around. Try again in 5m 0s.")
    assert shuttle_recall_blocked(game.player_data) == "No shuttle is on its way here."
    assert not recall_shuttle(game)
    at(game, CALL_AT + SHUTTLE_ARRIVAL_SECONDS * 2, tick_round)
    assert shuttle_call_blocked(game.player_data) is None


def test_the_shuttle_cannot_be_recalled_past_halfway():
    game = at(shift(), CALL_AT, tick_round)
    game.player_data["game_clock"]["elapsed_seconds"] = CALL_AT + SHUTTLE_ARRIVAL_SECONDS / 2
    assert shuttle_recall_blocked(game.player_data) == (
        "The shuttle is past the halfway point. It can't be recalled now.")
    assert not recall_shuttle(game)
    assert shuttle(game)["state"] == "called"


def test_the_shuttle_can_be_recalled_once_a_shift():
    game = at(shift(), CALL_AT, tick_round)
    game.player_data["round"]["call_at"] = 10 ** 6
    assert recall_shuttle(game)
    assert shuttle(game)["recalls"] == 1
    game.player_data["game_clock"]["elapsed_seconds"] = CALL_AT + SHUTTLE_ARRIVAL_SECONDS
    assert call_shuttle(game, "a second try")
    assert shuttle_recall_blocked(game.player_data) == (
        "The shuttle has already been recalled this shift. Central Command won't turn it around again.")
    assert not recall_shuttle(game)
    assert shuttle(game)["state"] == "called"


def test_the_captain_calls_the_shuttle_urgently_at_red_alert_and_it_can_be_recalled():
    game = at(shift(), SHUTTLE_LOCKOUT_SECONDS - 1, tick_round)
    call_for_red_alert(game)
    assert shuttle(game)["state"] == "idle"
    game.player_data["game_clock"]["elapsed_seconds"] = SHUTTLE_LOCKOUT_SECONDS
    call_for_red_alert(game)
    assert (shuttle(game)["state"], shuttle(game)["travel"]) == ("called", SHUTTLE_URGENT_ARRIVAL_SECONDS)
    assert last_message(game)[1].startswith(
        f"{crew(game, 'Captain')['name']} (Captain) has called the crew shuttle: the station is at Red alert.")
    assert shuttle_recall_blocked(game.player_data) is None
    assert recall_shuttle(game)


def test_nobody_calls_the_shuttle_at_red_alert_when_the_captain_cannot():
    game = at(shift(), SHUTTLE_LOCKOUT_SECONDS, tick_round)
    crew(game, "Captain")["in_jail"] = True
    call_for_red_alert(game)
    assert (shuttle(game)["state"], messages(game)) == ("idle", [])
    game.station_crew.remove(crew(game, "Captain"))
    call_for_red_alert(game)
    assert (shuttle(game)["state"], messages(game)) == ("idle", [])
    at(game, CALL_AT, tick_round)
    assert last_message(game)[1].startswith("Central Command has called the crew shuttle: the shift is over.")


def test_nothing_calls_the_shuttle_at_red_alert_for_a_player_captain():
    game = at(shift("Administration", "Captain"), SHUTTLE_LOCKOUT_SECONDS, tick_round)
    crew(game, "Head of Personnel")["job"] = "Captain"
    call_for_red_alert(game)
    assert (shuttle(game)["state"], messages(game)) == ("idle", [])


def test_a_player_captains_recall_at_red_alert_stands_until_the_shift_runs_long():
    game = at(shift("Administration", "Captain"), SHUTTLE_LOCKOUT_SECONDS, tick_round)
    assert call_shuttle(game, "the Captain has ended the shift", urgent=True, caller="Ada (Captain)")
    game.player_data["game_clock"]["elapsed_seconds"] += 10
    assert recall_shuttle(game)
    at(game, shuttle(game)["blocked_until"], tick_round)
    call_for_red_alert(game)
    assert shuttle(game)["state"] == "idle"
    at(game, SHIFT_END_RANGE_SECONDS[1], tick_round)
    assert last_message(game)[1].startswith("Central Command has called the crew shuttle: the shift has run long.")


def test_a_call_that_is_due_while_the_shuttle_turns_around_says_when_it_will_come():
    game = at(shift("Administration", "Captain"), SHIFT_END_RANGE_SECONDS[1] - 60, tick_round)
    assert call_shuttle(game, "the Captain has ended the shift")
    assert recall_shuttle(game)
    at(game, SHIFT_END_RANGE_SECONDS[1] - 1, tick_round)
    assert last_message(game)[1] == "The crew shuttle has been recalled."
    at(game, SHIFT_END_RANGE_SECONDS[1], tick_round)
    assert last_message(game) == ("Crew Shuttle", "Central Command wants the shuttle; it can be called in 4m 0s.")
    lines = len(messages(game))
    at(game, SHIFT_END_RANGE_SECONDS[1] + 1, tick_round)
    assert len(messages(game)) == lines
    at(game, SHIFT_END_RANGE_SECONDS[1] + 4 * 60, tick_round)
    assert last_message(game)[1].startswith("Central Command has called the crew shuttle: the shift has run long.")


def test_departures_is_by_the_junction_and_says_where_the_shuttle_is():
    game = shift()
    game.player_data["location"] = {"x": 1, "y": 0}
    assert game.view()["screen"]["grid"][1][0] == {"label": "Departures", "action": "game.enter_room",
                                                   "args": {"room_key": DEPARTURES_KEY}}
    game.perform("game.enter_room", {"room_key": DEPARTURES_KEY})
    assert buttons(game) == [("No shuttle has been called. The Captain calls it from the Bridge.", None),
                             ("Vending Machine", "room.vending_machine")]
    game.perform("room.board", {})
    assert not game.player_data["round"]["aboard"]
    at(game, CALL_AT, tick_round)
    assert buttons(game) == [("Shuttle docks in 5m 0s", None), ("Vending Machine", "room.vending_machine")]


def test_board_the_shuttle_joins_the_lounge_menu_only_once_the_shuttle_is_in():
    game = in_departures(shift())
    assert [action for _, action in buttons(game)] == [None, "room.vending_machine"]
    at(game, CALL_AT, tick_round)
    assert [action for _, action in buttons(game)] == [None, "room.vending_machine"]
    docked(game)
    assert [action for _, action in buttons(game)] == [None, "room.board", "room.vending_machine"]


def test_the_crew_board_as_the_shuttle_comes_and_the_jailed_are_marched_aboard(monkeypatch):
    fix_random(monkeypatch, npc_movement, roll=0.99)
    game = in_departures(shift())
    chef, assistant = (crew(game, job) for job in ("Chef", "Staff Assistant"))
    at(game, CALL_AT, tick_round)
    assert (assistant["npc_goal"], chef["npc_goal"]) == ("board", None)
    assert recall_shuttle(game)
    assert assistant["npc_goal"] is None

    game = docked(in_departures(shift()))
    chef, miner = (crew(game, job) for job in ("Chef", "Miner"))
    assert chef["npc_goal"] == "board"
    miner["in_jail"] = True
    chef["npc_goal"] = None
    for _ in range(20):
        step_crew(game)
    game.perform("room.board", {})
    game.perform("room.strap", {})
    at(game, CALL_AT + SHUTTLE_ARRIVAL_SECONDS + SHUTTLE_DOCKED_SECONDS, tick_round)
    size = len(game.station_crew)
    assert last_message(game) == ("Crew Shuttle", f"The shuttle pulls away from the station with {size - 1} of the "
                                                  f"{size} crew aboard. Central Command in 1m 0s.")
    assert miner["location"] == location_from_key(DEPARTURES_KEY)


def test_boarding_the_docked_shuttle_and_riding_it_to_central_command():
    game = docked(in_departures(shift()))
    assert last_message(game) == ("Crew Shuttle", "The crew shuttle has docked at Departures. It leaves in 2m 0s. "
                                                  "Board it there.")
    assert buttons(game) == [("Shuttle leaves in 2m 0s", None), ("Board the Shuttle", "room.board"),
                             ("Vending Machine", "room.vending_machine")]
    game.perform("room.board", {})
    screen = game.view()["screen"]
    assert (screen["title"], screen["heading"]) == ("Crew Shuttle", "Crew Shuttle Common Area")
    assert buttons(game) == [("Shuttle leaves in 2m 0s", None), ("Strap In", "room.strap"),
                             ("Talk to the Crew", "room.talk_to_crew"), ("Go to Medical Bay", "room.go_to"),
                             ("Go to Break Room", "room.go_to"), ("Step Off the Shuttle", "room.step_off")]
    assert notes(game)[-1] == "Boarded the crew shuttle."
    game.perform("room.strap", {})

    at(game, CALL_AT + SHUTTLE_ARRIVAL_SECONDS + SHUTTLE_DOCKED_SECONDS, tick_round)
    assert last_message(game) == ("Crew Shuttle", f"The shuttle pulls away from the station with 0 of the "
                                                  f"{len(game.station_crew)} crew aboard. Central Command in 1m 0s.")
    assert buttons(game) == [("Central Command in 1m 0s", None), ("Unstrap", "room.strap"),
                             ("Talk to the Crew", "room.talk_to_crew"), ("Unstrap to get up.", None)]
    game.perform("room.strap", {})
    game.perform("room.step_off", {})
    assert game.player_data["round"]["aboard"]
    assert not round_over(game.player_data)

    at(game, CALL_AT + SHUTTLE_ARRIVAL_SECONDS + SHUTTLE_DOCKED_SECONDS + SHUTTLE_TRANSIT_SECONDS, tick_round)
    assert outcome(game) == {"survived": True, "cause": "reached Central Command",
                             "seconds": get_elapsed_seconds(game.player_data)}


def test_aboard_the_shuttle_you_can_only_step_back_off():
    game = docked(in_departures(shift()))
    game.perform("room.board", {})
    game.perform("room.exit", {})
    assert last_message(game) == ("Crew Shuttle", "You are aboard the shuttle. Step off it first.")
    logged = reports(game)
    game.perform("room.toggle_door", {})
    assert reports(game) == logged
    game.perform("room.step_off", {})
    assert not game.player_data["round"]["aboard"]
    game.perform("room.exit", {})
    assert game.player_data["location"] == {"x": 1, "y": 0}


def test_missing_the_shuttle_means_being_left_behind_even_in_a_peaceful_round():
    game = docked(shift(mode="peaceful"))
    at(game, CALL_AT + SHUTTLE_ARRIVAL_SECONDS + SHUTTLE_DOCKED_SECONDS, tick_round)
    assert (outcome(game)["survived"], outcome(game)["cause"]) == (False, "left behind when the shuttle departed")
    assert round_over(game.player_data)


def test_a_prisoner_rides_in_the_shuttles_cell_and_still_reaches_central_command():
    game = docked(shift())
    game.player_data.update(in_jail=True, jail_release_at_seconds=CALL_AT + SHUTTLE_ARRIVAL_SECONDS + 150)
    limbs = dict(game.player_data["limbs"])
    departs = CALL_AT + SHUTTLE_ARRIVAL_SECONDS + SHUTTLE_DOCKED_SECONDS
    at(game, departs, tick_round)
    player = game.player_data
    assert (player["in_jail"], player["round"]["aboard"], shuttle(game)["state"]) == (True, True, "transit")
    assert (player["location"], player["round"]["section"]) == (location_from_key(DEPARTURES_KEY), "security")
    assert ("Crew Shuttle", "Security marches you aboard the shuttle in cuffs and locks you in its cell.",
            "info") in game._messages
    assert player["limbs"] == limbs

    game.player_data["game_clock"]["elapsed_seconds"] = departs + 40
    assert game.view()["screen"]["heading"] == "Crew Shuttle Security"
    assert buttons(game) == [("Central Command in 20s", None), ("The Cell", None), ("The cell is empty.", None),
                             ("You are locked in the cell.", None)]
    for action, args in (("room.exit", {}), ("room.go_to", {"section": "common"})):
        game.perform(action, args)
        assert (last_message(game), player["round"]["section"]) == (("Crew Shuttle", "You are locked in the cell."),
                                                                    "security")
    game.perform("room.scan_passengers", {})
    assert last_message(game) == ("Crew Shuttle", "You are locked in the cell.")
    tick_jail_releases(game)
    assert (player["in_jail"], player["location"]) == (True, location_from_key(DEPARTURES_KEY))

    at(game, departs + SHUTTLE_TRANSIT_SECONDS, tick_round)
    assert (outcome(game)["survived"], outcome(game)["cause"]) == (True, "reached Central Command")


def test_the_shuttle_does_not_arrive_in_the_middle_of_a_fight():
    game = docked(in_departures(shift()))
    game.perform("room.board", {})
    at(game, CALL_AT + SHUTTLE_ARRIVAL_SECONDS + SHUTTLE_DOCKED_SECONDS, tick_round)
    stowaway(game)
    at(game, 10 ** 6, tick_round)
    assert not round_over(game.player_data)
    game.player_data["fight"] = None
    at(game, 10 ** 6, tick_round)
    assert outcome(game)["survived"]


def test_nothing_happens_once_the_round_is_over():
    game = docked(shift())
    game.player_data["location"] = {"x": 0, "y": 0}
    at(game, CALL_AT + SHUTTLE_ARRIVAL_SECONDS + SHUTTLE_DOCKED_SECONDS, tick_round)
    over = dict(outcome(game))
    elapsed = get_elapsed_seconds(game.player_data)
    tick_after(game, 600)
    assert get_elapsed_seconds(game.player_data) == elapsed
    at(game, 10 ** 6, tick_round)
    game.perform("game.move", {"direction": "north"})
    assert (outcome(game), game.player_data["location"]) == (over, {"x": 0, "y": 0})


def test_nobody_dies_in_a_peaceful_round():
    game = shift()
    assert not kill_player(game, "a bad day")
    assert not round_over(game.player_data)


@pytest.mark.parametrize("mode", ["antagonist", "career"])
def test_dying_ends_the_round(mode):
    game = shift(mode=mode)
    game.player_data["fight"] = {"kind": "threat"}
    assert kill_player(game, "killed by the Wizard")
    assert (outcome(game)["survived"], outcome(game)["cause"]) == (False, "killed by the Wizard")
    assert game.player_data["fight"] is None


def test_running_out_of_oxygen_kills_outside_a_peaceful_round():
    game = stale_air(shift(mode="antagonist"))
    game.player_data["threats"] = []
    game.player_data["damage"]["oxygen"] = DEATH_THRESHOLD - 1
    game.check_life_support_status(600)
    assert (outcome(game)["survived"], outcome(game)["cause"]) == (False, "died when the oxygen ran out")


def captains_station(game):
    game.player_data["location"] = location_from_key(BRIDGE_KEY)
    game.ui["room_mode"] = "captain_station"
    return game


def test_a_player_captain_calls_and_recalls_the_shuttle_from_the_bridge():
    game = captains_station(shift("Administration", "Captain"))
    assert ("Call Crew Shuttle", "room.call_shuttle") in buttons(game)
    game.perform("room.call_shuttle", {})
    assert last_message(game)[1].startswith("Central Command won't release the shuttle this early")
    game.perform("room.recall_shuttle", {})
    assert last_message(game) == ("Crew Shuttle", "No shuttle is on its way here.")

    game.player_data["game_clock"]["elapsed_seconds"] = SHUTTLE_LOCKOUT_SECONDS
    game.perform("room.call_shuttle", {})
    assert game.view()["choice"]["buttons"] == ["Call It", "Not Yet"]
    choose(game, "Not Yet")
    assert shuttle(game)["state"] == "idle"
    game.perform("room.call_shuttle", {})
    choose(game, "Call It")
    assert (shuttle(game)["state"], shuttle(game)["travel"]) == ("called", SHUTTLE_ARRIVAL_SECONDS)
    assert last_message(game)[1].startswith("Ada (Captain) has called the crew shuttle: the Captain has ended the shift.")
    assert ("Recall Crew Shuttle", "room.recall_shuttle") in buttons(game)
    game.perform("room.recall_shuttle", {})
    assert game.view()["choice"]["buttons"] == ["Recall It", "Not Yet"]
    choose(game, "Not Yet")
    assert shuttle(game)["state"] == "called"
    game.perform("room.recall_shuttle", {})
    choose(game, "Recall It")
    assert (shuttle(game)["state"], last_message(game)[1]) == ("idle", "The crew shuttle has been recalled.")


def test_a_shuttle_that_cannot_be_recalled_shows_why_where_the_button_was():
    game = captains_station(shift("Administration", "Captain"))
    game.player_data["game_clock"]["elapsed_seconds"] = SHUTTLE_LOCKOUT_SECONDS
    shuttle(game)["recalls"] = SHUTTLE_RECALLS_PER_SHIFT
    assert call_shuttle(game, "a whim")
    blocked = "The shuttle has already been recalled this shift. Central Command won't turn it around again."
    assert (blocked, None) in buttons(game)
    assert not any(action in ("room.call_shuttle", "room.recall_shuttle") for _, action in buttons(game))
    game.perform("room.recall_shuttle", {})
    assert (last_message(game), game.ui["choices"]) == (("Crew Shuttle", blocked), [])


def test_a_recall_confirmed_too_late_says_so():
    game = captains_station(shift("Administration", "Captain"))
    game.player_data["game_clock"]["elapsed_seconds"] = SHUTTLE_LOCKOUT_SECONDS
    assert call_shuttle(game, "a whim")
    game.perform("room.recall_shuttle", {})
    game.player_data["game_clock"]["elapsed_seconds"] += SHUTTLE_ARRIVAL_SECONDS / 2
    choose(game, "Recall It")
    assert shuttle(game)["state"] == "called"
    assert last_message(game) == ("Crew Shuttle", "The shuttle is past the halfway point. It can't be recalled now.")


def test_a_call_confirmed_after_the_shuttle_was_called_says_so():
    game = captains_station(shift("Administration", "Captain"))
    game.player_data["game_clock"]["elapsed_seconds"] = SHUTTLE_LOCKOUT_SECONDS
    game.perform("room.call_shuttle", {})
    assert call_shuttle(game, "a whim")
    choose(game, "Call It")
    assert last_message(game) == ("Crew Shuttle", "The crew shuttle has already been called.")


def test_only_the_captain_can_call_the_shuttle():
    game = captains_station(shift("Administration", "Head of Personnel"))
    game.player_data["game_clock"]["elapsed_seconds"] = SHUTTLE_LOCKOUT_SECONDS
    game.perform("room.call_shuttle", {})
    game.perform("room.recall_shuttle", {})
    assert (game.ui["choices"], messages(game)) == ([], [])


def test_station_status_reports_the_shuttle():
    game = at(shift("Administration", "Captain"), SHIFT_END_RANGE_SECONDS[1], tick_round)
    game.open_panel("station_status")
    alerts = [alert["text"] for alert in ctx(game)["alerts"]]
    assert "Crew shuttle: Shuttle docks in 5m 0s" in alerts
    assert not any(text.startswith("Station alert level") for text in alerts)
