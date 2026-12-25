import pytest

from helpers import at, choose, crew, fix_random, give, last_message, messages, new_game, notes, reports
from space_online.game.helper_methods import antagonists, jail
from space_online.game.helper_methods.jail import (
    DEFAULT_SENTENCE_SECONDS,
    PETTY_CRIMES,
    add_jail_time,
    arrest_member,
    arrest_wanted_in_room,
    can_hack_doors,
    clear_warrant,
    is_jailed,
    jail_seconds_remaining,
    jailed_away_text,
    members_in_room,
    offer_player_arrest_choice,
    release_member,
    resolve_fine_with_guard,
    resolve_player_arrest_choice,
    security_hallway_location,
    security_room_location,
    set_warrant,
    tick_jail_releases,
)
from space_online.game.helper_methods.npc_movement import hurry_to_shuttle, send_for_a_walk
from space_online.game.helper_methods.posts import post_status
from space_online.game.helper_methods.rounds import ANTAGONIST
from space_online.game.maps.donut import BAR_KEY, MEDBAY_KEY, location_from_key


def test_a_jailed_crew_member_reads_as_away():
    doctor = crew(new_game(), "Doctor")
    doctor.update(in_jail=True, jail_release_at_seconds=125)
    assert jailed_away_text(doctor, 5) == f"{doctor['name']} is in jail and will be released in 2m 0s."


def test_there_is_nothing_to_collect_without_a_fine_or_from_a_prisoner():
    game = new_game()
    doctor = crew(game, "Doctor")
    assert resolve_fine_with_guard(doctor, game=game) is None
    doctor.update(fine_amount=10, in_jail=True)
    assert resolve_fine_with_guard(doctor, game=game) is None


def test_a_player_who_refuses_a_fine_is_jailed(monkeypatch):
    fix_random(monkeypatch, jail, roll=0.0)
    game = new_game()
    game.player_data.update(fine_amount=50, fine_reason="Littering")
    assert resolve_fine_with_guard(game.player_data, game=game, guard_name="Kara") == "jailed"
    assert is_jailed(game.player_data)
    assert last_message(game) == ("Arrested", "Kara demands your unpaid fine of 50 credits (Littering), but you "
                                              "refuse to pay.\nYou are under arrest!")
    assert game.player_data["credits"] == 1000
    assert "Ada was jailed for refusing to pay a 50-credit fine." in notes(game)


def test_a_player_who_cannot_pay_is_jailed(monkeypatch):
    fix_random(monkeypatch, jail, roll=0.99)
    game = new_game()
    game.player_data.update(fine_amount=5000, fine_reason="Arson")
    resolve_fine_with_guard(game.player_data, game=game, guard_name="Kara")
    assert last_message(game) == ("Arrested", "Kara demands your unpaid fine of 5000 credits (Arson), but you "
                                              "cannot pay.\nYou are under arrest for non-payment!")


@pytest.mark.parametrize("roll, credits, message", [
    (0.0, 100, "{name} refuses to pay their 50-credit fine (Littering), even though they have the credits.\n"
               "Kara arrests them."),
    (0.99, 10, "{name} cannot pay their 50-credit fine (Littering).\nKara arrests them for non-payment."),
])
def test_a_crew_member_who_refuses_or_cannot_pay_is_jailed(monkeypatch, roll, credits, message):
    fix_random(monkeypatch, jail, roll=roll)
    game = new_game()
    doctor = crew(game, "Doctor")
    doctor.update(fine_amount=50, fine_reason="Littering", credits=credits)
    assert resolve_fine_with_guard(doctor, game=game, guard_name="Kara") == "jailed"
    assert is_jailed(doctor)
    assert reports(game) == ["Arrest"]
    assert last_message(game) == ("Arrest", message.format(name=doctor["name"]))


def test_a_crew_member_who_pays_has_the_fine_cleared(monkeypatch):
    fix_random(monkeypatch, jail, roll=0.99)
    game = new_game()
    doctor = crew(game, "Doctor")
    doctor.update(fine_amount=50, credits=80)
    assert resolve_fine_with_guard(doctor, game=game, guard_name="Kara") == "paid"
    assert (doctor["credits"], doctor["fine_amount"], doctor["fine_reason"]) == (30, 0, "")
    assert last_message(game) == ("Fine Paid", f"Kara collects {doctor['name']}'s unpaid fine of 50 credits.\n"
                                               "Reason: No reason on file")


def test_time_left_in_jail():
    member = {"in_jail": False, "jail_release_at_seconds": 500}
    assert jail_seconds_remaining(member, 100) == 0
    member["in_jail"] = True
    assert jail_seconds_remaining(member, 100.5) == 399
    assert jail_seconds_remaining(member, 900) == 0


def test_members_in_a_room_leave_out_prisoners_and_the_one_asking():
    game = new_game()
    bartender = crew(game, "Bartender")
    doctor = crew(game, "Doctor")
    engineer = crew(game, "Engineer")
    doctor["location"] = location_from_key(BAR_KEY)
    engineer.update(location=location_from_key(BAR_KEY), in_jail=True)
    assert {npc["name"] for npc in members_in_room(game.station_crew, BAR_KEY)} == {bartender["name"], doctor["name"]}
    assert members_in_room(game.station_crew, BAR_KEY, exclude=bartender) == [doctor]


def test_an_arrest_takes_a_posted_crew_member_off_duty_once():
    game = at(new_game(), 10)
    doctor = crew(game, "Doctor")
    assert arrest_member(doctor, reason="Caught.", game=game)
    assert (doctor["on_duty"], doctor["location"], doctor["jail_release_at_seconds"]) == (
        False, security_room_location(), 10 + DEFAULT_SENTENCE_SECONDS)
    assert reports(game) == ["Arrest"]
    assert not arrest_member(doctor, reason="Again.", game=game)
    assert reports(game) == ["Arrest"]


def test_an_arrest_without_a_reason_is_quiet_for_crew_and_explained_to_the_player():
    game = new_game()
    arrest_member(crew(game, "Doctor"), game=game)
    assert messages(game) == []
    arrest_member(game.player_data, game=game)
    assert last_message(game) == ("Arrested", "You have been arrested and sent to jail for 5m 0s.")


def test_release_puts_each_prisoner_back():
    game = new_game()
    doctor = crew(game, "Doctor")
    assistant = crew(game, "Staff Assistant")
    assert not release_member(doctor, game=game)
    for member in (doctor, assistant, game.player_data):
        member.update(warrant=True, warrant_reason="Theft")
        arrest_member(member, game=game)
        release_member(member, game=game)
        assert (member["in_jail"], member["warrant"], member["warrant_reason"]) == (False, False, "")
    assert (doctor["on_duty"], doctor["location"]) == (True, location_from_key(MEDBAY_KEY))
    assert assistant["location"] == security_hallway_location()
    assert game.player_data["location"] == security_hallway_location()
    assert reports(game)[-1] == "Released"


def test_a_released_prisoner_who_was_off_to_the_shuttle_does_not_go_back_on_duty():
    game = new_game()
    doctor = crew(game, "Doctor")
    hurry_to_shuttle(doctor)
    arrest_member(doctor, game=game)
    release_member(doctor, game=game)
    assert (doctor["on_duty"], doctor["location"], doctor["npc_goal"]) == (
        False, security_hallway_location(), "board")
    assert post_status(game, "Doctor", MEDBAY_KEY).worker is not doctor


def test_a_released_prisoner_with_a_post_drops_the_walk_they_were_on():
    game = new_game()
    doctor = crew(game, "Doctor")
    send_for_a_walk(doctor)
    arrest_member(doctor, game=game)
    release_member(doctor, game=game)
    assert (doctor["on_duty"], doctor["location"], doctor["npc_goal"], doctor["stroll_remaining"]) == (
        True, location_from_key(MEDBAY_KEY), None, 0)


def test_extra_time_adds_to_what_is_left():
    member = {"in_jail": False, "jail_release_at_seconds": None}
    assert not add_jail_time(member, 100)
    member.update(in_jail=True, jail_release_at_seconds=200)
    assert add_jail_time(member, 100)
    assert member["jail_release_at_seconds"] == 260


def test_finished_sentences_end_on_the_tick():
    game = new_game()
    doctor = crew(game, "Doctor")
    engineer = crew(game, "Engineer")
    arrest_member(doctor, game=game)
    arrest_member(game.player_data, game=game, show_message=False)
    arrest_member(engineer, game=at(game, 100))
    at(game, DEFAULT_SENTENCE_SECONDS, tick_jail_releases)
    assert (is_jailed(doctor), is_jailed(engineer), is_jailed(game.player_data)) == (False, True, False)
    assert reports(game) == ["Released"]


def test_a_guard_entering_a_room_arrests_the_wanted_there_but_not_themself():
    game = new_game()
    bartender = crew(game, "Bartender")
    guard = crew(game, "Security Guard")
    doctor = crew(game, "Doctor")
    engineer = crew(game, "Engineer")
    for member in (guard, doctor, engineer, game.player_data):
        member["location"] = location_from_key(BAR_KEY)
    for member in (guard, doctor, game.player_data):
        member.update(warrant=True, warrant_reason="Theft")
    arrest_wanted_in_room(game, BAR_KEY, guard)
    assert [is_jailed(m) for m in (bartender, guard, doctor, engineer, game.player_data)] == [
        False, False, True, False, True]
    assert last_message(game) == ("Arrested", "A security guard found you while you were wanted. You are under "
                                              "arrest!\nCharge: Theft")


def test_only_security_is_offered_an_arrest_of_someone_wanted():
    game = new_game()
    doctor = crew(game, "Doctor")
    doctor["warrant"] = True
    assert not offer_player_arrest_choice(game, doctor)
    security = new_game("Security", "Security Guard")
    assert not offer_player_arrest_choice(security, crew(security, "Doctor"))


def offered(monkeypatch, bribe, place="hall"):
    game = new_game("Security", "Security Guard")
    rolls = iter([0.0 if bribe else 0.99])
    fix_random(monkeypatch, jail, random=lambda: next(rolls), randint=lambda low, high: 20)
    doctor = crew(game, "Doctor")
    doctor.update(warrant=True, warrant_reason="Theft")
    assert offer_player_arrest_choice(game, doctor, place=place)
    return game, doctor, game.ui["choices"][0]


def test_arresting_a_wanted_crew_member(monkeypatch):
    game, doctor, choice = offered(monkeypatch, bribe=False, place="room")
    assert choice["message"] == (f"You scan the room and spot {doctor['name']} (Doctor).\nThey have an active warrant.\n"
                                 "Charge: Theft\n\nWhat do you do?")
    choose(game, "Arrest")
    assert is_jailed(doctor)
    assert last_message(game) == ("Arrest", f"You arrest {doctor['name']} in the room and send them to jail.\n"
                                            "Charge: Theft")


def test_taking_a_bribe_clears_the_warrant(monkeypatch):
    game, doctor, choice = offered(monkeypatch, bribe=True, place="call")
    assert "make it worth your while - 20 credits" in choice["message"]
    choose(game, "Let Go")
    assert (game.player_data["credits"], doctor["warrant"], is_jailed(doctor)) == (5020, False, False)
    assert notes(game)[-1] == f"Accepted a 20-credit bribe from {doctor['name']}, cleared their warrant, and let them go."


def test_letting_someone_go_without_a_bribe_keeps_the_warrant(monkeypatch):
    game, doctor, _ = offered(monkeypatch, bribe=False)
    choose(game, "Let Go")
    assert doctor["warrant"]
    assert last_message(game) == ("Let Go", f"You wave {doctor['name']} on. They disappear down the hallway.")
    assert notes(game)[-1] == f"Let wanted crew member {doctor['name']} go in the hallway."


def test_a_choice_that_no_longer_applies_does_nothing(monkeypatch):
    game, doctor, _ = offered(monkeypatch, bribe=False)
    doctor["warrant"] = False
    choose(game, "Arrest")
    resolve_player_arrest_choice(game, crew_name="Nobody", choice="arrest", place="hall", bribe_amount=None)
    assert not is_jailed(doctor)
    assert messages(game) == []


def test_time_in_jail_settles_the_fine():
    game = new_game()
    player = game.player_data
    player.update(fine_amount=5000, fine_reason="Littering")
    assert resolve_fine_with_guard(player, game=game) == "jailed"
    assert (player["fine_amount"], player["fine_reason"]) == (0, "")
    release_member(player, game=game)
    assert resolve_fine_with_guard(player, game=game) is None


def test_a_guard_cannot_reach_a_player_who_is_off_the_station_floor():
    game = new_game()
    player = game.player_data
    player["location"] = location_from_key(BAR_KEY)
    assert jail.player_in_room(player, BAR_KEY)
    assert not jail.player_in_room(player, "6,2")
    for field, value in (("fight", {"kind": "monster"}), ("mining", {"expedition": {"planet": 0}})):
        before = player[field]
        player[field] = value
        assert not jail.player_in_room(player, BAR_KEY)
        player[field] = before
    player["round"]["aboard"] = True
    assert not jail.player_in_room(player, BAR_KEY)


def bribe_offered(monkeypatch, game, member):
    fix_random(monkeypatch, jail, randint=lambda low, high: 20)
    assert offer_player_arrest_choice(game, member)
    return game.ui["choices"][-1]["buttons"][1]["args"]["bribe_amount"] is not None


def test_nobody_offers_a_bribe_over_a_warrant_the_player_wrote(monkeypatch):
    game = new_game("Security", "Security Guard")
    doctor = crew(game, "Doctor")
    set_warrant(doctor, "Theft", by_player=True)
    assert not bribe_offered(monkeypatch, game, doctor)
    clear_warrant(doctor)
    set_warrant(doctor, "Theft")
    assert bribe_offered(monkeypatch, game, doctor)


def test_an_antagonists_host_never_offers_a_bribe(monkeypatch):
    game = new_game("Security", "Security Guard", mode=ANTAGONIST)
    fix_random(monkeypatch, antagonists, randint=lambda low, high: low)
    game.player_data["threats"] = antagonists.new_threats(ANTAGONIST, game.station_crew)
    host = next(npc for npc in game.station_crew if npc["name"] == game.player_data["threats"][0]["crew_name"])
    set_warrant(host, PETTY_CRIMES[0])
    assert not bribe_offered(monkeypatch, game, host)


def at_locked_bar(department="Civilian", job="Staff Assistant"):
    game = new_game(department, job)
    game.ship_map[BAR_KEY]["locked"] = True
    game.player_data["location"] = {"x": 0, "y": 3}
    return game


def test_a_screwdriver_and_wirecutters_force_a_locked_door_and_the_door_reports_it():
    game = give(at_locked_bar(), "screwdriver")
    assert not can_hack_doors(game.player_data)
    give(game, "wirecutters")
    game.perform("game.enter_room", {"room_key": BAR_KEY})
    choice = game.view()["choice"]
    assert (choice["message"], choice["buttons"]) == (
        "The Bar door is locked. Force it with your screwdriver and wirecutters?", ["Force the Lock", "Leave It"])
    choose(game, "Force the Lock")
    assert not game.ship_map[BAR_KEY]["locked"]
    assert (game.player_data["warrant"], game.player_data["warrant_reason"]) == (True, "Breaking and entering")
    assert last_message(game) == ("Door Hacked", "You short the lock on the Bar door, and it slides open. "
                                                 "The door logs the break-in: there is a warrant out for you.")
    game.perform("game.enter_room", {"room_key": BAR_KEY})
    assert game.location_key() == BAR_KEY


def test_the_rooms_own_crew_walk_through_its_locked_door_and_it_stays_locked():
    game = give(at_locked_bar("Civilian", "Bartender"), "basic_tools")
    game.perform("game.enter_room", {"room_key": BAR_KEY})
    assert (game.location_key(), game.view()["choice"], messages(game)) == (BAR_KEY, None, [])
    assert (game.ship_map[BAR_KEY]["locked"], game.player_data["warrant"]) == (True, False)


def test_leaving_a_locked_door_alone_changes_nothing():
    game = give(at_locked_bar(), "basic_tools")
    game.perform("game.enter_room", {"room_key": BAR_KEY})
    choose(game, "Leave It")
    assert game.ship_map[BAR_KEY]["locked"] and messages(game) == []
    assert game.location_key() != BAR_KEY


def test_a_door_cannot_be_forced_once_it_is_open_or_the_tools_are_gone():
    game = give(at_locked_bar(), "screwdriver", "wirecutters")
    game.ship_map[BAR_KEY]["locked"] = False
    jail.hack_door(game, BAR_KEY)
    game.ship_map[BAR_KEY]["locked"] = True
    game.player_data["inventory"] = []
    jail.hack_door(game, BAR_KEY)
    assert (game.ship_map[BAR_KEY]["locked"], game.player_data["warrant"], messages(game)) == (True, False, [])
