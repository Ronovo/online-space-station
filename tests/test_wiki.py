import re

import pytest
from markupsafe import escape

from helpers import register, start_round
from space_online.game.helper_methods import (
    flight_events,
    lighting_helper,
    oxygen_helper,
    power_constants,
    random_events,
    rounds,
)
from space_online.game.character_methods.character_creation import JOBS, STARTING_FILES
from space_online.game.helper_methods.artifacts import ARTIFACT_KINDS, TELE_MULTIPLIERS
from space_online.game.helper_methods.errands import MAX_OPEN_DUTIES
from space_online.game.helper_methods.pda import LOW_ORE, MAX_FILE_CHARS, MAX_MESSAGES, MAX_OWN_FILES
from space_online.game.helper_methods.stores import MAX_ORE, STARTING_ORE
from space_online.game.objects.botany_items import BOTANY_ITEMS, BOTANY_SEED_IDS, BOTANY_VEND_CATALOG
from space_online.game.objects.items import get_item_definition
from space_online.game.objects.mining_items import SURFACE_ORES
from space_online.game.special_rooms.cargo import COUNTER_PRICES, ORDER_PRICES
from space_online.game.special_rooms import quarters
from space_online.game.special_rooms.med_bay import COST_MULTIPLIERS
from space_online.webapp.wiki import PAGES, WIKI_SECTIONS, file_text, job_stations, page_slug, render_markdown


def text(response):
    return response.get_data(as_text=True)


def flat(response):
    """A page's text with every run of white space as one space."""
    return " ".join(text(response).split())


def test_the_index_lists_basics_then_systems_then_jobs_without_a_login(client):
    response = client.get("/wiki/")
    assert response.status_code == 200
    html = text(response)
    assert [section for section, _ in WIKI_SECTIONS] == ["Basics", "Systems", "Jobs"]
    positions = [html.index(f"<h2>{section}</h2>") for section, _ in WIKI_SECTIONS]
    assert positions == sorted(positions)
    for _, titles in WIKI_SECTIONS:
        for title in titles:
            assert f'href="/wiki/{page_slug(title)}"' in html


@pytest.mark.parametrize("slug", sorted(PAGES))
def test_every_page_opens_without_a_login(client, slug):
    response = client.get(f"/wiki/{slug}")
    assert response.status_code == 200
    html = text(response)
    assert f"<h1>{PAGES[slug]}</h1>" in html
    assert 'aria-current="page"' in html


def test_every_guide_link_on_every_page_works(client):
    links = set()
    for slug in PAGES:
        links.update(re.findall(r'href="(/wiki/[^"]*)"', text(client.get(f"/wiki/{slug}"))))
    for link in sorted(links):
        assert client.get(link).status_code == 200, link


def test_page_names_use_underscores_and_unknown_pages_are_missing(client):
    assert page_slug("Head of Personnel") == "Head_of_Personnel"
    assert client.get("/wiki/Head_of_Personnel").status_code == 200
    for name in ("Head of Personnel", "Nowhere"):
        assert client.get(f"/wiki/{name}").status_code == 404


@pytest.mark.parametrize("name, page", [("head_of_personnel", "Head_of_Personnel"),
                                        ("getting-started", "Getting_Started"), ("bridge", "Bridge_and_Personnel"),
                                        ("Head-of-Personnel", "Head_of_Personnel")])
def test_the_wrong_case_hyphens_and_the_start_of_one_page_name_redirect_to_the_page(client, name, page):
    response = client.get(f"/wiki/{name}")
    assert (response.status_code, response.headers["Location"]) == (302, f"/wiki/{page}")


def test_a_name_that_starts_two_pages_is_missing(client):
    assert client.get("/wiki/station_st").status_code == 404


def test_every_job_has_a_page():
    jobs = dict(WIKI_SECTIONS)["Jobs"]
    assert set(jobs) == set(JOBS)


def test_a_job_page_shows_the_job_from_the_game(client):
    html = text(client.get("/wiki/Doctor"))
    assert f"<dd>{JOBS['Doctor']['credits']}</dd>" in html
    assert f"<dt>Career salary</dt><dd>{JOBS['Doctor']['credits'] // 10} every 10 minutes</dd>" in html
    assert str(escape(JOBS["Doctor"]["description"])) in html
    assert "<li>MedBay: MedBay Station</li>" in html


@pytest.mark.parametrize("page, workers", [
    ("Bar", "Bartenders"), ("Botany", "Botanists"), ("Cargo", "Quartermasters"), ("Chemistry", "Scientists"),
    ("Engineering", "Engineers"), ("Kitchen", "Chefs"), ("Medical", "Doctors"), ("Mining", "Miners"),
])
def test_a_room_page_says_who_can_work_its_station(client, page, workers):
    assert f"{workers}, the Head of Personnel and the Captain can work it." in flat(client.get(f"/wiki/{page}"))


def test_the_guide_quotes_the_range_bounties_and_the_treatment_prices(client):
    bounties = "Small 100, Medium 200, Large 400 credits"
    assert f"each size in a shift: {bounties}. A Dud pays nothing." in flat(client.get("/wiki/Atmospherics"))
    assert f"the range bounty for its size: {bounties}." in flat(client.get("/wiki/Duties_and_Job_Events"))
    assert "for 100, 200, 400 credits by size." in flat(client.get("/wiki/Scientist"))
    prices = ", ".join(f"{kind} {price}" for kind, price in COST_MULTIPLIERS.items())
    assert f"for a price per point of damage: {prices} credits." in flat(client.get("/wiki/Health"))
    assert f"It costs, per point of damage: {prices} credits." in flat(client.get("/wiki/Medical"))


def test_the_guide_says_save_and_exit_goes_away_while_a_panel_is_open(client):
    assert ("in the hallways and your Quarters while no panel is open, takes you back to the lobby"
            in flat(client.get("/wiki/Getting_Started")))


def test_job_stations_follow_door_access():
    assert job_stations("Staff Assistant") == []
    assert job_stations("Head of Personnel") == ["Bridge: HoP's Station", "MedBay: MedBay Station",
                                                 "Engineering Bay: Engineering Station", "Bar: Bartender Station",
                                                 "Kitchen: Chef Station", "Botany Lab: Botany Station",
                                                 "Chemistry: Chemistry Station", "Mining Bay: Miner Station",
                                                 "Cargo Bay: Cargo Station", "Research Lab: the Artifact Section",
                                                 "Research Lab: the Teleporter Room",
                                                 "Atmospherics: Atmospherics Station"]
    assert "Bridge: Captain's Station" in job_stations("Captain")
    assert len(job_stations("Captain")) == 14
    assert job_stations("Scientist") == ["Chemistry: Chemistry Station", "Research Lab: the Artifact Section",
                                         "Research Lab: the Teleporter Room", "Atmospherics: Atmospherics Station"]
    assert job_stations("Chef") == ["Kitchen: Chef Station"]


def test_the_kitchen_chemistry_and_mining_pages_quote_the_game(client):
    assert "<tr><td>Omelette</td><td>Egg, Cheese, Butter</td><td>18</td></tr>" in text(client.get("/wiki/Kitchen"))
    assert "<tr><td>Potato</td><td>Starch</td></tr>" in text(client.get("/wiki/Chemistry"))
    assert "<td>Sand Crawler, Dune Stalker</td>" in text(client.get("/wiki/Mining"))


def test_the_research_page_sets_out_the_teleporter_formulas(client):
    html = text(client.get("/wiki/Research"))
    for line in ("console = m &times; station + c", "m = (a2 - a1) &divide; (r2 - r1)", "c = a1 - m &times; r1",
                 "X = 2 &times; 6 + 3 = 15 and Y = 4 &times; 6 - 1 = 23",
                 f"<b>m</b> is a multiplier: {', '.join(map(str, TELE_MULTIPLIERS))}."):
        assert line in html, line
    assert f"<td>{ARTIFACT_KINDS['healer']['shows']}</td>" in html


def test_the_cargo_hazards_stores_botany_antagonists_and_duties_pages_quote_the_game(client):
    cargo = text(client.get("/wiki/Cargo"))
    assert f"<tr><td>Medkit</td><td>{ORDER_PRICES['medkit']}</td><td>{COUNTER_PRICES['medkit']}</td></tr>" in cargo
    assert "<tr><td>Gold Ore</td><td>60</td></tr>" in cargo
    assert "<tr><td>Hull breach</td><td>Wrench</td><td>oxygen</td></tr>" in text(client.get("/wiki/Hazards"))
    assert f"<td>{STARTING_ORE}</td><td>{MAX_ORE}</td>" in text(client.get("/wiki/Station_Stores"))
    assert "<td>Golden Apple</td>" in text(client.get("/wiki/Botany"))
    antagonists = text(client.get("/wiki/Antagonists"))
    assert "Out to steal 400 credits: needs 400 credits stolen." in antagonists
    assert "<td>Cripple the station&#39;s systems</td>" in antagonists
    assert f"You can have {MAX_OPEN_DUTIES} at once" in text(client.get("/wiki/Duties_and_Job_Events"))


def test_the_pda_page_quotes_the_game(client):
    html = text(client.get("/wiki/PDA"))
    for line in (f"It keeps the last {MAX_MESSAGES}.", f"<td>The ore store is down to {LOW_ORE} or less</td>",
                 f"<b>home/</b> holds files you write yourself: up to {MAX_OWN_FILES} of them",
                 f"{MAX_FILE_CHARS} characters.",
                 f"The {len(SURFACE_ORES)} ores found in veins"):
        assert line in html, line
    assert f"There are {len(SURFACE_ORES)} ores to identify" in text(client.get("/wiki/Mining"))


def test_the_pda_page_says_a_chef_scan_shows_what_it_mends_only_for_mutant_produce(client):
    html = " ".join(text(client.get("/wiki/PDA")).split())
    assert "how much hunger it feeds and, for mutant produce, what it mends" in html
    assert "how much hunger it feeds and what it mends" not in html


def test_the_botany_page_lists_the_vending_machine_from_the_game(client):
    html = text(client.get("/wiki/Botany"))
    price, stock = BOTANY_VEND_CATALOG["chainsaw"]
    assert f"<tr><td>Chainsaw</td><td>{price}</td><td>{stock}</td></tr>" in html


GUIDE_LINK = '<a class="btn btn-small" href="/wiki/" target="_blank" rel="noopener">Player Guide</a>'


def test_every_page_links_to_the_guide_from_its_header_in_a_new_tab(client):
    for url in ("/login", "/register", "/wiki/", "/wiki/Health"):
        page = text(client.get(url))
        assert page.count(GUIDE_LINK) == 1 and "Log Out" not in page, url
    assert text(client.get("/login")).count('href="/wiki/"') == 1
    register(client)
    assert text(client.get("/")).count('href="/wiki/"') == 1
    start_round(client)
    for url in ("/", "/play", "/wiki/Health"):
        page = text(client.get(url))
        assert page.count(GUIDE_LINK) == 1 and page.index("Log Out") < page.index(GUIDE_LINK), url


def test_the_hazards_page_lists_every_hallway_accident(client):
    page = text(client.get("/wiki/Hazards"))
    accidents = [title for title, _, _ in random_events.HALLWAY_EVENTS["bad"]]
    assert accidents and all(f"<td>{title}</td>" in page for title in accidents)
    assert "<td>Chemical Spill</td><td>Left leg 5-10%, burn 5-15%, poison 10-20%</td>" in page


def test_the_life_support_page_works_its_damage_rate_out_from_the_game(client, monkeypatch):
    page = text(client.get("/wiki/Life_Support"))
    assert "16% a minute just past a limit" in page and "32% a minute the further past it" in page
    monkeypatch.setattr(oxygen_helper, "BASE_DAMAGE_PER_TICK", 8)
    page = text(client.get("/wiki/Life_Support"))
    assert "32% a minute just past a limit" in page and "64% a minute the further past it" in page


def test_the_power_page_says_when_the_lights_dim(client, monkeypatch):
    monkeypatch.setattr(lighting_helper, "DIM_LIGHTING_BATTERY", 21)
    monkeypatch.setattr(lighting_helper, "EMERGENCY_LIGHTING_BATTERY", 7)
    page = text(client.get("/wiki/Power"))
    assert "At 21% battery or less" in page and "at 7% or less they drop to red" in page


def test_the_shuttle_page_quotes_the_game(client, monkeypatch):
    monkeypatch.setattr(rounds, "LAUNCH_WARNING_SECONDS", 20)
    monkeypatch.setattr(rounds, "LAUNCH_THROW_DAMAGE_RANGE", (11, 22))
    monkeypatch.setattr(rounds, "FLIGHT_EVENT_RANGE_SECONDS", (5, 45))
    monkeypatch.setattr(quarters, "SHUTTLE_BED_HEAL_PER_MINUTE", 35)
    monkeypatch.setattr(flight_events, "TURBULENCE_DAMAGE_RANGE", (6, 16))
    monkeypatch.setattr(flight_events, "FLIGHT_REMEDY_REWARD_RANGE", (40, 90))
    page = " ".join(text(client.get("/wiki/Rounds_and_the_Shuttle")).split())
    for line in ("the shuttle warns 20 seconds before it leaves", "hurts a limb by 11-22%",
                 "it mends every limb by 35% a minute", "one thing happens 5 to 45 seconds into the flight",
                 "hurts a limb by 6-16% if you aren't strapped in", "they pay you 40-90 credits",
                 "<tr><td>Security</td><td>Security Guards and the Captain</td>"):
        assert line in page, line
    assert "The bed in the crew shuttle's Medical Bay mends them faster." in " ".join(
        text(client.get("/wiki/Health")).split())


def test_the_power_page_quotes_the_game_s_power_alerts(client, monkeypatch):
    page = " ".join(text(client.get("/wiki/Power")).split())
    for alert in (power_constants.LOW_POWER_ALERT, power_constants.POWER_OUTAGE_ALERT):
        assert str(escape(alert)) in page, alert
    monkeypatch.setattr(power_constants, "LOW_POWER_ALERT", "Battery low. Light the engine.")
    assert "Battery low. Light the engine." in text(client.get("/wiki/Power"))


def test_the_cargo_page_sells_every_botany_product_aloe_included(client):
    grown = [get_item_definition(BOTANY_ITEMS[seed_id]["attributes"]["produces"])["name"]
             for seed_id in BOTANY_SEED_IDS]
    assert "Aloe" in grown
    assert f": {', '.join(grown)}</td>" in text(client.get("/wiki/Cargo"))


def test_the_crew_page_says_sleeping_crew_never_answer_a_call(client):
    page = text(client.get("/wiki/Crew"))
    calls = page[page.index("<b>Call</b>"):page.index("<h2>Too hurt to work</h2>")]
    assert "asleep" in calls and "never answers" in calls and 'href="/wiki/Life_Support"' in calls


@pytest.mark.parametrize("slug, button", [("Duties_and_Job_Events", "<b>Duties</b> button"),
                                          ("Getting_Started", "<h2>The Character Sheet</h2>")])
def test_the_guide_leaves_the_fight_screen_out_of_where_duties_and_the_sheet_open(client, slug, button):
    page = " ".join(text(client.get(f"/wiki/{slug}")).split())
    said = page[page.index(button):][:160]
    assert "every screen except a fight" in said


def test_a_wiki_page_becomes_markdown_text(app):
    with app.test_request_context():
        stores = file_text("Station Stores")
        botanist = file_text("Botanist")
    assert stores.startswith("# Station Stores\n\nThe departments run on what the others make.")
    assert "| Store | Filled by | Used by | Starts with | Holds |\n| --- | --- | --- | --- | --- |\n| Ore |" in stores
    assert "\n\n## When the crew hold the jobs\n\n" in stores
    assert "- The Miner sends up 2 ore every 60 seconds.\n- The Botanist sends" in stores
    assert "- **Miner**: sell ore at the [Cargo](Cargo.md) Bay's export counter.\n" in stores
    assert "Player Guide" not in stores and "<" not in stores and stores.endswith(".\n")

    assert botanist.startswith("# Botanist\n\n**Department**\n\nCivilian\n\n")
    assert "**Stations**\n\n- Botany Lab: Botany Station\n\n" in botanist
    assert "**Crop Request**: the Bartender asks for a piece of produce you carry or have growing" in botanist


def test_markdown_renders_as_headings_paragraphs_lists_emphasis_and_tables():
    markdown = ("# Title\n\nOne line\nand the next.\n\n## Part\n### Bit\n#### Not a heading\n\n"
                "- **Bold** item\n- *Italic* item\n\n| A | B |\n| --- | --- |\n| 1 | **2** |\n\n| No | Header |\n")
    assert render_markdown(markdown) == "\n".join((
        "<h1>Title</h1>",
        "<p>One line and the next.</p>",
        "<h2>Part</h2>",
        "<h3>Bit</h3>",
        "<p>#### Not a heading</p>",
        "<ul><li><b>Bold</b> item</li><li><i>Italic</i> item</li></ul>",
        '<table class="wiki-table"><thead><tr><th>A</th><th>B</th></tr></thead>'
        "<tbody><tr><td>1</td><td><b>2</b></td></tr></tbody></table>",
        '<table class="wiki-table"><tbody><tr><td>No</td><td>Header</td></tr></tbody></table>',
    ))


def test_markdown_shows_any_html_in_a_file_as_text():
    assert render_markdown("<script>alert(1)</script> & **<b>**") == (
        "<p>&lt;script&gt;alert(1)&lt;/script&gt; &amp; <b>&lt;b&gt;</b></p>")


def test_a_guide_file_keeps_the_wiki_pages_links_to_other_pages(app):
    with app.test_request_context():
        assert "See [Health](Health.md)." in file_text("Items and Hands")
        assert "guide index" in file_text("Getting Started") and "[guide index]" not in file_text("Getting Started")


def test_a_link_opens_only_a_file_in_the_guide_folder():
    assert render_markdown("See [Health](Health.md), [Cargo](Cargo.md) and [<b>](x.md).", ["Health.md"]) == (
        '<p>See <button type="button" class="link-button" data-action="panel.follow" '
        "data-args='{&#34;name&#34;: &#34;Health.md&#34;}'>Health</button>, Cargo and &lt;b&gt;.</p>")


def test_a_guide_page_and_the_sample_home_file_render_with_no_markdown_left(app):
    with app.test_request_context():
        pages = (file_text("Station Stores"), file_text("Botanist"), STARTING_FILES["home/home.md"])
    for page in pages:
        html_text = re.sub(r"<[^>]+>", "", render_markdown(page))
        assert "**" not in html_text and "| " not in html_text and "\n#" not in "\n" + html_text, page[:20]
