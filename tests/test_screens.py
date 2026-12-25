import re
from pathlib import Path

import pytest
from flask import render_template_string
from markupsafe import escape

from helpers import (
    board_shuttle,
    buttons,
    give,
    give_duty,
    html,
    in_room,
    menu_widgets,
    new_game,
    open_station,
    station,
    threat,
)
from space_online.game.character_methods.character_creation import JOBS
from space_online.game.helper_methods.antagonists import check_threat_encounter
from space_online.game.helper_methods.combat import start_fight
from space_online.game.helper_methods.hazards import set_hazard
from space_online.game.helper_methods.stock_market import record_trade
from space_online.game.helper_methods.ui_panels import PANELS
from space_online.game.main import ROOM_CLASSES
from space_online.game.maps.donut import (
    BAR_KEY,
    BOTANY_KEY,
    CHEMISTRY_KEY,
    KITCHEN_KEY,
    MINING_KEY,
    QUARTERS_KEY,
)
from space_online.game.objects.items import get_item_definition

PANEL_TEMPLATES = Path(__file__).resolve().parent.parent / "space_online" / "webapp" / "templates" / "panels"


def as_json(app, value):
    """value as a button's data-args holds it."""
    with app.test_request_context():
        return render_template_string("{{ value|tojson }}", value=value)


def test_the_stock_market_shows_news_and_a_price_on_every_company(app):
    game = new_game()
    game.player_data["stock_market"]["news"] = [
        {"company": "TechCorp", "direction": "down", "text": "TechCorp slips", "real": False}]
    game.player_data["stock_holdings"] = {"TechCorp": 4}
    game.open_panel("stock_market")
    page = html(app, game)
    assert '<p class="news-item trend-down">TechCorp slips</p>' in page
    assert '<span class="company-owned">x4</span>' in page
    assert page.count('class="company-price"') == len(game.player_data["stock_market"]["companies"])
    assert 'data-share-input' in page


def test_the_trade_history_lists_what_was_bought_and_sold_each_cycle(app):
    game = new_game()
    record_trade(game.player_data, 1, "bought", "TechCorp", 2, 10.0, 20.0)
    game.open_panel("trade_history")
    page = html(app, game)
    assert "Cycle 1:" in page and "TechCorp: 2 shares @ 10.00 cr each = 20.00 cr" in page
    assert "BOUGHT:" in page and "SOLD:" not in page


def test_the_stock_market_with_no_news_and_nothing_listed(app):
    game = new_game()
    game.player_data["stock_market"]["news"] = []
    game.open_panel("stock_market", ownership="owned")
    page = html(app, game)
    assert "No news this cycle." in page and "No companies match these filters." in page
    assert 'data-share-input' not in page


def test_the_stove_uses_the_mixers_page_with_its_own_words(app):
    game = in_room(KITCHEN_KEY, "Civilian", "Chef", "service_station")
    game.player_data["service_window"]["stock"]["kitchen"] = {"drink_beer": 2}
    game.perform("room.show_mixer", {})
    page = html(app, game)
    for text in ("<h2>Chef&#39;s Stove</h2>", "<legend>Pan</legend>", "Clear Pan", "Cook Dish",
                 "Add ingredients to the pan and cook a dish", ">Beer (2)</button>", ">Egg</button>"):
        assert text in page, text


def test_the_food_menu_and_the_chefs_recipe_book(app):
    game = in_room(KITCHEN_KEY, "Civilian", "Chef", "service_station")
    game.perform("room.show_menu", {})
    page = html(app, game)
    assert "<h2>Food Menu</h2>" in page and "Order Selected Dish" in page and "Bread Roll - free" in page
    open_station(game, "service_station", "show_recipes")
    page = html(app, game)
    assert "<h2>Chef&#39;s Recipe Book</h2>" in page and "<b>Price:</b> 18 credits" in page
    assert "Ingredients List" not in page


def test_the_bartenders_recipe_book_keeps_its_ingredients_list(app):
    game = in_room(BAR_KEY, "Civilian", "Bartender", "service_station")
    game.perform("room.show_recipes", {})
    assert "Ingredients List" in html(app, game)


def test_the_service_window_from_both_sides(app):
    game = in_room(KITCHEN_KEY, "Civilian", "Chef", "service_station")
    window = game.player_data["service_window"]
    window["requests"]["bar"] = {"celery": 2}
    window["stock"]["kitchen"] = {"drink_wine": 1}
    game.perform("room.show_window", {})
    page = html(app, game)
    for text in ("<legend>Your Ingredients</legend>", "Put on the Window", "<legend>The Bartender Is Asking For</legend>",
                 '<div class="list-item">Celery x 2</div>', '<div class="list-item">Wine x 1</div>',
                 "<legend>On the Window for the Bar</legend>", "Nothing yet."):
        assert text in page, text
    game.perform("panel.mode", {"name": "ask"})
    page = html(app, game)
    assert "<legend>The Bartender&#39;s Ingredients</legend>" in page and "Ask the Bartender" in page


def test_the_dispenser_the_formula_book_and_the_processor(app):
    game = give(in_room(CHEMISTRY_KEY, "Science", "Scientist", "chemistry_station"), "potato")
    game.perform("room.access_dispenser", {})
    page = html(app, game)
    assert "<h2>Chemical Dispenser</h2>" in page and "<legend>Beaker</legend>" in page and "Mix Compound" in page
    open_station(game, "chemistry_station", "show_formulas")
    page = html(app, game)
    assert "<h2>Scientist&#39;s Formula Book</h2>" in page and "<b>Price:</b>" not in page
    open_station(game, "chemistry_station", "access_processor")
    page = html(app, game)
    assert "Becomes Starch" in page and "Nothing you are carrying can be processed." not in page
    game.perform("panel.process", {"index": 0})
    game.perform("panel.process", {"index": 0})
    assert "The processor grinds the Potato down into Starch." in html(app, game)
    game.player_data["inventory"] = []
    assert "Nothing you are carrying can be processed." in html(app, game)


def test_the_ore_counter_and_the_produce_stand_share_a_page(app):
    game = in_room(MINING_KEY, "Civilian", "Staff Assistant", "menu")
    game.perform("room.buy_ore", {})
    page = html(app, game)
    assert "<h2>Ore Counter</h2>" in page and "Iron Ore - 20 credits" in page
    game = in_room(BOTANY_KEY, "Civilian", "Staff Assistant", "menu")
    game.perform("room.talk_to_botanist", {})
    page = html(app, game)
    assert "<h2>Produce Stand</h2>" in page and "The botanist sells fresh produce from the lab." in page


def test_the_locker_room_and_a_fight_on_the_planet(app):
    game = in_room(MINING_KEY, "Supply", "Miner", "locker_room")
    assert ">Magnet: OFF</button>" in html(app, game)
    give(game, "pickaxe")
    game.perform("room.board_shuttle", {})
    page = html(app, game)
    assert '<h1 class="screen-title">Surface of Kessar IV</h1>' in page and ">Search for Rocks</button>" in page
    start_fight(game, "monster", {"name": "the Sand Crawler", "hp": 30, "attack": (6, 12), "extra": None,
                                  "humanoid": False}, "A Sand Crawler bursts out of the rocks!", monster="Sand Crawler")
    game.player_data["fight"]["enemy"]["hp"] = 12
    page = html(app, game)
    assert '<h1 class="screen-title">The Sand Crawler</h1>' in page and "<b>12/30 HP</b>" in page
    assert "A Sand Crawler bursts out of the rocks!" in page and "Your attack: 3. You block 0% of each hit." in page
    assert "Your health: 100%. The fight is lost if it falls below 30%." in page
    assert ">Attack</button>" in page and ">Block</button>" in page and ">Hands</button>" in page
    assert ">Stun</button>" not in page and ">Search for Rocks</button>" not in page


def test_the_status_bar_and_a_stunned_antagonist(app):
    wizard = threat(next_act_at=9999, acts=4, revealed=True, location={"x": 1, "y": 0})
    game = station(wizard, department="Security", job="Security Guard")
    game.player_data["round"]["shuttle"].update(state="called", until=120, called_at=0, travel=120)
    page = html(app, game)
    for text in ('class="status-bar alert-red"', "ALERT: RED", "Shift T+0m", "Shuttle docks in 2m 0s",
                 "The Wizard was last seen in the Departures Entrance."):
        assert text in page, text
    for item_id, side in (("stun_baton", "left"), ("handcuffs", "right")):
        game.player_data["hands"][side] = get_item_definition(item_id)
    game.player_data["location"] = dict(wizard["location"])
    check_threat_encounter(game)
    game.perform("fight.stun", {})
    page = html(app, game)
    assert ">Stun</button>" in page and ">Cuff</button>" in page and "Stunned for 1 more" in page


def test_the_station_log_and_the_players_health_show_beside_every_screen(app):
    game = new_game()
    page = html(app, game)
    assert 'data-health="100"' in page and "Nothing to report yet." in page
    game.alert("Power", "Battery low", "warning")
    game.open_panel("character_sheet")
    page = html(app, game)
    assert "log-warning log-new" in page and "Battery low" in page and "Nothing to report yet." not in page


def test_the_duties_panel_lists_what_is_waiting_or_says_nothing_is(app):
    game = new_game()
    game.perform("game.duties", {})
    assert "Nothing is waiting on you right now." in html(app, game)
    give_duty(game, kind="help", room="-1,3", summary="Help at the bar")
    page = html(app, game)
    assert "Help at the bar" in page and "6m 0s left" in page and "0 done, 0 missed" in page
    assert ">Approve</button>" not in page
    request = give_duty(game, kind="command", room=None, summary="Lock down the Bar?")
    page = html(app, game)
    assert page.count(f'data-args=\'{{"duty_id": "{request}"}}\'') == 2
    assert ">Approve</button>" in page and ">Deny</button>" in page


def test_every_list_in_a_panel_is_drawn_by_the_macro_that_keeps_its_scroll_position(app):
    by_hand = [template.name for template in sorted(PANEL_TEMPLATES.glob("*.html"))
               if 'class="listbox' in template.read_text(encoding="utf-8")]
    assert by_hand == []
    game = new_game()
    game.open_panel("inventory")
    assert '<div class="listbox tall" data-scroll-key="inventory">' in html(app, game)


@pytest.mark.parametrize("panel, message", [
    ("inventory", "Your inventory is empty."),
    ("holdings", "You don&#39;t own any company stocks."),
    ("jail", "No prisoners in jail."),
    ("bomb_range", "You carry no Transfer Valve Bomb."),
    ("bomb_range", "No tests run yet."),
    ("teleporter", "Nothing sent yet."),
    ("storage_locker", "Your inventory is empty."),
    ("botany_vending", "You don't have any botany items."),
    ("cargo_orders", "Nothing is on its way."),
    ("cargo_orders", "No supply requests are waiting."),
    ("order_request", "You have no requests open."),
])
def test_an_empty_list_says_so_in_the_one_muted_style(app, panel, message):
    game = new_game()
    game.open_panel(panel)
    assert re.search(rf'<(div|p) class="list-empty">{re.escape(message)}</\1>', html(app, game))


def test_a_list_with_rows_shows_them_and_not_its_empty_message(app):
    game = give(new_game(), "snack")
    game.open_panel("inventory")
    page = html(app, game)
    assert ">Snack</button>" in page and "list-empty" not in page


def test_every_field_in_a_panel_has_an_id_to_be_kept_by():
    unnamed = [f"{template.name}: {tag}" for template in sorted(PANEL_TEMPLATES.glob("*.html"))
               for tag in re.findall(r"<(?:input|select|textarea)\b[^>]*>", template.read_text(encoding="utf-8"))
               if " id=" not in tag]
    assert unnamed == []


def test_a_room_menu_holds_only_what_it_shows_for_every_job_in_every_room(app):
    rooms = [key for key in ROOM_CLASSES if key != QUARTERS_KEY]
    for job, details in JOBS.items():
        for room_key in rooms:
            for room_mode in ("menu", "options"):
                game = in_room(room_key, details["department"], job, room_mode)
                where = (job, room_key, room_mode)
                assert {widget["kind"] for widget in menu_widgets(game)} <= {"button", "text"}, where
                page = html(app, game)
                assert "slot" not in page[page.index('class="stack room-menu"'):page.index("system-menu")], where


def test_a_staff_assistant_in_botany_sees_just_its_two_buttons():
    assert buttons(in_room(BOTANY_KEY)) == [("View Plants", "room.view_plants"),
                                            ("Talk to Botanist", "room.talk_to_botanist")]


def test_the_lighting_and_hazard_lines_show_only_when_they_have_something_to_say(app):
    def between_description_and_menu(game):
        page = html(app, game)
        return page[page.index('<p class="screen-desc">'):page.index('<div class="stack room-menu">')].count("<p")

    game = in_room(BOTANY_KEY)
    assert between_description_and_menu(game) == 1
    game.player_data["station_power"]["system_levels"]["hallway_lighting"] = 4
    assert between_description_and_menu(game) == 2
    set_hazard(game.player_data, BOTANY_KEY, "fire")
    assert between_description_and_menu(game) == 3


def test_the_status_bar_shows_the_shuttle_only_once_it_is_called(app):
    game = new_game()
    assert "status-shuttle" not in html(app, game)
    game.player_data["round"]["shuttle"].update(state="called", until=600)
    assert '<span class="status-shuttle">' in html(app, game)


def test_a_panel_shows_its_feedback_line_only_with_a_message(app):
    def feedback_line(fb):
        with app.test_request_context():
            return render_template_string('{% import "game/_ui.html" as ui %}{{ ui.feedback(fb) }}', fb=fb).strip()

    assert feedback_line(None) == feedback_line({"text": "", "tone": "info"}) == ""
    assert feedback_line({"text": "Done.", "tone": "info"}) == '<p class="feedback tone-info">Done.</p>'


LIST_PANELS = ("notes", "pda_messages", "duties", "incident_log", "ore_log", "crew_manifest", "coffee_recipes",
               "ingredients", "trade_history")


def test_every_list_panel_has_its_one_close_button_above_the_list(app):
    for panel in LIST_PANELS:
        game = new_game()
        game.open_panel(panel)
        page = html(app, game)
        assert page.count('data-action="game.close_panel"') == 1, panel
        assert page.index('data-action="game.close_panel"') < page.index('class="text-block"'), panel


# Panels whose way out is one of the choices on a short prompt or menu, and the alert that must be acknowledged.
WAY_OUT_IN_THE_CHOICES = {"charge", "computer", "equip_hand", "file_edit", "item_actions", "oxygen_announcement",
                          "pda", "put_back_tools"}


def test_every_other_panel_has_its_way_out_in_the_header():
    assert {name for name, panel in PANELS.items() if panel["close_label"] is None} == WAY_OUT_IN_THE_CHOICES
    closes_itself = {template.stem for template in PANEL_TEMPLATES.glob("*.html")
                     if "close_btn" in template.read_text(encoding="utf-8")}
    assert closes_itself == WAY_OUT_IN_THE_CHOICES - {"oxygen_announcement"}


def panel_header(page):
    """The heading of the panel on the page, and the label and action of each button beside it."""
    header = page.split('class="panel-header"', 1)[1].split("</div>", 1)[0]
    return (re.search("<h2>(.*)</h2>", header).group(1),
            [(label, action) for action, label in re.findall(r'data-action="([^"]+)"[^>]*>([^<]+)</button>', header)])


@pytest.mark.parametrize("panel, state, title, header_buttons", [
    ("crew_manifest", {}, "Crew Manifest", [("Close", "game.close_panel")]),
    ("engineering_panel", {}, "Engineering Panel", [("Close Panel", "game.close_panel")]),
    ("fabricator", {}, "Fabricator", [("Close", "game.close_panel")]),
    ("station_status", {}, "Station Status", [("Close", "game.close_panel")]),
    ("planter_rows", {}, "View Plants", [("Close", "game.close_panel")]),
    ("planter_row", {"row": 1}, "Viewing Plants - Row 2", [("Back", "panel.back")]),
    ("duties", {}, "Duties: Staff Assistant", [("Close", "game.close_panel")]),
    ("oxygen_announcement", {}, "STATION-WIDE EMERGENCY ANNOUNCEMENT", []),
    ("computer", {}, "Computer Terminal", []),
    ("stock_market", {}, "Stock Market", [("Back to Computer", "game.close_panel")]),
    ("stock_market", {"read_only": True}, "Stock Market", [("Back to PDA", "game.close_panel")]),
    ("crew_vitals", {"details": True}, "Crew Vitals Monitor",
     [("Hide Details", "panel.toggle_details"), ("Close", "game.close_panel")]),
])
def test_a_panel_is_headed_once_by_the_title_its_tab_shows(app, panel, state, title, header_buttons):
    game = new_game()
    game.open_panel(panel, **state)
    assert game.view()["title"] == title
    page = html(app, game)
    assert panel_header(page) == (str(escape(title)), header_buttons)
    assert page.count("<h2>") == 1 and "<h1" not in page


def test_only_raw_text_keeps_its_line_breaks_in_a_text_box():
    css = (Path(__file__).resolve().parent.parent / "space_online" / "webapp" / "static" / "style.css").read_text(
        encoding="utf-8")
    assert "white-space" not in re.search(r"\n\.text-block \{([^}]*)\}", css).group(1)
    assert "pre.text-block { white-space: pre-wrap; }" in css


def test_the_floor_and_navigation_sit_in_the_bottom_block_above_the_menu(app):
    for location in (None, QUARTERS_KEY, BOTANY_KEY):
        game = in_room(location or QUARTERS_KEY)
        if location is None:
            game.player_data["location"] = {"x": 0, "y": 0}
        game.floor_here().append(dict(get_item_definition("snack")))
        page = html(app, game)
        screen = page[page.index('<section class="screen '):page.index("</section>", page.index("system-menu"))]
        parts = ['class="screen-desc"', 'class="screen-bottom"', 'class="floor"', 'class="stack system-menu"']
        if location is None:
            parts.insert(3, 'class="nav-grid"')
        assert [screen.index(part) for part in parts] == sorted(screen.index(part) for part in parts), location
        assert page.count('class="floor"') == 1, location


def test_the_station_log_fills_its_column_from_an_inner_box(app):
    page = html(app, new_game())
    assert page.index('class="log-body"') < page.index('class="log-lines"') < page.index("</aside>")


def save_and_exit(page):
    """Whether Save and Exit can be pressed in the status bar, and whether any appears below the status bar."""
    bar, rest = page.split('<div class="game-columns">', 1)
    return ('data-action="game.save_and_exit"' in bar, ">Save and Exit</button>" in rest)


def test_save_and_exit_is_only_in_the_status_bar_and_only_in_the_hallway_and_quarters(app):
    hallway = new_game()
    hallway.player_data["location"] = {"x": 0, "y": 0}
    quarters = in_room(QUARTERS_KEY)
    room = in_room(BAR_KEY, "Civilian", "Bartender", "menu")
    pages = [html(app, game) for game in (hallway, quarters, room)]
    assert [save_and_exit(page) for page in pages] == [(True, False), (True, False), (False, False)]
    assert "Save and Exit" not in pages[2]


def test_the_shuttles_sections_its_head_count_and_its_coffee_machine(app):
    game = board_shuttle(new_game("Security", "Security Guard"))
    page = html(app, game)
    for text in ('<h1 class="screen-title">Crew Shuttle Common Area</h1>', ">Strap In</button>", ">Go to Command</button>",
                 ">Go to Security</button>", ">Step Off the Shuttle</button>"):
        assert text in page, text

    prisoner = game.station_crew[0]
    prisoner.update(in_jail=True, location=dict(game.player_data["location"]), warrant_reason="Smuggling")
    game.perform("room.go_to", {"section": "security"})
    page = html(app, game)
    assert '<h3 class="menu-title">The Cell</h3>' in page
    assert f'<p class="menu-text">{escape(prisoner["name"])} ({prisoner["job"]}): Smuggling</p>' in page

    game.perform("room.exit", {})
    game.perform("room.go_to", {"section": "command"})
    for npc in game.station_crew[2:]:
        npc["npc_goal"] = "board"
    game.station_crew[1].update(npc_goal=None, stays_behind=True)
    game.perform("room.head_count", {})
    page = html(app, game)
    assert "<h2>Head Count</h2>" in page
    assert f'<span>{escape(prisoner["name"])} ({prisoner["job"]}): in the shuttle&#39;s cell</span>' in page
    assert page.count('data-action="panel.page"') == 1
    assert f"data-args='{as_json(app, {'name': game.station_crew[1]['name']})}'" in page

    game.ui["panels"] = []
    game.perform("room.exit", {})
    game.perform("room.go_to", {"section": "break_room"})
    game.perform("room.coffee_machine", {})
    page = html(app, game)
    for text in ("<h2>Coffee Machine</h2>", "<legend>In the Machine</legend>", "Clear Machine", ">Brew</button>",
                 ">Coffee Grounds</button>", "Put coffee grounds and water in the machine, then brew."):
        assert text in page, text


def test_save_and_exit_goes_away_while_a_panel_is_open(app):
    for game in (new_game(), in_room(QUARTERS_KEY)):
        assert save_and_exit(html(app, game)) == (True, False)
        game.perform("game.character_sheet", {})
        assert save_and_exit(html(app, game)) == (False, False)
        assert game.view()["can_save_and_exit"] is False


@pytest.mark.parametrize("panel", ["ore_counter", "botany_vending", "cargo_orders", "order_request", "food_menu"])
def test_every_shop_shows_credits_to_the_cent(app, panel):
    game = new_game()
    game.player_data["credits"] = 20.01 - 20
    game.open_panel(panel)
    assert '<p class="center">Your credits: 0.01</p>' in html(app, game)


def test_a_sale_leaves_credits_to_the_cent():
    game = in_room(MINING_KEY)
    game.player_data["credits"] = 20.01
    game.perform("room.buy_ore", {})
    game.perform("panel.buy", {"item_id": "iron_ore"})
    assert game.player_data["credits"] == 0.01


def test_the_trade_history_says_so_when_nothing_has_been_traded(app):
    game = new_game()
    game.open_panel("trade_history")
    assert "<p>No trade history available.</p>" in html(app, game)
