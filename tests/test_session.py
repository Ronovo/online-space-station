import json

import pytest

from helpers import (
    at_atmospherics_station,
    board_shuttle,
    change_job,
    crew,
    ctx,
    drain,
    fix_random,
    in_room,
    last_message,
    messages,
    new_game,
    notes,
    open_station,
    panel,
    reports,
    suffocate,
    tick_after,
)
from space_online.game import main
from space_online.game.helper_methods import game_clock, gas_mix, jail, player_movement, ui_panels
from space_online.game.helper_methods.rounds import ANTAGONIST, CAREER, SHUTTLE_LOCKOUT_SECONDS, kill_player, round_over
from space_online.game.helper_methods.oxygen_helper import OXYGEN_DEATH_TITLE, POST_DEATH_OXYGEN
from space_online.game.helper_methods.power_constants import fault_system
from space_online.game.main import MAX_NOTES
from space_online.game.maps import donut
from space_online.game.maps.donut import (
    BAR_KEY,
    BRIDGE_KEY,
    MEDBAY_KEY,
    QUARTERS_KEY,
    SECURITY_KEY,
    location_from_key,
)

QUIET_TILE = {"x": 2, "y": 5}
QUARTERS_LOCATION = location_from_key(QUARTERS_KEY)


@pytest.fixture(autouse=True)
def no_hallway_events(monkeypatch):
    monkeypatch.setattr(player_movement, "maybe_trigger_hallway_event", lambda game: None)


def quiet(game):
    """Park every wandering NPC on one tile away from the tests, so nobody passes the player by chance."""
    for npc in game.station_crew:
        if npc["job"] == "Staff Assistant":
            npc["location"] = dict(QUIET_TILE)
    return game


def on_tile(game, x, y):
    game.player_data["location"] = {"x": x, "y": y}
    return game


def step_north(game):
    game.perform("game.move", {"direction": "north"})


def message_texts(game):
    return [message for _, message in messages(game)]


def grid_labels(view):
    return {cell["label"]: (row, col, cell["action"], cell["args"])
            for row, cells in enumerate(view["screen"]["grid"]) for col, cell in enumerate(cells) if cell}


def test_the_hallway_shows_the_ways_on_and_the_doors_here():
    view = on_tile(quiet(new_game()), 0, 0).view()
    assert view["screen"]["type"] == "hallway"
    assert view["screen"]["coords"] == "Location: 0 North, 0 East"
    assert grid_labels(view) == {
        "Go North": (0, 1, "game.move", {"direction": "north"}),
        "Go East": (1, 2, "game.move", {"direction": "east"}),
        "Quarters": (2, 1, "game.enter_room", {"room_key": QUARTERS_KEY}),
    }


def test_walking_the_hallway():
    game = on_tile(quiet(new_game()), 0, 0)
    game.perform("game.move", {"direction": "north"})
    assert game.player_data["location"] == {"x": 1, "y": 0}
    game.perform("game.move", {"direction": "east"})
    assert game.player_data["location"] == {"x": 1, "y": 0}
    assert drain(game) == [{"title": "Error", "message": "You can't go that way!", "kind": "error"}]
    game.perform("game.move", {"direction": "up"})
    assert game.player_data["location"] == {"x": 1, "y": 0}
    assert drain(game) == []


def test_no_walking_inside_a_room_or_with_a_panel_open():
    game = quiet(new_game())
    game.perform("game.move", {"direction": "north"})
    assert game.player_data["location"] == QUARTERS_LOCATION
    on_tile(game, 0, 0).perform("game.character_sheet", {})
    game.perform("game.move", {"direction": "north"})
    assert game.player_data["location"] == {"x": 0, "y": 0}


def test_walking_never_steps_onto_a_room_door():
    game = new_game()
    for room_key, room in donut.ROOMS.items():
        hx, hy = room.hallway
        room = donut.location_from_key(room_key)
        for direction, (dx, dy) in donut.DIRECTION_STEPS.items():
            if (hx + dx, hy + dy) == (room["x"], room["y"]):
                game.player_data["location"] = {"x": hx, "y": hy}
                game.perform("game.move", {"direction": direction})
                assert game.player_data["location"] == {"x": hx, "y": hy}


def test_entering_and_leaving_a_room():
    game = on_tile(quiet(new_game()), 0, 3)
    game.perform("game.enter_room", {"room_key": BAR_KEY})
    assert game.location_key() == BAR_KEY
    assert game.view()["screen"]["type"] == "room"
    game.perform("room.exit", {})
    assert game.player_data["location"] == {"x": 0, "y": 3}


@pytest.mark.parametrize("room_key", donut.ROOMS)
def test_the_button_on_the_tile_before_a_rooms_door_enters_it(room_key):
    room = donut.ROOMS[room_key]
    game = on_tile(quiet(new_game()), *room.hallway)
    row, col = room.button
    assert game.view()["screen"]["grid"][row][col] == {
        "label": room.name, "action": "game.enter_room", "args": {"room_key": room_key}}
    game.perform("game.enter_room", {"room_key": room_key})
    assert game.location_key() == room_key


@pytest.mark.parametrize("where, panel_open", [((0, 0), False), ((0, 3), True)])
def test_only_the_door_in_front_of_you_opens_and_only_with_no_panel_open(where, panel_open):
    game = on_tile(quiet(new_game()), *where)
    if panel_open:
        game.open_panel("character_sheet")
    game.perform("game.enter_room", {"room_key": BAR_KEY})
    assert game.player_data["location"] == {"x": where[0], "y": where[1]}


def test_entering_a_room_from_inside_another_does_nothing():
    game = quiet(new_game())
    game.perform("game.enter_room", {"room_key": BAR_KEY})
    assert game.player_data["location"] == QUARTERS_LOCATION


def test_a_locked_door_keeps_you_out():
    game = on_tile(quiet(new_game()), 0, 3)
    game.ship_map[BAR_KEY]["locked"] = True
    game.perform("game.enter_room", {"room_key": BAR_KEY})
    assert game.player_data["location"] == {"x": 0, "y": 3}
    assert message_texts(game) == ["The Bar door is locked."]


def test_a_locked_door_does_not_keep_the_player_in():
    game = new_game()
    game.player_data["location"] = donut.location_from_key(MEDBAY_KEY)
    game.ship_map[MEDBAY_KEY]["locked"] = True
    game.perform("room.exit", {})
    assert game.player_data["location"] == donut.location_from_tile(donut.ROOMS[MEDBAY_KEY].hallway)


def test_save_and_exit_goes_home_unless_a_panel_is_open():
    game = new_game()
    game.open_panel("character_sheet")
    game.perform("game.save_and_exit", {})
    assert game.view()["redirect"] is None
    game.perform("game.close_panel", {})
    game.perform("game.save_and_exit", {})
    assert game.view()["redirect"] == "home"


def test_a_pending_choice_blocks_everything_but_answering_it(monkeypatch):
    picked = []
    monkeypatch.setitem(ui_panels.CHOICE_HANDLERS, "test_pick", lambda game, **args: picked.append(args))
    game = on_tile(quiet(new_game()), 0, 0)
    game.ask("Pick", "Which one?", [("This", "test_pick", {"n": 1}), ("Nothing", None, None)])
    choice = game.view()["choice"]
    assert (choice["title"], choice["message"], choice["buttons"]) == ("Pick", "Which one?", ["This", "Nothing"])
    game.perform("game.move", {"direction": "north"})
    assert game.player_data["location"] == {"x": 0, "y": 0}
    game.perform("game.choose", {"id": "stale", "index": 0})
    assert picked == [] and game.ui["choices"]
    game.perform("game.choose", {"id": choice["id"], "index": 0})
    assert picked == [{"n": 1}]
    assert game.view()["choice"] is None


def test_a_button_without_a_handler_just_closes_the_choice():
    game = new_game()
    game.ask("Note", "Done.", [("OK", None, None)])
    game.perform("game.choose", {"id": game.ui["choices"][0]["id"], "index": 0})
    assert game.ui["choices"] == []
    game.perform("game.choose", {"id": "none left", "index": 0})
    assert drain(game) == []


@pytest.mark.swallows_errors
@pytest.mark.parametrize("action, args", [("game.move", {}), ("game.enter_room", "not a dict")])
def test_unusable_arguments_are_refused(action, args):
    game = on_tile(quiet(new_game()), 0, 0)
    game.perform(action, args)
    assert drain(game) == [{"title": "Error", "message": "That action could not be completed.", "kind": "error"}]


@pytest.mark.swallows_errors
def test_a_choice_index_that_is_not_a_number_is_refused():
    game = on_tile(quiet(new_game()), 0, 0)
    game.ask("Pick", "?", [("OK", None, None)])
    game.perform("game.choose", {"id": game.ui["choices"][0]["id"], "index": "first"})
    assert drain(game) == [{"title": "Error", "message": "That action could not be completed.", "kind": "error"}]


@pytest.mark.parametrize("action", ["game.fly", "game", "nonsense.move", "panel.inventory", "room.exit"])
def test_actions_that_do_not_apply_do_nothing(action):
    game = on_tile(quiet(new_game()), 0, 0)
    game.perform(action, {})
    assert (game.player_data["location"], game.ui["panels"], drain(game)) == ({"x": 0, "y": 0}, [], [])


def test_panels_stack_and_close():
    game = new_game()
    game.add_note("Woke up.")
    game.perform("game.character_sheet", {})
    sheet = panel(game)
    assert (sheet["type"], sheet["title"], sheet["ctx"]["name"], sheet["ctx"]["notes_count"]) == (
        "character_sheet", "Character Sheet", "Ada", 1)
    for action, panel_type in (("notes", "notes"), ("holdings", "holdings"), ("inventory", "inventory")):
        game.perform(f"panel.{action}", {})
        assert panel(game)["type"] == panel_type
        game.perform("game.close_panel", {})
    assert panel(game)["type"] == "character_sheet"
    game.perform("panel.notes", {})
    assert [note["text"] for note in ctx(game)["notes"]] == ["Woke up."]


@pytest.mark.parametrize("opener", ["character_sheet", "duties", "pda", "hands"])
def test_a_panel_asked_for_twice_opens_once(opener):
    game = new_game(pda="left")
    for _ in range(2):
        game.perform(f"game.{opener}", {})
    assert [opened["type"] for opened in game.ui["panels"]] == [opener]


def test_the_character_sheet_tones_damage_and_limbs():
    game = new_game()
    game.player_data["damage"]["burn"] = 45
    game.player_data["limbs"]["left_leg"] = 30
    game.player_data["stock_holdings"] = {"NOVA": 3}
    game.perform("game.character_sheet", {})
    context = ctx(game)
    assert context["damage"][0] == {"name": "Burn", "value": 45, "tone": "warn", "effect": "Moderate"}
    assert context["damage"][1]["effect"] is None
    assert {"name": "Left Leg", "health": 30, "tone": "bad"} in context["limbs"]
    assert context["damage_health"] == 85
    assert context["holdings_count"] == 1
    game.perform("panel.holdings", {})
    assert ctx(game) == {"holdings": [("NOVA", 3)]}


def test_room_actions_wait_until_the_panels_are_closed():
    game = on_tile(quiet(new_game()), 0, 3)
    game.perform("game.enter_room", {"room_key": BAR_KEY})
    game.open_panel("character_sheet")
    game.perform("room.exit", {})
    assert game.location_key() == BAR_KEY


def test_a_panel_with_nothing_left_to_show_closes_itself(monkeypatch):
    monkeypatch.setitem(ui_panels.PANELS, "emptied", {"title": "Emptied", "context": lambda game, state: None})
    game = new_game()
    game.open_panel("character_sheet")
    game.open_panel("emptied")
    game.open_panel("not a panel")
    assert panel(game)["type"] == "character_sheet"
    assert [opened["type"] for opened in game.ui["panels"]] == ["character_sheet"]


def with_broken_panel(monkeypatch, error):
    """A game with a panel that raises error when drawn, open over the character sheet."""
    def broken(game, state):
        raise error("cannot draw this")

    monkeypatch.setitem(ui_panels.PANELS, "broken", {"title": "Broken", "context": broken})
    game = new_game()
    game.open_panel("character_sheet")
    game.open_panel("broken")
    drain(game)
    return game


@pytest.mark.swallows_errors
@pytest.mark.parametrize("error", [KeyError, TypeError, ValueError, IndexError])
def test_a_panel_that_cannot_be_drawn_closes_and_says_so_in_the_same_view(monkeypatch, caplog, error):
    game = with_broken_panel(monkeypatch, error)
    view = game.view()
    line = {"title": "Error", "message": "That screen could not be shown.", "kind": "error"}
    assert (view["panel"]["type"], [opened["type"] for opened in game.ui["panels"]]) == (
        "character_sheet", ["character_sheet"])
    assert (drain(game), view["log"][0]["text"]) == ([line], line["message"])
    assert "Panel 'broken' could not be shown" in caplog.text


def test_a_panel_that_breaks_any_other_way_is_not_hidden(monkeypatch):
    game = with_broken_panel(monkeypatch, RuntimeError)
    with pytest.raises(RuntimeError):
        game.view()
    assert [opened["type"] for opened in game.ui["panels"]] == ["character_sheet", "broken"]


def at_the_jail_console(**game_options):
    return open_station(in_room(SECURITY_KEY, "Security", "Security Guard", **game_options), "security_station",
                        "view_jail")


def test_a_station_panel_closes_once_the_player_is_somewhere_else():
    game = at_the_jail_console()
    assert panel(game)["type"] == "jail"
    game.player_data["location"] = dict(QUIET_TILE)
    assert (panel(game), game.ui["panels"]) == (None, [])


def test_a_station_question_is_withdrawn_once_the_player_is_somewhere_else():
    game = in_room(BRIDGE_KEY, "Administration", "Captain")
    game.player_data["game_clock"]["elapsed_seconds"] = SHUTTLE_LOCKOUT_SECONDS
    open_station(game, "captain_station", "call_shuttle")
    asked = game.view()["choice"]
    assert asked["title"] == "Call Crew Shuttle"
    game.player_data["location"] = dict(QUIET_TILE)
    game.perform("game.choose", {"id": asked["id"], "index": 0})
    assert (game.view()["choice"], game.player_data["round"]["shuttle"]["state"]) == (None, "idle")


def test_a_question_asked_from_a_station_panel_is_withdrawn_with_the_station():
    game = at_atmospherics_station("air_monitor")
    air = gas_mix.total_moles(game.player_data["atmos"]["air"])
    game.perform("panel.vent", {})
    asked = game.view()["choice"]
    assert asked["title"] == "Vent the Station"
    change_job(game, "Bartender")
    game.perform("game.choose", {"id": asked["id"], "index": 0})
    assert (game.view()["choice"], gas_mix.total_moles(game.player_data["atmos"]["air"])) == (None, air)


@pytest.mark.swallows_errors
def test_a_panel_opened_by_a_station_action_that_then_fails_is_still_the_stations(monkeypatch):
    def open_then_fail(game, state, args):
        game.open_panel("character_sheet")
        raise KeyError("broken")

    monkeypatch.setitem(ui_panels.PANEL_ACTIONS, ("jail", "open_then_fail"), open_then_fail)
    game = at_the_jail_console()
    game.perform("panel.open_then_fail", {})
    assert panel(game)["type"] == "character_sheet"
    change_job(game, "Bartender")
    assert panel(game) is None


def test_replacing_and_closing_panels():
    game = new_game()
    game.replace_panel("notes")
    game.replace_panel("holdings")
    assert [opened["type"] for opened in game.ui["panels"]] == ["holdings"]
    game.close_panel("notes")
    assert game.top_panel()["type"] == "holdings"
    game.close_panel("holdings")
    game.close_panel()
    assert game.top_panel() is None


def test_messages_go_to_the_station_log_newest_first_and_read_as_new_for_a_while():
    game = new_game()
    game.player_data["game_clock"]["elapsed_seconds"] = 125
    game.alert("Power", "Low", "warning")
    game.player_data["game_clock"]["elapsed_seconds"] = 130
    game.alert("Door", "Locked")
    assert game.view()["log"] == [
        {"time": "2m", "title": "Door", "text": "Locked", "kind": "info", "new": True},
        {"time": "2m", "title": "Power", "text": "Low", "kind": "warning", "new": True},
    ]
    game.player_data["game_clock"]["elapsed_seconds"] = 125 + main.LOG_NEW_SECONDS
    assert [line["new"] for line in game.view()["log"]] == [True, False]


def test_the_station_log_keeps_only_its_newest_lines():
    game = new_game()
    for number in range(main.MAX_LOG_LINES + 5):
        game.alert("Line", str(number))
    log = game.player_data["log"]
    assert (len(log), log[0]["text"], log[-1]["text"]) == (main.MAX_LOG_LINES, "5", str(main.MAX_LOG_LINES + 4))


def test_notes_keep_only_the_newest():
    game = new_game()
    for n in range(MAX_NOTES + 5):
        game.add_note(f"note {n}")
    kept = game.player_data["notes"]
    assert len(kept) == MAX_NOTES
    assert kept[-1]["text"] == f"note {MAX_NOTES + 4}"


@pytest.mark.parametrize("note, noted", [
    ({}, []),
    ({"note": True}, ["Locked."]),
    ({"note": "Found the door locked."}, ["Found the door locked."]),
])
def test_a_log_line_leaves_a_note_only_when_asked_in_its_own_words_or_others(note, noted):
    game = new_game()
    game.alert("Door", "Locked.", **note)
    assert (drain(game), notes(game)) == ([{"title": "Door", "message": "Locked.", "kind": "info"}], noted)


def test_the_status_bar_shows_the_players_health():
    game = new_game()
    assert (game.view()["status"]["health"], game.view()["status"]["health_tone"]) == (100, "ok")
    game.player_data["limbs"] = {limb: 30 for limb in game.player_data["limbs"]}
    assert (game.view()["status"]["health"], game.view()["status"]["health_tone"]) == (30, "bad")


def test_game_ticks_renders_and_saves_as_json():
    game = tick_after(new_game(), 5)
    assert game.player_data["game_clock"]["elapsed_seconds"] >= 5
    view = game.view()
    assert view["title"] == "Your Quarters"
    assert view["redirect"] is None
    json.dumps(game.to_save_data())


def test_the_clock_waits_a_second_between_ticks():
    game = tick_after(new_game(), 0.5)
    assert game.player_data["game_clock"]["elapsed_seconds"] == 0


def test_the_shift_stands_still_while_nobody_is_playing(monkeypatch):
    monkeypatch.setattr(game_clock, "MAX_TICK_SECONDS", 5.0)
    game = new_game("Administration", "Captain", CAREER)
    credits = game.player_data["credits"]
    tick_after(game, 24 * 60 * 60)
    assert game.player_data["game_clock"]["elapsed_seconds"] == 5.0
    assert game.player_data["credits"] == credits


def test_failing_life_support_lets_the_air_run_down_then_warns_then_kills():
    game = on_tile(new_game(), 0, 0)
    game.player_data["station_power"]["system_levels"]["life_support"] = 0
    game.player_data["station_power"]["solar_charging"] = True
    tick_after(game, 600)
    assert "Oxygen Warning" not in reports(game)
    tick_after(game)
    assert "Oxygen Warning" in reports(game)
    assert game.player_data["notes"][-1]["text"] == "Suffered 30% oxygen damage due to life support failure."
    game.player_data["damage"]["oxygen"] = 95
    game.open_panel("character_sheet")
    tick_after(game)
    assert OXYGEN_DEATH_TITLE in reports(game)
    assert game.player_data["damage"]["oxygen"] == POST_DEATH_OXYGEN
    assert game.player_data["location"] == QUARTERS_LOCATION
    assert game.ui["panels"] == []


def test_a_player_revived_in_quarters_is_off_the_shuttle(monkeypatch):
    game = suffocate(monkeypatch, board_shuttle(new_game()))
    assert (game.location_key(), game.player_data["round"]["aboard"]) == (QUARTERS_KEY, False)


def test_the_tick_that_ends_the_round_runs_nothing_after_it(monkeypatch):
    ran = []
    monkeypatch.setattr(main, "tick_engine", lambda game, delta: kill_player(game, "died in the first step"))
    monkeypatch.setattr(main, "tick_power", lambda game, delta: ran.append("power"))
    game = tick_after(new_game(mode=ANTAGONIST))
    assert (round_over(game.player_data), ran) == (True, [])


@pytest.mark.swallows_errors
def test_a_failing_subsystem_does_not_stop_the_others(monkeypatch, caplog):
    def broken(*args):
        raise RuntimeError("alcohol is broken")

    ran = []
    monkeypatch.setattr(main, "apply_alcohol_tick", broken)
    monkeypatch.setattr(main, "tick_rest", lambda game, delta: ran.append("rest"))
    tick_after(new_game())
    assert ran == ["rest"]
    assert "Master clock subsystem failed" in caplog.text


def test_npcs_move_at_most_every_few_seconds(monkeypatch):
    moves = []
    monkeypatch.setattr(main, "step_crew", lambda game: moves.append("crew"))
    game = new_game()
    tick_after(game)
    tick_after(game)
    assert moves == ["crew"]
    game.player_data["game_clock"]["last_npc_move_real"] -= main.NPC_MOVE_INTERVAL_SECONDS
    tick_after(game)
    assert moves == ["crew"] * 2


def test_a_jailed_player_is_kept_in_security():
    game = on_tile(new_game(), 0, 0)
    game.player_data["in_jail"] = True
    game.view()
    assert game.location_key() == SECURITY_KEY


def test_a_location_off_the_map_goes_back_to_quarters():
    game = on_tile(new_game(), 40, 40)
    game.view()
    assert game.player_data["location"] == QUARTERS_LOCATION
    assert drain(game) == [{"title": "Error", "message": "Invalid location!", "kind": "error"}]


def test_arrest_and_release_move_the_player():
    game = on_tile(new_game(), 0, 0)
    jail.arrest_member(game.player_data, game=game, show_message=False)
    assert game.location_key() == SECURITY_KEY
    assert messages(game) == []
    jail.release_member(game.player_data, game=game)
    assert game.player_data["location"] == jail.security_hallway_location()
    assert reports(game) == ["Released"]


def test_a_jailed_player_cannot_walk():
    game = on_tile(new_game(), 0, 0)
    game.player_data.update(in_jail=True, jail_release_at_seconds=90)
    step_north(game)
    assert game.player_data["location"] == {"x": 0, "y": 0}
    assert message_texts(game) == ["You are in jail. Time remaining: 1m 30s."]


def test_a_drunk_player_can_fall_and_get_hurt(monkeypatch):
    fix_random(monkeypatch, player_movement, roll=0.0)
    game = on_tile(quiet(new_game()), 0, 0)
    game.player_data["alcohol_percent"] = 30
    step_north(game)
    assert game.player_data["location"] == {"x": 0, "y": 0}
    assert game.player_data["limbs"]["head"] == 95
    assert message_texts(game) == ["You stumble and fall hard!\n\nYour Head took 5% blunt damage and is now at 95%."]


def test_a_drunk_player_can_stumble_and_stay_put(monkeypatch):
    fix_random(monkeypatch, player_movement, roll=0.0)
    game = on_tile(quiet(new_game()), 0, 0)
    game.player_data["alcohol_percent"] = 10
    step_north(game)
    assert game.player_data["location"] == {"x": 0, "y": 0}
    assert reports(game) == ["You Stumble"]


def test_a_drunk_player_who_keeps_their_feet_moves(monkeypatch):
    fix_random(monkeypatch, player_movement, roll=0.99)
    game = on_tile(quiet(new_game()), 0, 0)
    game.player_data["alcohol_percent"] = 30
    step_north(game)
    assert game.player_data["location"] == {"x": 1, "y": 0}


def test_a_hallway_event_that_jails_the_player_ends_the_move(monkeypatch):
    def arrested(game):
        game.player_data["in_jail"] = True

    monkeypatch.setattr(player_movement, "maybe_trigger_hallway_event", arrested)
    game = on_tile(quiet(new_game()), 0, 0)
    passerby = game.station_crew[-1]
    passerby["location"] = {"x": 1, "y": 0}
    step_north(game)
    assert reports(game) == []


def meet(game, npc):
    """Put npc off duty on the tile north of the player at (0, 0), then step onto it."""
    npc.update(on_duty=False, room_visit_remaining=0, location={"x": 1, "y": 0})
    step_north(on_tile(game, 0, 0))


def never_refuse(monkeypatch):
    fix_random(monkeypatch, jail, roll=0.99)


def test_someone_passing_in_the_hall_is_mentioned():
    game = quiet(new_game())
    doctor = crew(game, "Doctor")
    meet(game, doctor)
    assert message_texts(game) == [f"{doctor['name']} (Doctor) passes you in the hall."]


def test_a_guard_collects_the_players_fine(monkeypatch):
    never_refuse(monkeypatch)
    game = quiet(new_game())
    game.player_data.update(fine_amount=100, fine_reason="Littering")
    meet(game, crew(game, "Security Guard"))
    assert reports(game) == ["Fine Paid", "Crew Encounter"]
    assert game.player_data["credits"] == 900


def test_a_guard_jails_a_player_who_cannot_pay(monkeypatch):
    never_refuse(monkeypatch)
    game = quiet(new_game())
    game.player_data.update(fine_amount=5000, fine_reason="Arson", credits=10)
    meet(game, crew(game, "Security Guard"))
    assert jail.is_jailed(game.player_data)
    assert game.location_key() == SECURITY_KEY


def test_a_guard_arrests_a_wanted_player_after_collecting_their_fine(monkeypatch):
    never_refuse(monkeypatch)
    game = quiet(new_game())
    game.player_data.update(fine_amount=10, fine_reason="Littering", warrant=True, warrant_reason="Theft")
    guard = crew(game, "Security Guard")
    meet(game, guard)
    assert reports(game) == ["Fine Paid", "Arrested"]
    assert last_message(game)[1] == f"{guard['name']} stops you in the hall. You are under arrest!\nCharge: Theft"


def test_a_security_player_collects_a_passing_fine(monkeypatch):
    never_refuse(monkeypatch)
    game = quiet(new_game("Security", "Security Guard"))
    doctor = crew(game, "Doctor")
    doctor.update(fine_amount=50, fine_reason="Speeding")
    meet(game, doctor)
    assert reports(game) == ["Fine Paid"]
    assert doctor["fine_amount"] == 0


def test_a_security_player_stops_a_wanted_passerby():
    game = quiet(new_game("Security", "Security Guard"))
    doctor = crew(game, "Doctor")
    doctor.update(warrant=True, warrant_reason="Theft")
    meet(game, doctor)
    assert game.ui["choices"][0]["title"] == "Wanted Crew"
    assert reports(game) == []


def test_a_wanted_passerby_just_passes_while_the_security_systems_are_down():
    game = quiet(new_game("Security", "Security Guard"))
    doctor = crew(game, "Doctor")
    doctor.update(warrant=True, warrant_reason="Theft")
    fault_system(game.player_data["station_power"], "security_systems")
    meet(game, doctor)
    assert (game.ui["choices"], message_texts(game)) == ([], [f"{doctor['name']} (Doctor) passes you in the hall."])


def test_a_security_player_fines_and_stops_a_passerby_who_is_fined_and_wanted(monkeypatch):
    never_refuse(monkeypatch)
    game = quiet(new_game("Security", "Security Guard"))
    doctor = crew(game, "Doctor")
    doctor.update(fine_amount=50, fine_reason="Speeding", warrant=True, warrant_reason="Theft")
    meet(game, doctor)
    assert (reports(game), [choice["title"] for choice in game.ui["choices"]]) == (["Fine Paid"], ["Wanted Crew"])


def test_a_security_player_scans_a_room_on_entry(monkeypatch):
    never_refuse(monkeypatch)
    game = on_tile(quiet(new_game("Security", "Security Guard")), 0, 3)
    bartender = crew(game, "Bartender")
    bartender.update(fine_amount=20, fine_reason="Noise")
    doctor = crew(game, "Doctor")
    doctor.update(location={"x": -1, "y": 3}, warrant=True, warrant_reason="Theft")
    game.perform("game.enter_room", {"room_key": BAR_KEY})
    assert reports(game) == ["Fine Paid"]
    assert game.ui["choices"][0]["title"] == "Wanted Crew"
