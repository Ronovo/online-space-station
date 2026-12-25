import pytest

from helpers import (
    away,
    buttons,
    change_job,
    crew,
    ctx,
    fix_random,
    html,
    in_room,
    labels,
    last_message,
    messages,
    open_station,
    panel,
)
from space_online.game.helper_methods import jail
from space_online.game.helper_methods.jail import MAX_FINE, arrest_member, is_jailed, security_hallway_location
from space_online.game.special_rooms.security import MAX_REASON_LENGTH
from space_online.game.maps.donut import SECURITY_KEY


def security_console(game, panel_action):
    return open_station(game, "security_station", panel_action)


def test_visitors_can_talk_to_the_guard():
    game = in_room(SECURITY_KEY)
    assert buttons(game) == [("Talk to Security Guard", "room.talk_to_guard")]
    game.perform("room.talk_to_guard", {})
    assert last_message(game) == ("Security Guard",
                                  "The security agent waves you away without looking up from the cameras.")


def test_the_guard_collects_a_visitors_fine(monkeypatch):
    game = in_room(SECURITY_KEY)
    game.player_data.update(fine_amount=100, fine_reason="Littering")
    fix_random(monkeypatch, jail, roll=0.99)
    game.perform("room.talk_to_guard", {})
    assert last_message(game) == ("Fine Paid", "The security guard collects your unpaid fine of 100 credits.\n"
                                               "Reason: Littering")


def test_nobody_answers_when_the_guard_is_out():
    game = in_room(SECURITY_KEY)
    away(crew(game, "Security Guard"))
    assert buttons(game)[0] == ("The security guard has stepped away from the office.", None)
    game.perform("room.talk_to_guard", {})
    assert messages(game) == []


def test_a_jailed_player_cannot_walk_out():
    game = in_room(SECURITY_KEY)
    game.player_data.update(in_jail=True, jail_release_at_seconds=30)
    game.perform("room.exit", {})
    assert last_message(game) == ("In Jail", "You are in jail. Time remaining: 30s.")
    assert game.location_key() == SECURITY_KEY
    game.player_data["in_jail"] = False
    game.perform("room.exit", {})
    assert game.player_data["location"] == security_hallway_location()


def test_the_station_menu():
    game = in_room(SECURITY_KEY, "Security", "Security Guard")
    assert labels(game) == ["Enter Security Station", "Lock/Unlock Door", "Room Options"]
    game.perform("room.open_station", {"mode": "security_station"})
    assert labels(game) == ["View Crew Manifest", "Issue Warrant/Fine", "View Jail", "Incident Log", "Armory",
                            "Back to Station Menu"]
    game.perform("room.set_mode", {"mode": "options"})
    assert buttons(game) == [("Back to Station Menu", "room.set_mode")]


def test_visitors_get_no_station():
    game = in_room(SECURITY_KEY)
    game.ui["room_mode"] = "security_station"
    assert buttons(game) == [("Talk to Security Guard", "room.talk_to_guard")]


def test_the_crew_manifest_tags_the_player_the_wanted_and_the_jailed():
    game = in_room(SECURITY_KEY, "Security", "Security Guard")
    doctor = crew(game, "Doctor")
    doctor.update(warrant=True, in_jail=True)
    security_console(game, "view_crew_manifest")
    departments = {d["name"]: d["members"] for d in ctx(game)["departments"]}
    assert departments["SECURITY"] == [{"text": "- Security Guard: Ada (YOU)", "is_player": True}]
    assert departments["MEDICAL"] == [{"text": f"- Doctor: {doctor['name']} [WANTED] [JAILED]", "is_player": False}]
    assert [m["text"].split(":")[0] for m in departments["CIVILIAN"]] == [
        "- Staff Assistant", "- Staff Assistant", "- Bartender", "- Chef", "- Botanist"]


def charge(game, name, action, **args):
    security_console(game, "show_issue_warrant")
    game.perform("panel.select", {"name": name})
    game.perform(f"panel.{action}", {})
    if args:
        game.perform("panel.confirm", args)


def test_issuing_and_clearing_a_warrant():
    game = in_room(SECURITY_KEY, "Security", "Security Guard")
    doctor = crew(game, "Doctor")
    charge(game, doctor["name"], "issue_warrant")
    assert ctx(game) == {"title": "Issue Warrant", "fine": False, "name": doctor["name"],
                         "max_length": MAX_REASON_LENGTH, "reason": "", "amount": ""}
    game.perform("panel.confirm", {"reason": "   "})
    assert last_message(game) == ("Reason Required", "Enter a reason for the warrant.")
    game.perform("panel.confirm", {"reason": " Theft "})
    assert (doctor["warrant"], doctor["warrant_reason"]) == (True, "Theft")
    assert last_message(game) == ("Warrant Issued", f"Warrant issued for {doctor['name']}.\nReason: Theft")
    assert panel(game)["type"] == "issue_warrant"
    game.perform("panel.issue_warrant", {})
    assert last_message(game) == ("Warrant", f"{doctor['name']} already has an active warrant.")
    game.perform("panel.clear_warrant", {})
    assert (doctor["warrant"], doctor["warrant_reason"]) == (False, "")
    game.perform("panel.clear_warrant", {})
    assert last_message(game) == ("Warrant", f"{doctor['name']} does not have a warrant.")


def test_a_console_left_open_stops_working_when_the_guard_changes_job():
    game = in_room(SECURITY_KEY, "Security", "Security Guard")
    doctor = crew(game, "Doctor")
    security_console(game, "show_issue_warrant")
    game.perform("panel.select", {"name": doctor["name"]})
    change_job(game, "Bartender")
    game.perform("panel.issue_warrant", {})
    assert (game.ui["panels"], messages(game)) == ([], [])


def test_a_form_opened_from_the_console_closes_with_it():
    game = in_room(SECURITY_KEY, "Security", "Security Guard")
    doctor = crew(game, "Doctor")
    charge(game, doctor["name"], "issue_warrant")
    change_job(game, "Bartender")
    game.perform("panel.confirm", {"reason": "Theft"})
    assert (doctor["warrant"], messages(game), panel(game)) == (False, [], None)


def test_the_warrant_list_shows_who_is_wanted_or_fined():
    game = in_room(SECURITY_KEY, "Security", "Security Guard")
    game.player_data.update(warrant=True, fine_amount=12.4)
    security_console(game, "show_issue_warrant")
    assert ctx(game)["rows"][0] == {"name": "Ada",
                                    "label": "Ada (Security Guard) (YOU) [WANTED] [FINE: 12]"}


def test_a_charge_needs_someone_selected():
    game = in_room(SECURITY_KEY, "Security", "Security Guard")
    security_console(game, "show_issue_warrant")
    game.perform("panel.select", {"name": "Nobody"})
    for action in ("issue_warrant", "issue_fine", "clear_warrant"):
        game.perform(f"panel.{action}", {})
    assert messages(game) == [("No Selection", "Select a crew member first.")] * 3
    assert ctx(game)["selected"] is None


@pytest.mark.parametrize("amount", ["lots", "0", "-5", "nan", "inf", "0.001", "1e300", "2.5", "1001", ""])
def test_a_fine_is_a_whole_number_of_credits_up_to_the_cap(amount):
    game = in_room(SECURITY_KEY, "Security", "Security Guard")
    doctor = crew(game, "Doctor")
    charge(game, doctor["name"], "issue_fine", reason="Speeding", amount=amount)
    assert last_message(game) == ("Invalid Amount", f"Enter a whole number of credits from 1 to {MAX_FINE}.")
    assert (panel(game)["type"], doctor["fine_amount"]) == ("charge", 0)


@pytest.mark.parametrize("amount", [1, MAX_FINE])
def test_a_fine_from_one_credit_to_the_cap_is_issued(amount):
    game = in_room(SECURITY_KEY, "Security", "Security Guard")
    doctor = crew(game, "Doctor")
    charge(game, doctor["name"], "issue_fine", reason="Speeding", amount=str(amount))
    assert doctor["fine_amount"] == amount


def test_fines_never_add_up_past_the_cap():
    game = in_room(SECURITY_KEY, "Security", "Security Guard")
    doctor = crew(game, "Doctor")
    charge(game, doctor["name"], "issue_fine", reason="Speeding", amount=str(MAX_FINE - 10))
    game.perform("panel.issue_fine", {})
    game.perform("panel.confirm", {"reason": "Littering", "amount": "50"})
    assert doctor["fine_amount"] == MAX_FINE


def test_fines_add_up_and_keep_every_reason():
    game = in_room(SECURITY_KEY, "Security", "Security Guard")
    doctor = crew(game, "Doctor")
    charge(game, doctor["name"], "issue_fine", reason="Speeding", amount=" 50 ")
    assert (doctor["fine_amount"], doctor["fine_reason"]) == (50, "Speeding")
    game.perform("panel.issue_fine", {})
    assert ctx(game)["title"] == "Issue Fine"
    game.perform("panel.confirm", {"reason": "Littering", "amount": "25"})
    assert (doctor["fine_amount"], doctor["fine_reason"]) == (75, "Speeding; Littering")
    assert last_message(game) == ("Fine Issued", f"Fine issued for {doctor['name']}.\nAmount: 25 credits\n"
                                                 "Reason: Littering\nTotal owed: 75 credits")


def test_a_fine_on_top_of_one_without_a_reason_takes_the_new_reason():
    game = in_room(SECURITY_KEY, "Security", "Security Guard")
    doctor = crew(game, "Doctor")
    doctor.update(fine_amount=10, fine_reason="")
    charge(game, doctor["name"], "issue_fine", reason="x" * 300, amount="5")
    assert (doctor["fine_amount"], doctor["fine_reason"]) == (15, "x" * MAX_REASON_LENGTH)


def test_a_charge_form_for_someone_who_is_gone_closes():
    game = in_room(SECURITY_KEY, "Security", "Security Guard")
    security_console(game, "show_issue_warrant")
    game.open_panel("charge", crew_name="Nobody", kind="warrant")
    game.perform("panel.confirm", {"reason": "Theft"})
    assert messages(game) == []
    assert panel(game)["type"] == "issue_warrant"


def test_the_jail_lists_prisoners_and_their_time():
    game = in_room(SECURITY_KEY, "Security", "Security Guard")
    doctor = crew(game, "Doctor")
    doctor["warrant_reason"] = "Theft"
    arrest_member(doctor, game=game)
    security_console(game, "view_jail")
    assert ctx(game) == {"rows": [{"name": doctor["name"], "label": f"{doctor['name']} (Doctor) - 5m 0s "
                                                                      "remaining | Charge: Theft"}],
                         "selected": None}
    game.perform("panel.select", {"name": doctor["name"]})
    game.perform("panel.add_time", {})
    assert last_message(game) == ("Add Time", f"Added 1 minute to {doctor['name']}'s sentence.")
    assert doctor["jail_release_at_seconds"] == 360
    game.perform("panel.pardon", {})
    assert last_message(game) == ("Pardon", f"{doctor['name']} has been pardoned and released from jail.")
    assert not is_jailed(doctor)


def test_a_jailed_guard_cannot_work_the_security_station():
    game = in_room(SECURITY_KEY, "Security", "Security Guard")
    arrest_member(game.player_data, game=game, show_message=False)
    assert "Enter Security Station" not in labels(game)
    game.perform("room.open_station", {"mode": "security_station"})
    assert game.ui["room_mode"] == "menu"
    game.perform("room.open_armory", {})
    game.perform("room.view_jail", {})
    assert (game.player_data["inventory"], game.ui["panels"]) == ([], [])


def test_only_prisoners_can_be_pardoned_or_kept_longer():
    game = in_room(SECURITY_KEY, "Security", "Security Guard")
    security_console(game, "view_jail")
    game.perform("panel.select", {"name": crew(game, "Doctor")["name"]})
    game.perform("panel.pardon", {})
    game.perform("panel.add_time", {})
    assert messages(game) == [("No Selection", "Select a prisoner first.")] * 2


def test_a_jail_console_left_open_closes_on_a_guard_who_is_jailed():
    game = in_room(SECURITY_KEY, "Security", "Security Guard")
    doctor = crew(game, "Doctor")
    arrest_member(doctor, game=game)
    security_console(game, "view_jail")
    game.perform("panel.select", {"name": doctor["name"]})
    game.player_data["in_jail"] = True
    game.perform("panel.pardon", {})
    assert (is_jailed(doctor), game.ui["panels"], messages(game)) == (True, [], [])


def test_a_player_cannot_put_out_a_warrant_for_themself():
    game = in_room(SECURITY_KEY, "Security", "Security Guard")
    charge(game, "Ada", "issue_warrant")
    assert last_message(game) == ("Warrant Refused", "You can't issue or clear a warrant for yourself.")
    assert (game.player_data["warrant"], panel(game)["type"]) == (False, "issue_warrant")


def test_a_wanted_guard_cannot_clear_their_own_warrant():
    game = in_room(SECURITY_KEY, "Security", "Security Guard")
    game.player_data.update(warrant=True, warrant_reason="Theft")
    charge(game, "Ada", "clear_warrant")
    assert last_message(game) == ("Warrant Refused", "You can't issue or clear a warrant for yourself.")
    assert (game.player_data["warrant"], game.player_data["warrant_reason"]) == (True, "Theft")


def test_a_warrant_the_player_writes_is_marked_as_theirs():
    game = in_room(SECURITY_KEY, "Security", "Security Guard")
    doctor = crew(game, "Doctor")
    charge(game, doctor["name"], "issue_warrant", reason="Theft")
    assert (doctor["warrant"], doctor["warrant_by_player"]) == (True, True)


@pytest.mark.parametrize("reason, amount", [("Speeding in the hall", "2.5"), ("  ", "50")])
def test_a_refused_fine_keeps_the_reason_and_the_amount_that_were_typed(app, reason, amount):
    game = in_room(SECURITY_KEY, "Security", "Security Guard")
    charge(game, crew(game, "Doctor")["name"], "issue_fine", reason=reason, amount=amount)
    page = html(app, game)
    assert f'name="reason" type="text" maxlength="{MAX_REASON_LENGTH}" value="{reason.strip()}"' in page
    assert f'name="amount" type="text" inputmode="numeric" value="{amount}"' in page


def test_a_refused_warrant_and_a_fresh_form_start_empty(app):
    game = in_room(SECURITY_KEY, "Security", "Security Guard")
    charge(game, crew(game, "Doctor")["name"], "issue_warrant", reason=" ")
    page = html(app, game)
    assert f'name="reason" type="text" maxlength="{MAX_REASON_LENGTH}" value=""' in page and 'name="amount"' not in page
