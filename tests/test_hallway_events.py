import pytest

from helpers import drain, fix_random, give_duty, happen, new_game, notes, pda_messages, prefer, recorder
from space_online.game.helper_methods import random_events
from space_online.game.helper_methods.errands import MAX_OPEN_DUTIES
from space_online.game.helper_methods.jail import is_jailed
from space_online.game.maps.donut import BAR_KEY, SECURITY_KEY
from space_online.game.objects.items import ALL_ITEMS, get_item_definition


def test_most_steps_have_no_event(monkeypatch):
    game = new_game()
    fix_random(monkeypatch, random_events, roll=random_events.HALLWAY_EVENT_CHANCE)
    random_events.maybe_trigger_hallway_event(game)
    assert drain(game) == []


def test_found_credits(monkeypatch):
    game = new_game()
    message = happen(monkeypatch, game, "Found Credits")
    assert message == "You found some credits on the floor!\n\nYou gained 200 credits."
    assert game.player_data["credits"] == 1200
    assert notes(game) == ["Found 200 credits. New balance: 1200 credits."]
    assert game.event_messages is None


def test_a_supply_crate_leaves_its_item_on_the_floor_to_pick_up(monkeypatch):
    game = new_game()
    first = next(iter(ALL_ITEMS))
    message = happen(monkeypatch, game, "Supply Crate")
    assert message.endswith(f"You found {ALL_ITEMS[first]['name']}. It's on the floor here.")
    assert ([item["id"] for item in game.floor_here()], game.player_data["inventory"]) == ([first], [])
    game.perform("game.pick_up", {"index": 0})
    assert ([item["id"] for item in game.player_data["inventory"]], game.floor_here()) == ([first], [])


def test_a_market_tip(monkeypatch):
    game = new_game()
    message = happen(monkeypatch, game, "Market Tip")
    tips = [f"Overheard in the hall: {item['text']}." for item in game.player_data["stock_market"]["news"]]
    assert message.removeprefix("You overheard a market tip.\n\n") in tips
    assert notes(game)[-1].removeprefix("Market Tip: ") in tips


def test_a_market_tip_with_no_news_to_pin_it_on(monkeypatch):
    game = new_game()
    game.player_data["stock_market"]["news"] = []
    message = happen(monkeypatch, game, "Market Tip")
    assert message.endswith("You heard a stock tip, but there is no market news to pin it on.")
    assert notes(game) == []


@pytest.mark.parametrize("title", ["Lost Tourist", "Recycled Air Whiff", "Graffiti Tag"])
def test_flavour_events_change_nothing(monkeypatch, title):
    game = new_game()
    message = happen(monkeypatch, game, title)
    assert "\n\n" not in message
    assert (game.player_data["credits"], notes(game)) == (1000, [])


def test_a_station_announcement(monkeypatch):
    game = new_game()
    message = happen(monkeypatch, game, "Announcement")
    assert message.endswith("The PA system crackles: 'Reminder to all crew: safety protocols must be followed at all "
                            "times.'")


def test_with_the_communication_array_off_the_pa_gives_only_static(monkeypatch):
    game = new_game()
    game.player_data["station_power"]["system_levels"]["communication_array"] = 0
    message = happen(monkeypatch, game, "Announcement")
    assert message.endswith("The PA speakers crackle, but only static comes through.")
    assert "Reminder" not in message


def test_a_maintenance_bot(monkeypatch):
    message = happen(monkeypatch, new_game(), "Bot Moves By", pick=prefer("maintenance"))
    assert message.endswith("A maintenance bot rolls past, scrubbing the floor as it goes.")


def test_a_security_bot_passes_an_honest_player(monkeypatch):
    game = new_game()
    message = happen(monkeypatch, game, "Bot Moves By", pick=prefer("security"))
    assert message.endswith("A security bot scans you briefly and continues on its patrol.")


def test_a_security_bot_arrests_a_wanted_player(monkeypatch):
    game = new_game()
    game.player_data.update(warrant=True, warrant_reason="Smuggling")
    message = happen(monkeypatch, game, "Bot Moves By", pick=prefer("security"))
    assert message.endswith("A security bot locks onto you. You are wanted, and you are under arrest!\n"
                            "Charge: Smuggling")
    assert is_jailed(game.player_data)


def test_a_bot_arrest_does_not_page_over_what_already_lies_in_the_cell(monkeypatch):
    game = new_game()
    game.player_data.update(warrant=True, warrant_reason="Smuggling")
    game.player_data["floor"][SECURITY_KEY] = [get_item_definition("snack")]
    happen(monkeypatch, game, "Bot Moves By", pick=prefer("security"))
    assert (is_jailed(game.player_data), pda_messages(game)) == (True, [])


def test_a_medical_bot_with_nothing_to_treat(monkeypatch):
    message = happen(monkeypatch, new_game(), "Bot Moves By", pick=prefer("medical"))
    assert message.endswith("A medical bot stops beside you and runs a quick diagnostic.\n"
                            "A medical bot scans you, finds nothing to treat, and rolls away.")


def test_a_medical_bot_heals_a_limb(monkeypatch):
    game = new_game()
    game.player_data["limbs"]["head"] = 50
    message = happen(monkeypatch, game, "Bot Moves By", pick=prefer("medical"))
    assert message.endswith("Your Head was healed by 5% and is now at 55%.")
    assert notes(game) == ["Medical bot healed Head: +5% (from 50% to 55%)"]


def test_a_medical_bot_treats_damage(monkeypatch):
    game = new_game()
    game.player_data["damage"]["poison"] = 3
    message = happen(monkeypatch, game, "Bot Moves By",
                     pick=lambda options: "medical" if "medical" in options else options[-1])
    assert message.endswith("Your poison damage was reduced by 3% (now 0%).")
    assert notes(game) == ["Medical bot treated poison damage: -3% (from 3% to 0%)"]


def test_a_vending_machine_spits_at_you(monkeypatch):
    game = new_game()
    message = happen(monkeypatch, game, "Vending Machine Malfunction", pick=prefer("spit_out"))
    assert message.endswith("The machine violently spits something out at you!\n"
                            "Your Head took 5% damage and is now at 95%.")


@pytest.mark.parametrize("outcome, ending", [
    ("stuck", "You see a snack stuck against the glass, just out of reach."),
    ("free_snack", "The machine clunks and a free snack drops into the tray.\n"
                   "A free Snack drops into the tray. It's on the floor here."),
])
def test_a_vending_machine_sticks_or_pays_out(monkeypatch, outcome, ending):
    game = new_game()
    message = happen(monkeypatch, game, "Vending Machine Malfunction", pick=prefer(outcome))
    assert message.endswith(ending)
    assert game.player_data["inventory"] == []
    assert [item["id"] for item in game.floor_here()] == (["snack"] if outcome == "free_snack" else [])


def test_lost_credits_and_a_bumped_head(monkeypatch):
    game = new_game()
    message = happen(monkeypatch, game, "Lost Credits")
    assert message.endswith("\n\nYou lost 50 credits.\nYour Head took 10% damage and is now at 90%.")
    assert game.player_data["credits"] == 950


def test_losing_more_credits_than_you_carry_reports_what_you_lost(monkeypatch):
    game = new_game()
    game.player_data["credits"] = 20
    message = happen(monkeypatch, game, "Lost Credits")
    assert game.player_data["credits"] == 0
    assert "You lost 20 credits." in message


@pytest.mark.parametrize("title, limbs, damage", [
    ("Small Explosion", {"head": 75}, {"burn": 15}),
    ("Slip and Fall", {"head": 80}, {}),
    ("Steam Leak", {"left_arm": 90}, {"burn": 30}),
    ("Falling Debris", {"head": 65}, {}),
    ("Maintenance Accident", {"right_leg": 80}, {}),
    ("Chemical Spill", {"left_leg": 90}, {"burn": 15, "poison": 20}),
])
def test_bad_events_hurt(monkeypatch, title, limbs, damage):
    game = new_game()
    happen(monkeypatch, game, title)
    for limb, health in limbs.items():
        assert game.player_data["limbs"][limb] == health
    assert {key: value for key, value in game.player_data["damage"].items() if value} == damage


def test_a_steam_leak_scalds_an_arm_without_calling_it_blunt(monkeypatch):
    game = new_game()
    message = happen(monkeypatch, game, "Steam Leak")
    assert "Your Left Arm took 10% damage and is now at 90%." in message
    assert "blunt" not in message.lower()
    assert notes(game)[-2] == "Suffered damage to Left Arm: Took 10% damage (from 100% to 90%)"


def test_damage_tops_out_at_100(monkeypatch):
    game = new_game()
    game.player_data["damage"]["burn"] = 95
    message = happen(monkeypatch, game, "Steam Leak")
    assert game.player_data["damage"]["burn"] == 100
    assert message.endswith("You suffered 30% burn damage! Total burn damage: 100%.")


def test_effects_outside_an_event_report_on_their_own():
    game = new_game()
    random_events.add_credits(game, 5)
    assert drain(game) == [{"title": "Credits Added", "message": "You gained 5 credits.", "kind": "info"}]


def test_hallway_events_still_happen_while_the_board_is_full(monkeypatch):
    game = new_game()
    for _ in range(MAX_OPEN_DUTIES):
        give_duty(game, kind="help", room=BAR_KEY, summary="Busy")
    assert happen(monkeypatch, game, "Lost Tourist").startswith("A confused visitor")


def test_hallway_events_never_bring_job_events(monkeypatch):
    game = new_game()
    pick = recorder()
    fix_random(monkeypatch, random_events, pick=pick, randint=lambda low, high: low)
    random_events.maybe_trigger_hallway_event(game)
    assert pick.offered[0] == ["good", "neutral", "bad"]
    assert game.player_data["duties"] == []
