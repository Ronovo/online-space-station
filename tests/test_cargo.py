import pytest

from helpers import (
    at,
    away,
    carried,
    change_job,
    crew,
    ctx,
    duty,
    duty_id,
    feedback,
    fix_random,
    give,
    give_duty,
    html,
    hurt_badly,
    in_room,
    job_event,
    labels,
    last_message,
    messages,
    new_game,
    notes,
    panel,
    pda_messages,
    reopen,
)
from space_online.game.helper_methods import gas_mix
from space_online.game.helper_methods.antagonists import incident_log_panel
from space_online.game.helper_methods.artifacts import EXPORT_VALUE, mark_analysed, new_artifact
from space_online.game.helper_methods.atmos import CANISTER_FILL, CANISTER_SLOTS
from space_online.game.helper_methods.hazards import set_hazard
from space_online.game.helper_methods.stores import STARTING_ORE
from space_online.game.maps.donut import (
    CARGO_KEY,
    ENGINEERING_KEY,
    MEDBAY_KEY,
    MINING_KEY,
    ROOMS,
    hallway_neighbors,
)
from space_online.game.objects.botany_items import BOTANY_ITEMS, BOTANY_SEED_IDS
from space_online.game.objects.gases import CANISTER, DANGEROUS_GASES
from space_online.game.objects.items import add_to_inventory, get_item_definition
from space_online.game.objects.mining_items import ORE_VALUES
from space_online.game.special_rooms import cargo as cargo_room
from space_online.game.special_rooms.cargo import (
    CANISTER_PRICES,
    CARGO_DELIVERY_SECONDS,
    COUNTER_PRICES,
    DANGEROUS_ORDERS_ALLOWED,
    MUTANT_EXPORT_VALUE,
    NOTHING_TO_EXPORT,
    ORDER_ALERT_CHANCE,
    ORDER_PRICES,
    PRODUCE_EXPORT_VALUE,
    REQUEST_DECISION_SECONDS_RANGE,
    REQUEST_PRICES,
    STOCKPILING,
    export_value,
    tick_cargo,
)


def in_cargo():
    return in_room(CARGO_KEY)


def at_station():
    return in_room(CARGO_KEY, "Supply", "Quartermaster", "cargo_station")


def test_the_cargo_bay_is_off_the_northeast_hallway_next_to_the_mining_bay():
    game = new_game("Supply", "Quartermaster")
    game.player_data["location"] = {"x": 5, "y": 1}
    assert game.view()["screen"]["name"] == "Cargo Bay Entrance"
    assert hallway_neighbors(5, 1)["east"] == ROOMS[MINING_KEY].hallway
    game.perform("game.enter_room", {"room_key": CARGO_KEY})
    assert labels(game) == ["Enter Cargo Station", "Lock/Unlock Door", "Room Options"]
    assert game.player_data["cargo"] == {"orders": [], "arrived": [], "requests": [], "pickups": [], "canisters": [],
                                         "gas_orders": 0}


def test_visitors_buy_supplies_and_sell_exports_while_the_quartermaster_is_in():
    game = in_cargo()
    credits = game.player_data["credits"]
    assert labels(game) == ["Buy Supplies", "Order Console", "Export Counter", NOTHING_TO_EXPORT]
    game.perform("room.buy_supplies", {})
    context = ctx(game)
    assert (panel(game)["type"], context["goods"][0]) == (
        "supply_counter", {"id": "snack", "name": "Snack", "price": COUNTER_PRICES["snack"]})
    game.perform("panel.buy", {"item_id": "medkit"})
    assert (carried(game), game.player_data["credits"]) == ({"medkit": 1}, credits - COUNTER_PRICES["medkit"])
    game.perform("game.close_panel", {})
    give(game, "tomato")
    game.perform("room.sell_exports", {"name": "Tomato"})
    assert (carried(game), game.player_data["credits"]) == (
        {"medkit": 1}, credits - COUNTER_PRICES["medkit"] + PRODUCE_EXPORT_VALUE)


def test_the_counters_are_shut_while_the_quartermaster_is_away_and_the_station_is_for_cargo_staff():
    game = in_cargo()
    away(crew(game, "Quartermaster"))
    assert labels(game)[0] == "The quartermaster is away from the bay."
    game.ui["room_mode"] = "cargo_station"
    assert labels(game)[0] == "The quartermaster is away from the bay."


def test_the_export_counter_buys_ore_produce_mutants_and_analysed_artifacts():
    game = give(at_station(), "iron_ore", "iron_ore", "gold_ore", "tomato", "golden_apple", "medkit")
    credits = game.player_data["credits"]
    artifact, unknown = new_artifact(), new_artifact()
    mark_analysed(artifact)
    for item in (artifact, unknown):
        add_to_inventory(game.player_data, item)
    assert [export_value(item) for item in (artifact, unknown, get_item_definition("medkit"))] == [EXPORT_VALUE, 0, 0]
    game.perform("room.sell_exports", {})
    total = (2 * ORE_VALUES["iron_ore"] + ORE_VALUES["gold_ore"] + PRODUCE_EXPORT_VALUE + MUTANT_EXPORT_VALUE
             + EXPORT_VALUE)
    assert last_message(game) == ("Export Counter", "You sell 2 Iron Ore, 1 Gold Ore, 1 Tomato, 1 Golden Apple, "
                                                    f"1 {artifact['name']} for {total} credits.")
    assert game.player_data["credits"] == credits + total
    assert [item["id"] for item in game.player_data["inventory"]] == ["medkit", "alien_artifact"]
    assert game.player_data["stores"]["ore"] == STARTING_ORE + 3
    game.perform("room.sell_exports", {})
    assert last_message(game) == ("Export Counter", "You have nothing the export counter takes. It buys ore, produce "
                                                    "and analysed artifacts.")


def test_every_botany_harvest_sells_at_the_export_counter_plain_aloe_too():
    harvests = [BOTANY_ITEMS[seed]["attributes"]["produces"] for seed in BOTANY_SEED_IDS]
    assert [export_value(get_item_definition(item_id)) for item_id in harvests] == (
        [PRODUCE_EXPORT_VALUE] * len(harvests))
    game = give(at_station(), "aloe")
    credits = game.player_data["credits"]
    game.perform("room.sell_exports", {"name": "Aloe"})
    assert last_message(game) == ("Export Counter", f"You sell 1 Aloe for {PRODUCE_EXPORT_VALUE} credits.")
    assert (carried(game), game.player_data["credits"]) == ({}, credits + PRODUCE_EXPORT_VALUE)


def test_ordering_supplies_costs_credits_and_they_dock_later():
    game = at_station()
    credits = game.player_data["credits"]
    assert labels(game) == ["Cargo Station", "Orders on the way: 0", "Order Supplies", "Collect Deliveries (0)",
                            "Export Counter", NOTHING_TO_EXPORT, "Back to Station Menu"]
    game.perform("room.collect_deliveries", {})
    assert last_message(game) == ("Cargo Bay", "Nothing has docked yet.")
    game.perform("room.show_orders", {})
    assert ctx(game)["goods"][3] == {"id": "medkit", "name": "Medkit", "price": ORDER_PRICES["medkit"]}
    game.perform("panel.order", {"item_id": "medkit"})
    game.perform("panel.order", {"item_id": "snack"})
    game.perform("panel.order", {"item_id": "energy_sword"})
    context = ctx(game)
    assert context["orders"] == [{"name": "Medkit", "left": "1m 30s"}, {"name": "Snack", "left": "1m 30s"}]
    assert context["feedback"]["text"] == "Ordered a Snack. Its supply pod docks in 1m 30s."
    assert game.player_data["credits"] == credits - ORDER_PRICES["medkit"] - ORDER_PRICES["snack"]
    assert notes(game)[-1] == "Ordered a Snack from Central Command for 5 credits."

    at(game, CARGO_DELIVERY_SECONDS - 1, tick_cargo)
    assert game.player_data["cargo"]["arrived"] == [] and len(messages(game)) == 1
    at(game, CARGO_DELIVERY_SECONDS, tick_cargo)
    assert last_message(game) == ("Cargo Bay", "A supply pod has docked at the Cargo Bay with Medkit, Snack.")
    game.ui["panels"] = []
    assert labels(game)[1:4] == ["Orders on the way: 0", "Order Supplies", "Collect Deliveries (2)"]
    game.perform("room.collect_deliveries", {})
    assert (carried(game), game.player_data["cargo"]["orders"], game.player_data["cargo"]["arrived"]) == (
        {"medkit": 1, "snack": 1}, [], [])
    assert last_message(game) == ("Cargo Bay", "You take Medkit, Snack off the conveyor.")


def test_supplies_with_a_plural_name_are_ordered_as_some_of_them():
    game = at_station()
    game.perform("room.show_orders", {})
    game.perform("panel.order", {"item_id": "emergency_rations"})
    assert feedback(game) == "Ordered some Emergency Rations. Its supply pod docks in 1m 30s."
    assert notes(game)[-1] == "Ordered some Emergency Rations from Central Command for 15 credits."
    game.perform("panel.order", {"item_id": "Plasma"})
    assert notes(game)[-1] == "Ordered a Canister of Plasma from Central Command for 150 credits."


def test_the_order_console_shows_what_is_on_the_way(app):
    game = at_station()
    game.perform("room.show_orders", {})
    assert "Nothing is on its way." in html(app, game)
    game.perform("panel.order", {"item_id": "pickaxe"})
    page = html(app, game)
    assert "Pickaxe - docks in 1m 30s" in page and "Ordered a Pickaxe." in page


def test_the_quartermaster_gets_supply_requests_from_the_departments(monkeypatch):
    game = new_game("Supply", "Quartermaster")
    event = job_event(monkeypatch, game)
    assert (event["title"], event["desc"]) == (
        "Supply Request", "The Doctor needs a medkit. Deliver it to the MedBay for 160 credits.")
    event["effect"]()
    assert (duty(game)["item"], duty(game)["room"]) == ("medkit", MEDBAY_KEY)


def test_a_supply_request_for_something_with_a_plural_name_asks_for_some(monkeypatch):
    event = job_event(monkeypatch, new_game("Supply", "Quartermaster"),
                      pick=lambda options: next(o for o in options if o[2] == "emergency_rations"))
    assert event["desc"] == "The Chef needs some emergency rations. Deliver it to the Kitchen for 160 credits."


def test_the_export_counter_sells_one_kind_of_thing_at_a_time():
    game = give(in_cargo(), "iron_ore", "iron_ore", "gold_ore", "tomato", "medkit")
    credits = game.player_data["credits"]
    assert labels(game)[-4:] == ["Sell 2 Iron Ore", "Sell 1 Gold Ore", "Sell 1 Tomato", "Sell All"]
    game.perform("room.sell_exports", {"name": "Iron Ore"})
    assert carried(game) == {"gold_ore": 1, "tomato": 1, "medkit": 1}
    assert game.player_data["credits"] == credits + 2 * ORE_VALUES["iron_ore"]
    assert game.player_data["stores"]["ore"] == STARTING_ORE + 2
    assert last_message(game) == ("Export Counter", f"You sell 2 Iron Ore for {2 * ORE_VALUES['iron_ore']} credits.")
    game.perform("room.sell_exports", {"name": "Medkit"})
    assert last_message(game) == ("Export Counter", NOTHING_TO_EXPORT)
    assert carried(game) == {"gold_ore": 1, "tomato": 1, "medkit": 1}


def test_sell_all_sells_even_an_ore_a_duty_asks_for():
    game = give(in_cargo(), "iron_ore", "tomato")
    give_duty(game, kind="deliver", giver="Engineer", room=ENGINEERING_KEY, item="iron_ore", label="iron ore",
              reward=100, summary="Bring iron ore")
    game.perform("room.sell_exports", {})
    assert carried(game) == {}


def cargo(game):
    return game.player_data["cargo"]


def rolls(monkeypatch, chance):
    """Every roll at the Cargo Bay comes up chance, and the Quartermaster takes the shortest time to answer."""
    fix_random(monkeypatch, cargo_room, roll=chance, randint=lambda low, high: low)


def request(game, item):
    reopen(game, "order_request")
    game.perform("panel.request", {"item_id": item})
    return ctx(game)


def answered(game):
    """Move the clock to when the Quartermaster answers the first request still waiting."""
    due = next(asked["decide_at"] for asked in cargo(game)["requests"] if asked["status"] == "waiting")
    return at(game, due, tick_cargo)


def requested_rows(game):
    reopen(game, "order_request")
    return ctx(game)["requests"]


def test_the_order_console_opens_from_the_cargo_bay_for_everyone_but_the_quartermaster():
    game = in_cargo()
    away(crew(game, "Quartermaster"))
    assert "Order Console" in labels(game)
    game.perform("room.show_order_request", {})
    context = ctx(game)
    assert (panel(game)["type"], context["requests"], context["absent"], context["held"]) == (
        "order_request", [], None, [])
    assert context["goods"][3] == {"id": "medkit", "name": "Medkit", "price": COUNTER_PRICES["medkit"]}
    assert context["goods"][-3:] == [{"id": gas, "name": f"Canister of {gas}", "price": 2 * CANISTER_PRICES[gas]}
                                     for gas in DANGEROUS_GASES]

    game = at_station()
    game.ui["room_mode"] = "options"
    assert "Order Console" not in labels(game)
    game.perform("room.show_order_request", {})
    assert game.ui["panels"] == []


def test_a_request_is_recorded_at_the_counter_price_and_not_charged_yet(monkeypatch):
    rolls(monkeypatch, 0.0)
    game = in_cargo()
    credits = game.player_data["credits"]
    context = request(game, "medkit")
    assert context["feedback"]["text"] == (f"Requested a Medkit for {COUNTER_PRICES['medkit']} credits. "
                                           "The Quartermaster answers on your PDA.")
    assert context["requests"] == [{"name": "Medkit", "status": "Waiting on the Quartermaster"}]
    (recorded,) = cargo(game)["requests"]
    assert {key: value for key, value in recorded.items() if key != "id"} == {
        "item": "medkit", "price": COUNTER_PRICES["medkit"],
        "decide_at": REQUEST_DECISION_SECONDS_RANGE[0], "status": "waiting"}
    assert (game.player_data["credits"], cargo(game)["orders"]) == (credits, [])
    request(game, "energy_sword")
    assert len(cargo(game)["requests"]) == 1


def test_the_quartermaster_answers_after_a_while_and_orders_what_the_requester_can_pay_for(monkeypatch):
    rolls(monkeypatch, 0.0)
    game = in_cargo()
    credits = game.player_data["credits"]
    request(game, "basic_tools")
    at(game, REQUEST_DECISION_SECONDS_RANGE[0] - 1, tick_cargo)
    assert (cargo(game)["requests"][0]["status"], messages(game)) == ("waiting", [])
    answered(game)
    price = COUNTER_PRICES["basic_tools"]
    message = (f"The Quartermaster approved your request for some Basic Tools and charged you {price} credits. It "
               "docks at the Cargo Bay in 1m 30s.")
    assert last_message(game) == ("Quartermaster", message)
    assert pda_messages(game)[-1][1] == message
    assert game.player_data["credits"] == credits - price
    assert cargo(game)["orders"] == [{"item": "basic_tools", "arrives_at": REQUEST_DECISION_SECONDS_RANGE[0]
                                      + CARGO_DELIVERY_SECONDS, "request": cargo(game)["requests"][0]["id"]}]
    at(game, REQUEST_DECISION_SECONDS_RANGE[0] + 30, tick_cargo)
    assert requested_rows(game) == [{"name": "Basic Tools", "status": "On its way, docks in 1m 0s"}]


def test_the_quartermaster_denies_a_request_the_requester_cannot_pay_for(monkeypatch):
    rolls(monkeypatch, 0.0)
    game = in_cargo()
    request(game, "pickaxe")
    game.player_data["credits"] = COUNTER_PRICES["pickaxe"] - 1
    answered(game)
    reason = f"you can't pay the {COUNTER_PRICES['pickaxe']} credits it costs"
    assert last_message(game) == ("Quartermaster", f"The Quartermaster denied your request for a Pickaxe: {reason}.")
    assert (game.player_data["credits"], cargo(game)["orders"]) == (COUNTER_PRICES["pickaxe"] - 1, [])
    assert requested_rows(game) == [{"name": "Pickaxe", "status": f"Denied: {reason}"}]


@pytest.mark.parametrize("trouble, absent", [
    (lambda npc, game: npc.update(in_jail=True, jail_release_at_seconds=600),
     lambda npc: f"{npc['name']} is in jail and will be released in 9m 0s."),
    (lambda npc, game: hurt_badly(npc),
     lambda npc: f"{npc['name']} is too badly hurt to work and needs a doctor."),
    (lambda npc, game: set_hazard(game.player_data, CARGO_KEY, "fire"),
     lambda npc: "The Quartermaster has cleared out until the fire is dealt with."),
    (lambda npc, game: away(npc),
     lambda npc: "The quartermaster is away from the bay."),
    (lambda npc, game: npc.update(job="Chef"), lambda npc: "Nobody holds the Quartermaster's post."),
])
def test_a_request_waits_while_the_quartermaster_cannot_answer_and_the_console_says_why(monkeypatch, trouble,
                                                                                        absent):
    rolls(monkeypatch, 0.0)
    game = in_cargo()
    credits = game.player_data["credits"]
    npc = crew(game, "Quartermaster")
    request(game, "snack")
    trouble(npc, game)
    at(game, 60, tick_cargo)
    assert (cargo(game)["requests"][0]["status"], game.player_data["credits"]) == ("waiting", credits)
    reopen(game, "order_request")
    assert ctx(game)["absent"] == absent(npc)


def test_a_request_is_answered_once_the_quartermaster_is_out_of_jail(monkeypatch):
    rolls(monkeypatch, 0.0)
    game = in_cargo()
    request(game, "snack")
    crew(game, "Quartermaster").update(in_jail=True, jail_release_at_seconds=600)
    answered(game)
    assert cargo(game)["requests"][0]["status"] == "waiting"
    crew(game, "Quartermaster").update(in_jail=False)
    at(game, 100, tick_cargo)
    assert cargo(game)["requests"][0]["status"] == "ordered"


def test_an_approved_request_docks_for_the_requester_to_collect_at_the_cargo_bay(monkeypatch, app):
    rolls(monkeypatch, 0.0)
    game = in_cargo()
    assert not any(label.startswith("Collect Your Order") for label in labels(game))
    game.perform("room.collect_order", {})
    assert last_message(game) == ("Cargo Bay", "Nothing has docked yet.")
    request(game, "medkit")
    answered(game)
    at(game, REQUEST_DECISION_SECONDS_RANGE[0] + CARGO_DELIVERY_SECONDS, tick_cargo)
    assert last_message(game) == ("Cargo Bay", "A supply pod has docked at the Cargo Bay with Medkit.")
    assert (cargo(game)["pickups"], cargo(game)["arrived"], cargo(game)["requests"]) == (["medkit"], [], [])
    assert requested_rows(game) == [{"name": "Medkit", "status": "Ready to collect at the Cargo Bay"}]
    assert "Medkit - Ready to collect at the Cargo Bay" in html(app, game)
    game.ui["panels"] = []
    assert "Collect Your Order (1)" in labels(game)
    game.perform("room.collect_order", {})
    assert (carried(game), cargo(game)["pickups"]) == ({"medkit": 1}, [])
    assert last_message(game) == ("Cargo Bay", "You take Medkit off the conveyor.")


def test_an_order_that_docked_can_still_be_collected_after_taking_the_quartermasters_job(monkeypatch):
    rolls(monkeypatch, 0.0)
    game = in_cargo()
    request(game, "medkit")
    answered(game)
    at(game, REQUEST_DECISION_SECONDS_RANGE[0] + CARGO_DELIVERY_SECONDS, tick_cargo)
    game.ui["panels"] = []
    change_job(game, "Quartermaster")
    game.ui["room_mode"] = "options"
    assert "Collect Your Order (1)" in labels(game)
    game.perform("room.collect_order", {})
    assert (carried(game), cargo(game)["pickups"]) == ({"medkit": 1}, [])


def test_the_order_console_screen(monkeypatch, app):
    rolls(monkeypatch, 0.0)
    game = in_cargo()
    crew(game, "Quartermaster").update(in_jail=True, jail_release_at_seconds=600)
    game.open_panel("order_request")
    page = html(app, game)
    assert "You have no requests open." in page and f"Medkit - {COUNTER_PRICES['medkit']} credits" in page
    game.perform("panel.request", {"item_id": "Plasma"})
    page = html(app, game)
    assert "Canister of Plasma - Waiting on the Quartermaster" in page
    assert "is in jail and will be released in" in page


def supply_request(game):
    return give_duty(game, kind="deliver", giver="Doctor", room=MEDBAY_KEY, item="medkit", label="a medkit",
                     reward=120, summary="Deliver a medkit to the MedBay")


def test_a_player_quartermaster_approves_a_supply_request_and_delivers_it_as_before(app):
    game = at_station()
    credits = game.player_data["credits"]
    request_id = supply_request(game)
    give_duty(game, kind="deliver", giver="Engineer", room=ENGINEERING_KEY, item="iron_ore", label="iron ore",
              reward=100, summary="Bring iron ore")
    game.perform("room.show_orders", {})
    assert ctx(game)["requests"] == [{"id": request_id, "text": "The Doctor needs a medkit (120 cr)",
                                      "price": ORDER_PRICES["medkit"], "approved": False}]
    page = html(app, game)
    assert "Approve (40 cr)</button>" in page and ">Deny</button>" in page
    game.perform("panel.approve", {"duty_id": request_id})
    assert game.player_data["credits"] == credits - ORDER_PRICES["medkit"]
    assert [order["item"] for order in cargo(game)["orders"]] == ["medkit"]
    assert ctx(game)["requests"][0]["approved"] is True
    assert '<span class="italic">Approved</span>' in html(app, game)
    game.perform("panel.approve", {"duty_id": request_id})
    game.perform("panel.deny", {"duty_id": request_id})
    assert (len(cargo(game)["orders"]), len(game.player_data["duties"])) == (1, 2)

    at(game, CARGO_DELIVERY_SECONDS, tick_cargo)
    assert cargo(game)["arrived"] == ["medkit"]


def test_approving_takes_the_quartermasters_credits_for_the_order():
    game = at_station()
    game.player_data["credits"] = 10
    supply_request(game)
    game.perform("room.show_orders", {})
    game.perform("panel.approve", {"duty_id": duty_id(game)})
    assert feedback(game) == "You don't have the 40 credits a Medkit costs."
    assert (cargo(game)["orders"], game.player_data["duties"][0].get("approved")) == ([], None)


def test_a_player_quartermaster_denies_a_supply_request_which_counts_as_done():
    game = at_station()
    credits = game.player_data["credits"]
    supply_request(game)
    game.perform("room.show_orders", {})
    game.perform("panel.deny", {"duty_id": "nonsense"})
    game.perform("panel.deny", {"duty_id": duty_id(game)})
    assert (game.player_data["duties"], cargo(game)["orders"]) == ([], [])
    assert game.player_data["round"]["duties_done"] == 1
    assert last_message(game) == ("Duty Done", "You deny the Doctor's request for a medkit.")
    assert game.player_data["credits"] == credits


def rack(game):
    return game.player_data["atmos"]["canisters"]


def test_an_ordered_canister_comes_down_the_tube_into_an_empty_atmospherics_slot(monkeypatch):
    rolls(monkeypatch, 0.0)
    game = in_cargo()
    credits = game.player_data["credits"]
    rack(game)[5] = None
    request(game, "Hydrogen")
    answered(game)
    assert game.player_data["credits"] == credits - REQUEST_PRICES["Hydrogen"]
    at(game, REQUEST_DECISION_SECONDS_RANGE[0] + CARGO_DELIVERY_SECONDS, tick_cargo)
    canister = rack(game)[5]
    assert canister["label"] == f"Canister {CANISTER_SLOTS + 1}"
    assert gas_mix.fractions(canister["mix"]) == {"Hydrogen": 1.0}
    assert gas_mix.pressure(canister["mix"], CANISTER["volume"]) == pytest.approx(CANISTER_FILL)
    assert (cargo(game)["canisters"], cargo(game)["pickups"], cargo(game)["requests"]) == ([], [], [])
    assert last_message(game) == ("Atmospherics", f"Canister {CANISTER_SLOTS + 1} comes down the tube from the Cargo "
                                                  "Bay into slot 6 of the Canister Rack.")


def test_with_no_free_slot_a_canister_waits_at_cargo_until_one_is_cleared(app):
    game = at_station()
    credits = game.player_data["credits"]
    assert None not in rack(game)
    game.perform("room.show_orders", {})
    game.perform("panel.order", {"item_id": "Plasma"})
    game.perform("panel.order", {"item_id": "Nitrous Oxide"})
    assert feedback(game) == ("Ordered a Canister of Nitrous Oxide. Its supply pod docks in "
                              "1m 30s.")
    assert game.player_data["credits"] == credits - CANISTER_PRICES["Plasma"] - CANISTER_PRICES["Nitrous Oxide"]
    at(game, CARGO_DELIVERY_SECONDS, tick_cargo)
    held = [f"Canister {number} waits at the Cargo Bay. Clear a slot on the Atmospherics Canister Rack and it goes "
            "down the tube." for number in (CANISTER_SLOTS + 1, CANISTER_SLOTS + 2)]
    assert (len(cargo(game)["canisters"]), cargo(game)["arrived"]) == (2, [])
    assert ctx(game)["held"] == held
    assert held[0] in html(app, game)

    rack(game)[2] = None
    at(game, CARGO_DELIVERY_SECONDS + 1, tick_cargo)
    assert gas_mix.fractions(rack(game)[2]["mix"]) == {"Plasma": 1.0}
    assert [canister["label"] for canister in cargo(game)["canisters"]] == [f"Canister {CANISTER_SLOTS + 2}"]


def test_every_dangerous_gas_order_goes_in_the_incident_log_without_counting_as_a_threats_incident(app):
    game = at_station()
    game.player_data["game_clock"]["elapsed_seconds"] = 125
    game.perform("room.show_orders", {})
    game.perform("panel.order", {"item_id": "Plasma"})
    game.perform("panel.order", {"item_id": "medkit"})
    assert game.player_data["incidents"] == [{"at": 125, "where": "Cargo Bay", "away": None,
                                              "what": "Ada ordered a canister of Plasma from Central Command."}]
    assert incident_log_panel(game, {})["incidents"] == [
        {"time": "T+2m", "where": "Cargo Bay", "what": "Ada ordered a canister of Plasma from Central Command.",
         "away": None}]
    reopen(game, "incident_log")
    page = html(app, game)
    assert "Ada ordered a canister of Plasma from Central Command." in page and "Away from their posts" not in page


def order_gas(game, count):
    reopen(game, "cargo_orders")
    for _ in range(count):
        game.perform("panel.order", {"item_id": "Plasma"})


def test_the_first_dangerous_gas_orders_never_raise_a_warrant_and_the_next_ones_can(monkeypatch):
    rolls(monkeypatch, 0.0)
    game = at_station()
    order_gas(game, DANGEROUS_ORDERS_ALLOWED)
    assert game.player_data["warrant"] is False
    order_gas(game, 1)
    assert (game.player_data["warrant"], game.player_data["warrant_reason"]) == (True, STOCKPILING)
    assert len(game.player_data["incidents"]) == DANGEROUS_ORDERS_ALLOWED + 1
    assert game.player_data["pda"]["messages"] == []


def test_an_order_past_the_allowance_is_left_alone_when_the_roll_misses_or_a_warrant_is_already_out(monkeypatch):
    rolls(monkeypatch, ORDER_ALERT_CHANCE)
    game = at_station()
    order_gas(game, DANGEROUS_ORDERS_ALLOWED + 2)
    assert game.player_data["warrant"] is False

    rolls(monkeypatch, 0.0)
    game.player_data.update(warrant=True, warrant_reason="Breaking and entering")
    order_gas(game, 1)
    assert game.player_data["warrant_reason"] == "Breaking and entering"


def test_a_security_guard_who_stockpiles_gas_is_messaged_about_the_warrant(monkeypatch):
    rolls(monkeypatch, 0.0)
    game = in_room(CARGO_KEY, "Security", "Security Guard")
    for _ in range(DANGEROUS_ORDERS_ALLOWED + 1):
        request(game, "Plasma")
        answered(game)
    assert pda_messages(game).count(("Warrant", f"Ada is wanted: {STOCKPILING}.")) == 1
    assert game.player_data["warrant_reason"] == STOCKPILING
