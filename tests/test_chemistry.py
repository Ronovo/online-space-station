import pytest

from helpers import (
    add_ingredients,
    away,
    buttons,
    carried,
    crew,
    ctx,
    duty,
    duty_id,
    feedback,
    give,
    in_room,
    index_of,
    item_action,
    job_event,
    labels,
    last_message,
    listed,
    messages,
    new_game,
    notes,
    open_station,
    panel,
)
from space_online.game.maps.donut import CHEMISTRY_KEY, MEDBAY_KEY, RESEARCH_KEY, location_from_key
from space_online.game.objects.chemicals import PROCESSOR_RESULTS, reagent_type_of
from space_online.game.objects.items import ALL_ITEMS, get_item_definition


def in_chemistry(department="Science", job="Scientist", post=CHEMISTRY_KEY):
    return in_room(CHEMISTRY_KEY, department, job, post_key=post)


def dispenser(game=None):
    return open_station(game or in_chemistry(), "chemistry_station", "access_dispenser")


def test_chemistry_is_the_east_door_of_the_science_hall():
    game = new_game("Science", "Scientist", post_key=CHEMISTRY_KEY)
    game.player_data["location"] = {"x": 3, "y": 5}
    game.perform("game.move", {"direction": "east"})
    screen = game.view()["screen"]
    assert (game.player_data["location"], screen["name"]) == ({"x": 3, "y": 6}, "Science Hall")
    shown = [cell["label"] for row in screen["grid"] for cell in row if cell]
    assert shown == ["Atmospherics", "Go West", "Chemistry Lab", "Research Lab"]
    game.perform("game.move", {"direction": "east"})
    assert game.player_data["location"] == {"x": 3, "y": 6}


def test_the_scientist_works_the_chemistry_station():
    game = in_chemistry()
    assert buttons(game) == [("Enter Chemistry Station", "room.open_station"),
                             ("Lock/Unlock Door", "room.toggle_door"), ("Room Options", "room.set_mode")]
    game.perform("room.open_station", {"mode": "chemistry_station"})
    assert labels(game) == ["Chemistry Station Controls", "Chemical Dispenser", "Processor", "Formula Book",
                            "Send Remedies to MedBay", "Back to Station Menu"]
    game.perform("room.show_formulas", {})
    assert (panel(game)["type"], ctx(game)["header"]) == ("formulas", "SCIENTIST'S FORMULA BOOK")
    assert listed(ctx(game)["sections"][0]["recipes"]) == [
        "Acid Flask", "Antitoxin", "Burn Salve", "Healing Gel", "Miracle Grow", "Oxygen Tonic", "Sober-Up"]
    assert ctx(game)["sections"][0]["recipes"][0]["price"] is None


def test_visitors_only_get_to_talk_to_the_scientist():
    game = in_chemistry("Civilian", "Staff Assistant")
    assert buttons(game) == [("Talk to Scientist", "room.talk_to_scientist")]
    game.perform("room.talk_to_scientist", {})
    assert last_message(game) == ("Scientist", "The scientist doesn't look up from a bubbling flask. 'Don't touch "
                                               "anything.'")
    game.ui["room_mode"] = "chemistry_station"
    assert buttons(game) == [("Talk to Scientist", "room.talk_to_scientist")]


def test_mixing_a_compound_from_the_dispenser():
    game = dispenser()
    context = ctx(game)
    assert (context["labels"].title, context["categories"]) == (
        "Chemical Dispenser", ["All", "Elements", "Solvents", "Inventory"])
    assert listed(context["ingredients"]) == ["Carbon", "Chlorine", "Hydrogen", "Nitrogen", "Oxygen", "Phosphorus",
                                              "Potassium", "Sodium", "Sulfur", "Water"]
    add_ingredients(game, "Nitrogen", "Phosphorus", "Potassium")
    game.perform("panel.mix", {})
    assert ctx(game)["result"] == {
        "text": f"Success! You've made Miracle Grow.\n{ALL_ITEMS['miracle_grow']['description']}\n"
                "It has been added to your inventory.", "tone": "ok"}
    assert carried(game) == {"miracle_grow": 1}
    assert notes(game)[-1] == "Mixed Miracle Grow at the chemical dispenser."


@pytest.mark.parametrize("beaker, why", [
    (["Carbon"], "A compound needs at least two chemicals."),
    (["Carbon", "Sulfur"], "Check the formula book for what reacts."),
])
def test_a_mixture_that_makes_nothing_says_why(beaker, why):
    game = dispenser()
    add_ingredients(game, *beaker)
    game.perform("panel.mix", {})
    assert ctx(game)["result"] == {"text": f"The mixture fizzles into grey sludge. {why}", "tone": "bad"}
    assert game.player_data["inventory"] == []


def test_what_carried_items_go_into_the_beaker_as():
    assert reagent_type_of(get_item_definition("aloe_extract")) == "aloe_extract"
    assert reagent_type_of(get_item_definition("drink_vodka")) == "ethanol"
    assert reagent_type_of(get_item_definition("drink_screwdriver")) == "ethanol"
    assert reagent_type_of(get_item_definition("drink_orange_juice")) == "fruit_acid"
    assert reagent_type_of(get_item_definition("drink_carrot_juice")) == "fruit_acid"
    assert reagent_type_of(get_item_definition("drink_water")) == "drink_water"
    assert reagent_type_of(get_item_definition("drink_cola")) is None
    assert reagent_type_of(get_item_definition("potato")) is None
    assert reagent_type_of(get_item_definition("carrot")) is None
    assert reagent_type_of(get_item_definition("gold_ore")) is None


def test_carried_liquids_and_reagents_can_be_added_and_are_used_up():
    game = give(in_chemistry(), "drink_vodka", "drink_cola", "aloe_extract", "starch", "wrench")
    dispenser(game)
    assert ctx(game)["counts"] == {"ethanol": 1, "aloe_extract": 1, "starch": 1}
    game.perform("panel.category", {"name": "Inventory"})
    assert listed(ctx(game)["ingredients"]) == ["Aloe Extract", "Ethanol", "Starch"]
    add_ingredients(game, "Aloe Extract", "Starch", "Ethanol", "Ethanol")
    assert last_message(game) == ("Dispenser", "There is no more Ethanol to add.")
    game.perform("panel.mix", {})
    assert carried(game) == {"drink_cola": 1, "wrench": 1, "healing_gel": 1}


def test_the_processor_turns_solids_into_reagents():
    game = open_station(give(in_chemistry(), "potato", "potato", "aloe", "wrench"), "chemistry_station",
                        "access_processor")
    assert ctx(game)["items"] == [{"index": 0, "label": "Potato x 2", "makes": "Starch"},
                                  {"index": 1, "label": "Aloe", "makes": "Aloe Extract"}]
    game.perform("panel.process", {"index": 0})
    assert carried(game) == {"potato": 1, "aloe": 1, "wrench": 1, "starch": 1}
    assert feedback(game) == "The processor grinds the Potato down into Starch."
    assert notes(game)[-1] == "Processed Potato into Starch."
    game.perform("panel.process", {"index": 2})
    assert carried(game)["wrench"] == 1


def test_the_processor_presses_fruit_and_vegetables_into_juice_the_beaker_takes_as_fruit_acid():
    game = open_station(give(in_chemistry(), "tomato", "carrot", "apple", "blood_tomato"), "chemistry_station",
                        "access_processor")
    assert ctx(game)["items"] == [{"index": 0, "label": "Tomato", "makes": "Tomato Juice"},
                                  {"index": 1, "label": "Carrot", "makes": "Carrot Juice"},
                                  {"index": 2, "label": "Apple", "makes": "Apple Juice"}]
    game.perform("panel.process", {"index": 1})
    assert carried(game) == {"tomato": 1, "apple": 1, "blood_tomato": 1, "drink_carrot_juice": 1}
    assert feedback(game) == "The processor grinds the Carrot down into Carrot Juice."
    dispenser(game)
    assert ctx(game)["counts"] == {"fruit_acid": 1}
    add_ingredients(game, "Potassium", "Fruit Acid", "Water")
    game.perform("panel.mix", {})
    assert carried(game) == {"tomato": 1, "apple": 1, "blood_tomato": 1, "sober_up": 1}


def test_a_pressed_juice_is_drunk_like_a_juice_from_the_bar():
    game = give(new_game(), "drink_carrot_juice", "drink_orange_juice")
    game.player_data["needs"]["thirst"] = 100
    item_action(game, index_of(game, "drink_carrot_juice"), "drink")
    assert last_message(game) == ("Drink", "You finish the Carrot Juice.\nThirst: 60%")
    item_action(game, index_of(game, "drink_orange_juice"), "drink")
    assert last_message(game) == ("Drink", "You finish the Orange Juice.\nThirst: 20%")
    assert game.player_data["inventory"] == []


def test_a_drink_is_fruit_acid_because_its_row_says_so_whatever_it_is_called(monkeypatch):
    fruit_acids = {row["name"]: row["category"] for row in ALL_ITEMS.values()
                   if row["attributes"].get("reagent_type") == "fruit_acid"}
    assert fruit_acids == {"Fruit Acid": "Reagent", **dict.fromkeys(
        ("Apple Juice", "Carrot Juice", "Cranberry Juice", "Lemon Juice", "Lime Juice", "Orange Juice",
         "Pineapple Juice", "Tomato Juice"), "Drink")}
    assert "fruit_acid" not in PROCESSOR_RESULTS.values()
    monkeypatch.setitem(ALL_ITEMS["drink_cola"], "name", "Cola Juice")
    monkeypatch.setitem(ALL_ITEMS["drink_orange_juice"], "name", "Sunrise")
    assert reagent_type_of(get_item_definition("drink_cola")) is None
    game = dispenser(give(in_chemistry(), "drink_orange_juice", "drink_cola"))
    assert (ctx(game)["counts"], listed(ctx(game)["ingredients"])[-1]) == ({"fruit_acid": 1}, "Water")
    add_ingredients(game, "Carbon", "Fruit Acid", "Water")
    game.perform("panel.mix", {})
    assert carried(game) == {"drink_cola": 1, "antitoxin": 1}


def test_a_carried_glass_of_water_is_the_dispensers_own_water_and_is_not_used_up():
    game = dispenser(give(in_chemistry(), "drink_water", "aloe_extract"))
    assert ctx(game)["counts"] == {"aloe_extract": 1}
    game.perform("panel.category", {"name": "Inventory"})
    assert listed(ctx(game)["ingredients"]) == ["Aloe Extract", "Water"]
    add_ingredients(game, "Aloe Extract", "Sodium", "Water")
    assert listed(ctx(game)["glass"]) == ["Aloe Extract", "Water"]
    game.perform("panel.category", {"name": "All"})
    add_ingredients(game, "Sodium")
    game.perform("panel.mix", {})
    assert carried(game) == {"drink_water": 1, "burn_salve": 1}


def test_everything_the_processor_takes_and_makes_is_a_real_item():
    for item_id in list(PROCESSOR_RESULTS) + list(PROCESSOR_RESULTS.values()):
        assert get_item_definition(item_id) is not None, item_id


def test_compounds_treat_what_they_are_for():
    game = give(new_game(), "burn_salve", "healing_gel", "sober_up")
    game.player_data["damage"]["burn"] = 40
    game.player_data["limbs"]["head"] = 50
    game.player_data["alcohol_percent"] = 12.5
    item_action(game, index_of(game, "burn_salve"), "use")
    assert last_message(game) == ("Burn Salve", "You use the burn salve:\n\nBurn: 40% → 10%")
    item_action(game, index_of(game, "healing_gel"), "use")
    assert last_message(game) == ("Healing Gel", "You use the healing gel:\n\nHead: 50% → 65%")
    item_action(game, index_of(game, "sober_up"), "use")
    assert last_message(game) == ("Sober-Up", "You use the sober-up:\n\nAlcohol: 12.5% → 0.0%")
    assert game.player_data["inventory"] == []
    assert notes(game)[-1] == "Used a sober-up."


def test_a_compound_with_nothing_to_treat_is_kept():
    game = give(new_game(), "sober_up", "antitoxin")
    item_action(game, index_of(game, "sober_up"), "use")
    assert last_message(game) == ("Sober-Up", "You have nothing for the sober-up to treat. It is not needed.")
    item_action(game, index_of(game, "antitoxin"), "use")
    assert last_message(game) == ("Antitoxin", "You have nothing for the antitoxin to treat. It is not needed.")
    assert carried(game) == {"sober_up": 1, "antitoxin": 1}


def test_a_scientist_posted_to_chemistry_gets_a_compound_request(monkeypatch):
    game = new_game("Science", "Scientist", post_key=CHEMISTRY_KEY)
    event = job_event(monkeypatch, game)
    assert (event["title"], event["desc"]) == (
        "Compound Request", "The Doctor needs a burn salve. Deliver it to the MedBay for 160 credits.")
    event["effect"]()
    assert duty(game) == {
        "kind": "deliver", "giver": "Doctor", "room": MEDBAY_KEY, "item": "burn_salve", "label": "a burn salve",
        "reward": 160, "summary": "Bring a burn salve to the Doctor in the MedBay (160 cr)"}
    assert notes(game)[-1] == "The Doctor requested a burn salve for 160 credits."


def test_no_compound_requests_with_nobody_to_ask(monkeypatch):
    game = new_game("Science", "Scientist", post_key=CHEMISTRY_KEY)
    game.player_data["station_crew"] = [npc for npc in game.station_crew if npc["job"] == "Staff Assistant"]
    assert job_event(monkeypatch, game) is None


def test_a_reagent_that_left_your_pockets_stops_the_mix():
    game = dispenser(give(in_chemistry(), "aloe_extract", "aloe_extract"))
    add_ingredients(game, "Aloe Extract", "Aloe Extract")
    game.player_data["inventory"][0]["quantity"] = 1
    game.perform("panel.mix", {})
    assert ctx(game)["result"] == {"text": "There isn't enough Aloe Extract left for that.", "tone": "warn"}
    assert (carried(game), listed(ctx(game)["glass"])) == ({"aloe_extract": 1}, ["Aloe Extract", "Aloe Extract"])


def test_the_scientist_only_talks_when_they_are_in():
    game = in_chemistry("Civilian", "Staff Assistant")
    scientist = away(crew(game, "Scientist", CHEMISTRY_KEY))
    game.perform("room.talk_to_scientist", {})
    assert messages(game) == []
    scientist["on_duty"] = True
    game.perform("room.talk_to_scientist", {})
    assert last_message(game)[0] == "Scientist"


def test_a_scientist_posted_to_research_works_chemistry_beside_its_own_scientist():
    game = in_chemistry(post=RESEARCH_KEY)
    game.perform("room.open_station", {"mode": "chemistry_station"})
    assert buttons(game)[0] == ("Chemistry Station Controls", None)
    game.ui["room_mode"] = "options"
    assert buttons(game) == [("Talk to Scientist", "room.talk_to_scientist"),
                             ("Back to Station Menu", "room.set_mode")]
    game.perform("room.talk_to_scientist", {})
    assert last_message(game)[0] == "Scientist"


def test_a_scientist_posted_to_chemistry_has_nobody_there_to_talk_to():
    game = in_chemistry()
    game.ui["room_mode"] = "options"
    assert buttons(game) == [("Back to Station Menu", "room.set_mode")]
    game.perform("room.talk_to_scientist", {})
    assert messages(game) == []


def test_the_scientist_in_chemistry_asks_a_miner_for_iron_ore_and_takes_it_there(monkeypatch):
    game = new_game("Supply", "Miner")
    game.player_data["station_crew"] = [crew(game, "Scientist", RESEARCH_KEY),
                                        crew(game, "Scientist", CHEMISTRY_KEY)]
    event = job_event(monkeypatch, game)
    assert event["desc"] == "The Scientist needs an iron ore. Deliver it to the Chemistry Lab for 160 credits."
    event["effect"]()
    give(game, "iron_ore")
    game.player_data["location"] = location_from_key(RESEARCH_KEY)
    assert ("Deliver Iron Ore", "room.complete_duty") not in buttons(game)
    game.player_data["location"] = location_from_key(CHEMISTRY_KEY)
    assert buttons(game)[0] == ("Deliver Iron Ore", "room.complete_duty")
    game.perform("room.complete_duty", {"duty_id": duty_id(game)})
    assert (game.player_data["duties"], last_message(game)[0]) == ([], "Duty Done")
