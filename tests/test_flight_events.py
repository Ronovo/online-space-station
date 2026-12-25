import pytest

from helpers import (
    board_shuttle,
    by_title,
    choose,
    drain,
    event_title,
    fix_random,
    give,
    happen,
    new_game,
    prefer,
    recorder,
    said,
    seat,
    stowaway,
)
from space_online.game.helper_methods import flight_events, random_events, rounds
from space_online.game.helper_methods.rounds import FLIGHT_EVENT_RANGE_SECONDS, SHUTTLE_TRANSIT_SECONDS, tick_round
from space_online.game.maps.donut import DEPARTURES_KEY, location_from_key
from space_online.game.objects.chemicals import STORE_REMEDY_IDS
from space_online.game.objects.items import ALL_ITEMS, BOMB_ID, PDA_ID


def flying(strapped=True, seats=0):
    """A game in its shuttle's flight, with the first seats crew members aboard, unhurt and nothing logged yet."""
    game = board_shuttle(new_game())
    seat(*game.station_crew[:seats])
    game.player_data["round"]["strapped"] = strapped
    game.player_data["game_clock"]["elapsed_seconds"] = game.player_data["round"]["shuttle"]["until"]
    tick_round(game)
    game.player_data["limbs"] = {limb: 100 for limb in game.player_data["limbs"]}
    drain(game)
    return game


def in_flight(monkeypatch, game, title, pick=lambda options: options[0], roll=0.0):
    """Make the in-flight event called title happen; every other random pick goes through pick and roll."""
    fix_random(monkeypatch, random_events, flight_events, roll=roll, pick=by_title(title, pick))
    game.player_data["game_clock"]["elapsed_seconds"] = game.player_data["round"]["flight_event_at"]
    flight_events.tick_flight_event(game)
    return drain(game)


def test_one_thing_happens_on_the_flight_at_a_time_picked_as_the_shuttle_leaves():
    game = flying()
    round_ = game.player_data["round"]
    departed = round_["shuttle"]["until"] - SHUTTLE_TRANSIT_SECONDS
    low, high = FLIGHT_EVENT_RANGE_SECONDS
    assert departed + low <= round_["flight_event_at"] <= departed + high
    game.player_data["game_clock"]["elapsed_seconds"] = round_["flight_event_at"] - 1
    flight_events.tick_flight_event(game)
    assert drain(game) == []
    game.player_data["game_clock"]["elapsed_seconds"] = round_["flight_event_at"]
    flight_events.tick_flight_event(game)
    assert len(drain(game)) == 1
    assert round_["flight_event_at"] is None
    flight_events.tick_flight_event(game)
    assert drain(game) == []


def test_nothing_happens_on_the_flight_while_the_shuttle_is_docked():
    game = board_shuttle(new_game())
    drain(game)
    assert game.player_data["round"]["flight_event_at"] is None
    flight_events.tick_flight_event(game)
    assert drain(game) == []


def test_a_fight_aboard_takes_the_place_of_the_flight_event(monkeypatch):
    game = flying()
    stowaway(game)
    game.player_data["game_clock"]["elapsed_seconds"] = 10 ** 6
    flight_events.tick_flight_event(game)
    assert (game.player_data["round"]["flight_event_at"], drain(game)) == (None, [])

    monkeypatch.setattr(rounds, "DEPARTURE_HOOKS", [stowaway])
    assert flying().player_data["round"]["flight_event_at"] is None


def coffee(game):
    give(game, "drink_coffee")


def test_turbulence_spares_a_player_who_is_strapped_in(monkeypatch):
    game = flying()
    coffee(game)
    assert said(in_flight(monkeypatch, game, "Turbulence")) == [
        "The shuttle bucks and drops through a patch of turbulence.\n\nYou are held fast and ride it out."]
    assert (set(game.player_data["limbs"].values()), len(game.player_data["inventory"])) == ({100}, 1)


@pytest.mark.parametrize("carrying, spilled", [(True, "\nYour coffee goes everywhere."), (False, "")])
def test_turbulence_throws_a_player_who_is_up_and_spills_their_coffee(monkeypatch, carrying, spilled):
    game = flying(strapped=False)
    if carrying:
        coffee(game)
    assert said(in_flight(monkeypatch, game, "Turbulence")) == [
        "The shuttle bucks and drops through a patch of turbulence.\n\nYour Head took 15% damage and is now "
        f"at 85%.{spilled}"]
    assert game.player_data["inventory"] == []


def test_giving_a_crew_member_taken_ill_the_remedy_they_need(monkeypatch):
    game = flying(seats=1)
    patient = game.station_crew[0]
    give(game, "antitoxin")
    credits = game.player_data["credits"]
    assert said(in_flight(monkeypatch, game, "Taken Ill", pick=prefer("antitoxin"))) == [
        f"{patient['name']} ({patient['job']}) is doubled over with food poisoning."]
    assert game.view()["choice"]["buttons"] == ["Give Them a Remedy", "Leave It to the Medics"]
    choose(game, "Give Them a Remedy")
    assert said(drain(game)) == [
        f"You give {patient['name']} your Antitoxin. They feel better at once and pay you 80 credits."]
    assert (game.player_data["credits"], game.player_data["inventory"]) == (credits + 80, [])


@pytest.mark.parametrize("remedy, hint", [
    ("antitoxin", " Maybe if I had an Antitoxin, I could have helped them."),
    ("burn_salve", " Maybe if I had a Burn Salve, I could have helped them."),
])
def test_leaving_them_to_the_medics_wonders_what_would_have_helped(monkeypatch, remedy, hint):
    game = flying(seats=1)
    patient = game.station_crew[0]
    in_flight(monkeypatch, game, "Taken Ill", pick=prefer(remedy))
    assert game.view()["choice"]["buttons"] == ["Leave It to the Medics"]
    choose(game, "Leave It to the Medics")
    assert said(drain(game)) == [f"You leave {patient['name']} to the shuttle's medics.{hint}"]


def test_leaving_them_to_the_medics_with_the_remedy_in_hand_gives_no_hint(monkeypatch):
    game = flying(seats=1)
    give(game, "healing_gel")
    in_flight(monkeypatch, game, "Taken Ill", pick=prefer("healing_gel"))
    choose(game, "Leave It to the Medics")
    assert said(drain(game)) == [f"You leave {game.station_crew[0]['name']} to the shuttle's medics."]
    assert len(game.player_data["inventory"]) == 1


def test_a_remedy_given_away_before_the_answer_is_not_given_twice(monkeypatch):
    game = flying(seats=1)
    give(game, "oxygen_tonic")
    in_flight(monkeypatch, game, "Taken Ill", pick=prefer("oxygen_tonic"))
    game.player_data["inventory"] = []
    credits = game.player_data["credits"]
    choose(game, "Give Them a Remedy")
    assert (drain(game), game.player_data["credits"]) == ([], credits)


def test_nobody_is_taken_ill_with_nobody_in_the_seats(monkeypatch):
    game = flying()
    game.station_crew[0].update(location=location_from_key(DEPARTURES_KEY), in_jail=True)
    pick = recorder()
    fix_random(monkeypatch, random_events, flight_events, pick=pick)
    game.player_data["game_clock"]["elapsed_seconds"] = game.player_data["round"]["flight_event_at"]
    flight_events.tick_flight_event(game)
    assert [event_title(event) for event in pick.offered[0]] == ["Turbulence", "Loose Cargo", "Central Command"]


def test_every_remedy_has_an_ailment_it_treats():
    treated = [target for remedy in STORE_REMEDY_IDS for target in ALL_ITEMS[remedy]["attributes"]["heals"]]
    assert sorted(treated) == sorted(flight_events.FLIGHT_AILMENTS)


@pytest.mark.parametrize("roll, hurt", [(0.0, ["Injury", "Item Found"]), (0.99, ["Item Found"])])
def test_grabbing_loose_cargo_gets_an_item_and_maybe_a_knock(monkeypatch, roll, hurt):
    game = flying()
    assert said(in_flight(monkeypatch, game, "Loose Cargo", roll=roll)) == [
        "A crate breaks loose from the cargo netting and slides down the aisle toward you."]
    choose(game, "Grab It")
    assert [line["title"] for line in drain(game)] == hurt
    assert len(game.player_data["inventory"]) == 1


@pytest.mark.parametrize("item_id", [BOMB_ID, "energy_sword", PDA_ID])
def test_a_found_item_is_never_a_bomb_an_energy_sword_or_a_pda(monkeypatch, item_id):
    game = new_game()
    happen(monkeypatch, game, "Supply Crate", pick=prefer(item_id))
    assert item_id not in [item["id"] for item in game.floor_here()]
    game = flying()
    in_flight(monkeypatch, game, "Loose Cargo", pick=prefer(item_id))
    choose(game, "Grab It")
    assert item_id not in [item["id"] for item in game.player_data["inventory"]]


def test_letting_loose_cargo_slide(monkeypatch):
    game = flying()
    in_flight(monkeypatch, game, "Loose Cargo")
    choose(game, "Let It Slide")
    assert said(drain(game)) == ["You let it slide. It thuds against the bulkhead and stays there."]
    assert game.player_data["inventory"] == []


@pytest.mark.parametrize("label, reply", [
    ("It Went Well", "You tell Central Command the shift went well. They log it and sign off."),
    ("It Was Rough", "You tell Central Command it was a rough shift. They promise a full debrief and sign off."),
])
def test_central_command_asks_how_the_shift_went(monkeypatch, label, reply):
    game = flying()
    assert [line["title"] for line in in_flight(monkeypatch, game, "Central Command")] == ["Central Command"]
    choose(game, label)
    assert said(drain(game)) == [reply]
