import pytest

from helpers import (
    away,
    buttons,
    change_job,
    clicks,
    crew,
    ctx,
    feedback,
    give,
    hold,
    html,
    in_room,
    labels,
    last_message,
    messages,
    new_game,
    notes,
    open_station,
    panel,
    reports,
)
from space_online.game.helper_methods.game_clock import format_elapsed
from space_online.game.helper_methods.oxygen_helper import (
    LIFE_SUPPORT_DAMAGE_BEGIN_TITLE,
    OXYGEN_DEPLETION_FOLLOWUP_TITLE,
)
from space_online.game.helper_methods.station_air import AIR_LASTS_SECONDS
from space_online.game.helper_methods.power_constants import BALANCED_SYSTEM_LEVELS, fault_system
from space_online.game.helper_methods.station_power import POWER_MODE_LEVELS, repair_system, set_system_level
from space_online.game.helper_methods.stores import STARTING_ORE
from space_online.game.maps.donut import ENGINEERING_KEY


def engineering_panel(game):
    return open_station(game, "engineering_station", "access_engineering_panel")


def levels(game):
    return game.player_data["station_power"]["system_levels"]


def test_visitors_can_fabricate_and_talk_to_the_engineer():
    game = in_room(ENGINEERING_KEY)
    assert buttons(game) == [("Access Fabricator", "room.access_fabricator"),
                             ("Talk to Engineer", "room.talk_to_engineer")]
    game.perform("room.talk_to_engineer", {})
    assert last_message(game) == ("Engineer", "The engineer barely glances up from the console. 'Kinda busy here.'")


def test_the_engineer_works_the_station():
    game = in_room(ENGINEERING_KEY, "Engineering", "Engineer")
    assert labels(game) == ["Enter Engineering Station", "Lock/Unlock Door", "Room Options"]
    game.perform("room.open_station", {"mode": "engineering_station"})
    assert buttons(game) == [("Engineering Station Controls", None), ("Engineering Panel", "room.access_engineering_panel"),
                             ("Combustion Engine", "room.access_combustion_engine"),
                             ("Back to Station Menu", "room.set_mode")]
    game.perform("room.access_engineering_panel", {})
    assert panel(game)["type"] == "engineering_panel"
    game.ui["panels"] = []
    game.perform("room.set_mode", {"mode": "options"})
    assert buttons(game) == [("Access Fabricator", "room.access_fabricator"), ("Back to Station Menu", "room.set_mode")]


def test_visitors_cannot_open_the_engineering_panel():
    game = engineering_panel(in_room(ENGINEERING_KEY))
    assert game.ui["panels"] == []
    assert buttons(game)[0] == ("Access Fabricator", "room.access_fabricator")


def fabricator(game):
    game.perform("room.access_fabricator", {})
    return ctx(game)


def test_fabricating_an_item():
    game = in_room(ENGINEERING_KEY)
    context = fabricator(game)
    assert (context["categories"], context["category"], [row["label"] for row in context["item_rows"]]) == (
        ["Tool", "Book", "Weapon"], "Tool", ["Wrench (1 ore)", "Screwdriver (1 ore)", "Wirecutters (1 ore)",
                                             "Repair Tool (2 ore)", "Fire Extinguisher (1 ore)",
                                             "Basic Tools (3 ore)", "Gas Analyzer (2 ore)",
                                             "Tank Transfer Valve (3 ore)"])
    assert context["item_rows"][5] == {"id": "basic_tools", "label": "Basic Tools (3 ore)"}
    assert context["ore"] == STARTING_ORE
    game.perform("panel.select", {"index": 5})
    game.perform("panel.create", {})
    assert game.player_data["stores"]["ore"] == STARTING_ORE - 3
    assert game.player_data["inventory"][0]["id"] == "basic_tools"
    assert len(game.player_data["inventory"][0]["attributes"]["contents"]) == 3
    assert feedback(game) == "'Basic Tools' created successfully."
    assert notes(game)[-1] == "Fabricated a Basic Tools (basic_tools) in Engineering."


def test_the_fabricator_needs_ore_from_the_station_stores_and_books_are_free():
    game = in_room(ENGINEERING_KEY)
    game.player_data["stores"]["ore"] = 2
    fabricator(game)
    game.perform("panel.select", {"index": 5})
    game.perform("panel.create", {})
    assert feedback(game) == "Not enough ore in the station stores: a Basic Tools takes 3."
    assert (game.player_data["inventory"], game.player_data["stores"]["ore"]) == ([], 2)
    game.perform("panel.category", {"name": "Book"})
    assert ctx(game)["item_rows"] == [{"id": "welcome_guide", "label": "Welcome Guide"},
                                      {"id": "station_map", "label": "Station Map"}]
    game.perform("panel.select", {"index": 0})
    game.perform("panel.create", {})
    assert (game.player_data["inventory"][0]["id"], game.player_data["stores"]["ore"]) == ("welcome_guide", 2)


def test_examining_a_fabricator_item_keeps_the_text_up():
    game = in_room(ENGINEERING_KEY)
    fabricator(game)
    game.perform("panel.category", {"name": "Book"})
    game.perform("panel.select", {"index": 1})
    game.perform("panel.examine", {})
    shown = ctx(game)["feedback"]
    assert shown["text"].startswith("Examine: ") and shown["until"] is None


def test_the_fabricator_needs_an_item_picked():
    game = in_room(ENGINEERING_KEY)
    fabricator(game)
    game.perform("panel.create", {})
    assert feedback(game) == "Please select a category and an item."
    game.perform("panel.select", {"index": 9})
    assert ctx(game)["selected"] is None
    game.perform("panel.examine", {})
    assert feedback(game) == "Please select a category and an item to examine."
    game.perform("panel.category", {"name": "Weapons"})
    assert ctx(game)["category"] == "Tool"
    assert game.player_data["inventory"] == []


def test_the_engineering_panel_reads_the_battery_and_systems():
    game = engineering_panel(in_room(ENGINEERING_KEY, "Engineering", "Engineer"))
    power = game.player_data["station_power"]
    power.update(battery_level=8.0, solar_charging=False)
    levels(game).update(life_support=0, hallway_lighting=3, security_systems=8)
    context = ctx(game)
    assert (context["battery_status"], context["battery_icon"], context["battery_tone"]) == (
        "Critical power level", "⚠️", "bad")
    systems = {s["key"]: s for s in context["systems"]}
    assert (systems["life_support"]["online"], systems["life_support"]["draw"]) == (
        False, {"text": "Power draw: None (System OFF)", "tone": "bad"})
    assert systems["hallway_lighting"]["draw"] == {"text": "Power draw: 0.09% per minute", "tone": "ok"}
    assert systems["communication_array"]["draw"]["tone"] == "caution"
    assert systems["security_systems"]["draw"]["tone"] == "warn"


@pytest.mark.parametrize("battery, status, icon", [(30.0, "Low power mode", "🔋"), (80.0, "Normal operation", "🔋")])
def test_battery_status_above_critical(battery, status, icon):
    game = engineering_panel(in_room(ENGINEERING_KEY, "Engineering", "Engineer"))
    game.player_data["station_power"]["battery_level"] = battery
    context = ctx(game)
    assert (context["battery_status"], context["battery_icon"]) == (status, icon)


def test_switching_the_solar_array():
    game = engineering_panel(in_room(ENGINEERING_KEY, "Engineering", "Engineer"))
    game.perform("panel.toggle_solar", {})
    assert last_message(game) == ("Solar Control", "Solar arrays activated. Batteries now charging from solar power.")
    game.perform("panel.toggle_solar", {})
    assert last_message(game) == ("Solar Control", "Solar arrays deactivated. Battery charging stopped.")
    assert ctx(game)["solar"] is False


def test_setting_a_system_level_stays_within_0_and_10():
    game = engineering_panel(in_room(ENGINEERING_KEY, "Engineering", "Engineer"))
    game.perform("panel.set_level", {"system": "hallway_lighting", "value": "7"})
    for value in ("11", "-1"):
        game.perform("panel.set_level", {"system": "hallway_lighting", "value": value})
    game.perform("panel.set_level", {"system": "warp_drive", "value": "5"})
    assert levels(game)["hallway_lighting"] == 7
    assert "warp_drive" not in levels(game)


def test_a_power_mode_sets_every_system():
    game = engineering_panel(in_room(ENGINEERING_KEY, "Engineering", "Engineer"))
    game.perform("panel.set_power_mode", {"mode": "emergency"})
    assert (game.player_data["station_power"]["power_mode"], levels(game)) == (
        "emergency", {"life_support": 10, "hallway_lighting": 1, "security_systems": 3, "communication_array": 1})


@pytest.mark.parametrize("action, args", [("panel.set_level", {"system": "hallway_lighting", "value": "2"}),
                                          ("panel.set_power_mode", {"mode": "emergency"})])
def test_lighting_set_from_the_panel_is_no_longer_a_dim_to_undo(action, args):
    game = engineering_panel(in_room(ENGINEERING_KEY, "Engineering", "Engineer"))
    power = game.player_data["station_power"]
    power["dimmed_from"] = 6
    game.perform("panel.set_level", {"system": "security_systems", "value": "4"})
    assert power["dimmed_from"] == 6
    game.perform(action, args)
    assert power["dimmed_from"] is None


def faulted(game, system="security_systems"):
    fault_system(game.player_data["station_power"], system)
    return game


def test_repairing_faulted_lighting_keeps_the_dim_to_undo():
    game = faulted(in_room(ENGINEERING_KEY), "hallway_lighting")
    game.player_data["station_power"]["dimmed_from"] = 6
    repair_system(game, "hallway_lighting")
    assert game.player_data["station_power"]["dimmed_from"] == 6


def test_an_unknown_power_mode_changes_nothing():
    game = engineering_panel(in_room(ENGINEERING_KEY, "Engineering", "Engineer"))
    game.perform("panel.set_power_mode", {"mode": "overdrive"})
    assert (game.player_data["station_power"]["power_mode"], levels(game)) == ("balanced", BALANCED_SYSTEM_LEVELS)


def test_switching_life_support_off_announces_how_long_the_air_will_last():
    game = engineering_panel(in_room(ENGINEERING_KEY, "Engineering", "Engineer"))
    game.perform("panel.set_level", {"system": "life_support", "value": "0"})
    assert panel(game)["type"] == "oxygen_announcement"
    assert len(game.player_data["announcements"]) == 1
    game.perform("panel.acknowledge", {})
    assert reports(game) == [OXYGEN_DEPLETION_FOLLOWUP_TITLE]
    assert f"The air will last about {format_elapsed(AIR_LASTS_SECONDS)}" in last_message(game)[1]
    assert panel(game)["type"] == "engineering_panel"


def test_the_announcement_stays_up_when_the_engineer_changes_job():
    game = engineering_panel(in_room(ENGINEERING_KEY, "Engineering", "Engineer"))
    game.perform("panel.set_level", {"system": "life_support", "value": "0"})
    change_job(game, "Bartender")
    assert panel(game)["type"] == "oxygen_announcement"
    game.perform("panel.acknowledge", {})
    assert (reports(game), panel(game)) == ([OXYGEN_DEPLETION_FOLLOWUP_TITLE], None)


def test_the_announcement_is_made_once():
    game = engineering_panel(in_room(ENGINEERING_KEY, "Engineering", "Engineer"))
    game.perform("panel.set_level", {"system": "life_support", "value": "0"})
    game.ui["panels"].pop()
    game.perform("panel.set_level", {"system": "life_support", "value": "0"})
    levels(game)["life_support"] = 3
    game.perform("panel.set_level", {"system": "life_support", "value": "0"})
    assert len(game.player_data["announcements"]) == 1
    assert [opened["type"] for opened in game.ui["panels"]] == ["engineering_panel"]


def test_life_support_already_at_zero_is_not_announced_again():
    game = new_game("Engineering", "Engineer")
    set_system_level(game, "life_support", 0)
    game.player_data.pop("announcements")
    set_system_level(game, "life_support", 0)
    assert "announcements" not in game.player_data


def test_turning_life_support_back_on_ends_the_announcement():
    game = engineering_panel(in_room(ENGINEERING_KEY, "Engineering", "Engineer"))
    game.perform("panel.set_level", {"system": "life_support", "value": "0"})
    game.ui["panels"].pop()
    game.perform("panel.set_level", {"system": "life_support", "value": "8"})
    assert "announcements" not in game.player_data
    assert game.ui["announcement_active"] is False
    assert last_message(game) == ("Engineering Panel", "Life Support back on at level 8.")


def test_lowering_life_support_to_where_the_pumps_cant_keep_up_warns_once():
    game = engineering_panel(in_room(ENGINEERING_KEY, "Engineering", "Engineer"))
    game.perform("panel.set_level", {"system": "life_support", "value": "5"})
    assert reports(game) == []
    game.perform("panel.set_level", {"system": "life_support", "value": "4"})
    game.perform("panel.set_level", {"system": "life_support", "value": "3"})
    assert reports(game) == [LIFE_SUPPORT_DAMAGE_BEGIN_TITLE]


def test_a_faulted_system_shows_on_the_panel_and_stays_off():
    game = engineering_panel(faulted(in_room(ENGINEERING_KEY, "Engineering", "Engineer")))
    system = next(s for s in ctx(game)["systems"] if s["key"] == "security_systems")
    assert (system["faulted"], system["value"], system["online"]) == (True, 0, False)
    game.perform("panel.set_level", {"system": "security_systems", "value": "5"})
    assert last_message(game) == ("System Fault", "Security Systems is faulted. Repair it before powering it back up.")
    game.perform("panel.set_level", {"system": "security_systems", "value": "0"})
    game.perform("panel.set_power_mode", {"mode": "high"})
    assert levels(game)["security_systems"] == 0
    assert levels(game)["communication_array"] == POWER_MODE_LEVELS["high"]["communication_array"]


def test_repairing_needs_tools_and_a_wrench_alone_is_not_enough():
    game = engineering_panel(faulted(in_room(ENGINEERING_KEY, "Engineering", "Engineer")))
    give(game, "wrench")
    game.perform("panel.repair", {"system": "security_systems"})
    assert last_message(game) == ("Repair", "You need Basic Tools or a Repair Tool to repair the Security Systems.")
    assert game.player_data["station_power"]["faults"] == ["security_systems"]


@pytest.mark.parametrize("where", ["inventory", "hand"])
def test_repairing_with_tools_brings_the_system_back_at_the_level_it_had(where):
    game = engineering_panel(in_room(ENGINEERING_KEY, "Engineering", "Engineer"))
    game.perform("panel.set_level", {"system": "security_systems", "value": "4"})
    faulted(game)
    if where == "inventory":
        give(game, "basic_tools")
    else:
        hold(game, right="repair_tool")
    game.perform("panel.set_power_mode", {"mode": "low"})
    game.perform("panel.repair", {"system": "security_systems"})
    name = "Basic Tools" if where == "inventory" else "Repair Tool"
    power = game.player_data["station_power"]
    assert (power["faults"], power["fault_levels"], levels(game)["security_systems"]) == ([], {}, 4)
    assert last_message(game) == ("Repair", f"You repair the Security Systems with the {name}. It is back online.")
    assert notes(game)[-1] == f"Repaired the Security Systems with the {name}."


def test_a_panel_left_open_stops_working_when_the_engineer_changes_job():
    game = engineering_panel(give(faulted(in_room(ENGINEERING_KEY, "Engineering", "Engineer")), "repair_tool"))
    power = game.player_data["station_power"]
    before = (power["solar_charging"], power["power_mode"], dict(power["system_levels"]), list(power["faults"]))
    change_job(game, "Bartender")
    game.perform("panel.toggle_solar", {})
    assert (power["solar_charging"], power["power_mode"], power["system_levels"], power["faults"]) == before
    assert (game.ui["panels"], messages(game)) == ([], [])


def test_only_faulted_systems_are_repaired():
    game = engineering_panel(give(faulted(in_room(ENGINEERING_KEY, "Engineering", "Engineer")), "repair_tool"))
    game.perform("panel.repair", {"system": "life_support"})
    assert (game.player_data["station_power"]["faults"], messages(game)) == (["security_systems"], [])


def test_the_engineer_only_talks_when_they_are_in():
    game = in_room(ENGINEERING_KEY)
    away(crew(game, "Engineer"))
    game.perform("room.talk_to_engineer", {})
    assert messages(game) == []


def test_switching_a_system_off_or_back_on_is_logged_and_other_moves_are_not():
    game = engineering_panel(in_room(ENGINEERING_KEY, "Engineering", "Engineer"))
    game.perform("panel.set_level", {"system": "security_systems", "value": "4"})
    assert reports(game) == []
    game.perform("panel.set_level", {"system": "security_systems", "value": "0"})
    assert last_message(game) == ("Engineering Panel", "Security Systems switched off.")
    game.perform("panel.set_level", {"system": "security_systems", "value": "6"})
    assert last_message(game) == ("Engineering Panel", "Security Systems back on at level 6.")
    assert reports(game) == ["Engineering Panel", "Engineering Panel"]


def test_switching_categories_clears_what_the_fabricator_last_said():
    game = in_room(ENGINEERING_KEY)
    fabricator(game)
    game.perform("panel.select", {"index": 0})
    game.perform("panel.examine", {})
    assert ctx(game)["feedback"] is not None
    game.perform("panel.category", {"name": "Book"})
    assert ctx(game)["feedback"] is None


def test_a_click_on_a_fabricator_row_from_another_category_picks_nothing(app):
    game = in_room(ENGINEERING_KEY)
    fabricator(game)
    screwdriver = clicks(html(app, game), "Screwdriver (1 ore)")[0]
    game.perform("panel.category", {"name": "Book"})
    game.perform(*screwdriver)
    assert ctx(game)["selected"] is None
    game.perform("panel.category", {"name": "Tool"})
    game.perform(*screwdriver)
    assert ctx(game)["selected"] == 1
