from helpers import ctx, give, last_message, new_game, notes, panel, reports, tick_after
from space_online.game.maps.donut import QUARTERS_KEY
from space_online.game.special_rooms.quarters import REST_HEAL_PER_MINUTE


def test_the_locker_hands_items_over_and_takes_them_back():
    game = new_game()
    game.perform("room.storage", {})
    context = ctx(game)
    assert [row["label"] for row in context["locker"]] == ["Welcome Guide", "Station Map", "Emergency Rations",
                                                           "Basic Tools", "Medkit"]
    game.perform("panel.take", {"index": 4})
    assert ctx(game)["inventory"] == [{"id": "medkit", "label": "Medkit"}]
    game.perform("panel.store", {"index": 0})
    assert ctx(game)["locker"][-1]["label"] == "Medkit"
    assert notes(game) == ["Took Medkit (medkit) from locker.", "Stored Medkit (medkit) in locker."]
    game.perform("panel.take", {"index": 9})
    game.perform("panel.store", {"index": 9})
    assert (reports(game), len(notes(game))) == ([], 2)


def test_storing_more_of_an_item_adds_to_its_row_in_the_locker():
    game = give(new_game(), "snack", "snack", "snack")
    game.perform("room.storage", {})
    for _ in range(3):
        game.perform("panel.store", {"index": 0})
    assert [row["label"] for row in ctx(game)["locker"]][5:] == ["Snack x 3"]
    game.perform("panel.take", {"index": 5})
    assert ctx(game)["inventory"] == [{"id": "snack", "label": "Snack x 3"}]


def test_the_quarters_screen_shows_the_players_name_job_and_credits():
    game = new_game()
    screen = game.view()["screen"]
    assert (screen["type"], screen["name"], screen["job"], screen["credits"]) == (
        "quarters", "Ada", "Staff Assistant", game.player_data["credits"])


def test_the_computer_opens_the_stock_market():
    game = new_game()
    game.perform("room.computer", {})
    assert (panel(game)["type"], ctx(game)) == ("computer", {})
    game.perform("panel.stock_market", {})
    assert panel(game)["type"] == "stock_market"


def test_a_name_that_is_not_one_of_the_rooms_actions_does_nothing():
    game = new_game()
    for name in ("not_an_action", "view"):
        game.perform(f"room.{name}", {})
    assert (game.location_key(), game.ui["panels"], reports(game)) == (QUARTERS_KEY, [], [])


def test_the_door_leads_out_to_the_hallway():
    game = new_game()
    game.perform("room.door", {})
    assert game.player_data["location"] == {"x": 0, "y": 0}


def test_resting_in_bed_mends_limbs_until_you_get_up_or_leave():
    game = new_game()
    game.player_data["limbs"].update(head=50, chest=97)
    game.perform("room.bed", {})
    assert last_message(game) == ("Bed", "You lie down to rest. Your limbs will mend while you stay in bed.")
    assert game.view()["screen"]["resting"] is True
    tick_after(game)
    assert (game.player_data["limbs"]["head"], game.player_data["limbs"]["chest"]) == (50 + REST_HEAL_PER_MINUTE, 100)
    game.perform("room.bed", {})
    assert last_message(game) == ("Bed", "You get out of bed.")
    tick_after(game)
    assert game.player_data["limbs"]["head"] == 50 + REST_HEAL_PER_MINUTE
    game.perform("room.bed", {})
    game.perform("room.door", {})
    tick_after(game)
    assert (game.player_data["resting"], game.player_data["limbs"]["head"]) == (False, 50 + REST_HEAL_PER_MINUTE)


def test_a_short_rest_adds_up_over_ticks():
    game = new_game()
    game.player_data["limbs"]["head"] = 50
    game.perform("room.bed", {})
    tick_after(game, 3)
    assert game.player_data["limbs"]["head"] == 50
    tick_after(game, 3)
    assert game.player_data["limbs"]["head"] == 51
