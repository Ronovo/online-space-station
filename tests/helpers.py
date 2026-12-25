import json
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from flask import render_template
from ronovo_portfolio_auth.security_questions import QUESTIONS

from space_online.game.character_methods import character_creation
from space_online.game.character_methods.character_creation import JOBS
from space_online.game.helper_methods import game_clock, gas_mix, job_changes, job_events, random_events
from space_online.game.helper_methods.antagonists import THREAT_TYPES
from space_online.game.helper_methods.combat import start_fight
from space_online.game.helper_methods.crew_work import CREW_WORK
from space_online.game.helper_methods.errands import add_duty
from space_online.game.helper_methods.random_events import EVENT_CATEGORIES
from space_online.game.helper_methods.rounds import (
    ANTAGONIST,
    PEACEFUL,
    SHUTTLE_ARRIVAL_SECONDS,
    SHUTTLE_LOCKOUT_SECONDS,
    call_shuttle,
    tick_round,
)
from space_online.game import main
from space_online.game.main import SpaceStationGame
from space_online.game.helper_methods.station_air import AIR_MOLES
from space_online.game.maps.donut import ATMOSPHERICS_KEY, DEPARTURES_KEY, location_from_key
from space_online.game.objects.chemicals import CHEMICALS, CHEMISTRY_ITEMS
from space_online.game.objects.dishes import DISH_ITEMS
from space_online.game.objects.drinks import DRINK_ITEMS
from space_online.game.objects.food import PRODUCE
from space_online.game.objects.gases import GAS_TANK, ROOM_TEMP
from space_online.game.objects.ingredients import INGREDIENT_ITEMS
from space_online.game.objects.items import add_to_inventory, get_item_definition
from space_online.webapp import db

CSRF = "test-csrf-token"
QUESTION = QUESTIONS[0]
CALL_AT = 25 * 60


def fresh_interpreter(script):
    """What script prints when a new Python process runs it from the repo's folder."""
    result = subprocess.run([sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout


def set_csrf(client):
    # Login, register and logout clear the session, so the token is put back before every post.
    with client.session_transaction() as session:
        session["csrf_token"] = CSRF


def post(client, url, **data):
    set_csrf(client)
    return client.post(url, data={"csrf_token": CSRF, **data})


def act(client, **payload):
    set_csrf(client)
    return client.post("/api/act", json=payload, headers={"X-CSRF-Token": CSRF})


def register(client, username="pilot", password="hunter-22"):
    return post(client, "/register", username=username, password=password, confirm_password=password,
                question=QUESTION, answer="rex")


def start_round(client, name="Ada", job="Staff Assistant", mode=PEACEFUL):
    return post(client, "/round/start", name=name, job=job, mode=mode)


def user_id(app):
    with app.app_context():
        return db.get_db().execute("SELECT id FROM users WHERE username = 'pilot'").fetchone()["id"]


def load(app):
    with app.app_context():
        return db.load_save(user_id(app))[0]


def new_game(department="Civilian", job="Staff Assistant", mode=PEACEFUL, extras=False, pda=False, post_key=None):
    """A game in its first moment. department is the job's own, so a test reads as who is playing.

    The shift's randomly picked extra crew are left out unless extras is set, so a test knows who is aboard. The
    PDA everyone starts with is left out unless pda is "carried" or the hand to hold it in, so a test knows what
    is in the inventory. post_key is the room key of the post a job with several is given, picked at random without
    it.
    """
    assert JOBS[job]["department"] == department
    with pytest.MonkeyPatch.context() as patch:
        if not extras:
            patch.setattr(character_creation, "EXTRA_CREW_RANGE", (0, 0))
        if post_key:
            patch.setattr(character_creation, "_player_post", lambda job: post_key)
        game = SpaceStationGame(character_creation.new_shift("Ada", job, mode=mode))
    if pda != "carried":
        held = game.player_data["inventory"].pop()
        if pda:
            game.player_data["hands"][pda] = held
    return game


def in_room(room_key, department="Civilian", job="Staff Assistant", room_mode=None, **game_options):
    game = new_game(department, job, **game_options)
    game.player_data["location"] = location_from_key(room_key)
    if room_mode:
        game.ui["room_mode"] = room_mode
    return game


def threat(kind="Wizard", crew_name=None, target=None, **changes):
    """A hidden threat of kind that has not acted yet, hosted by crew_name when one is given."""
    details = THREAT_TYPES[kind]
    return {
        "type": kind, "crew_name": crew_name, "name": f"{crew_name} the {kind}" if crew_name else f"the {kind}",
        "starts_at": 0, "next_act_at": 0, "acts": 0, "reveal_after": 2, "revealed": False, "hp": details["hp"],
        "attack": details["attack"], "extra": details["extra"], "humanoid": details["humanoid"], "location": None,
        "objective": {"kind": details["objective"], "target": target, "progress": 0}, "fate": None, "hurt": [],
        **changes,
    }


def station(*threats, department="Civilian", job="Staff Assistant"):
    game = new_game(department, job, ANTAGONIST)
    game.player_data["threats"] = list(threats)
    return game


def in_atmospherics(department="Science", job="Scientist", **game_options):
    """A new game in Atmospherics. A Scientist is posted there."""
    return in_room(ATMOSPHERICS_KEY, department, job, post_key=ATMOSPHERICS_KEY if job == "Scientist" else None,
                   **game_options)


def at_atmospherics_station(panel_name=None):
    """A Scientist at the Atmospherics Station, with room.show_<panel_name> pressed when panel_name is given."""
    game = in_atmospherics(room_mode="atmospherics_station")
    if panel_name:
        game.perform(f"room.show_{panel_name}", {})
    return game


def change_job(game, job):
    """Give the player another job, as an approved access request does."""
    job_changes.change_job(game, game.player_data, job)
    return game


def crew(game, job, room_key=None):
    """The crew member with this job, the one posted in room_key when one is given."""
    return next(npc for npc in game.station_crew
                if npc["job"] == job and (room_key is None or npc["post_key"] == room_key))


def nobody_covers(game):
    """Take the Captain and the Head of Personnel off duty, so neither covers a post nobody can work."""
    crew(game, "Captain")["on_duty"] = False
    crew(game, "Head of Personnel")["on_duty"] = False


def only_working(game, *jobs):
    """Put every other post's work off, so a test watches these jobs' NPC work on its own."""
    game.player_data["crew_work"] = {room_key: 10 ** 9 for job, room_key in CREW_WORK if job not in jobs}
    return game


def hurt_badly(npc):
    npc["limbs"] = {limb: 10 for limb in npc["limbs"]}
    return npc


def away(npc):
    """Take npc off duty and out to a hallway tile, where a call can bring them back."""
    npc.update(on_duty=False, location={"x": 2, "y": 5})
    return npc


def seat(*npcs):
    for npc in npcs:
        npc["location"] = location_from_key(DEPARTURES_KEY)


def seated(game, *jobs):
    """Put the crew with these jobs in Departures, where they are aboard when the shuttle leaves. Returns them."""
    found = [crew(game, job) for job in jobs]
    seat(*found)
    return found


def stowaway(game):
    start_fight(game, "monster", {"name": "the stowaway", "hp": 5, "attack": (1, 1), "extra": None,
                                  "humanoid": False}, "It attacks!")


def shift(department="Civilian", job="Staff Assistant", mode="peaceful"):
    game = new_game(department, job, mode)
    game.player_data["round"]["call_at"] = CALL_AT
    return game


def in_departures(game):
    game.player_data["location"] = location_from_key(DEPARTURES_KEY)
    return game


def docked(game):
    at(game, CALL_AT, tick_round)
    return at(game, CALL_AT + SHUTTLE_ARRIVAL_SECONDS, tick_round)


def board_shuttle(game, called_at=SHUTTLE_LOCKOUT_SECONDS):
    """Call the crew shuttle at called_at, let it dock, and board it from Departures. The shuttle leaves at
    game.player_data["round"]["shuttle"]["until"]."""
    game.player_data["game_clock"]["elapsed_seconds"] = called_at
    call_shuttle(game, "the shift is over")
    game.player_data["game_clock"]["elapsed_seconds"] += SHUTTLE_ARRIVAL_SECONDS
    tick_round(game)
    game.player_data["location"] = location_from_key(DEPARTURES_KEY)
    game.perform("room.board", {})
    return game


def give_duty(game, **fields):
    """Put a duty on the board as the game would. Returns its id."""
    return add_duty(game.player_data, **fields)["id"]


def duty(game):
    """The one duty on the board, without the id and deadline the board gave it."""
    (only,) = game.player_data["duties"]
    return {key: value for key, value in only.items() if key not in ("id", "expires_at")}


def duty_id(game):
    return game.player_data["duties"][0]["id"]


def reports(game):
    return [title for title, *_ in game._messages]


def drain(game):
    """The log lines written so far, as dicts, starting the list over."""
    lines = [{"title": title, "message": message, "kind": kind} for title, message, kind in game._messages]
    game._messages = []
    return lines


def last_message(game):
    """The newest log line as (title, message)."""
    return game._messages[-1][:2]


def messages(game):
    """Every log line so far as (title, message)."""
    return [(title, message) for title, message, _ in game._messages]


def pda_messages(game):
    return [(message["subject"], message["text"]) for message in game.player_data["pda"]["messages"]]


def notes(game):
    return [note["text"] for note in game.player_data["notes"]]


def carried(game):
    return {item["id"]: item["quantity"] for item in game.player_data["inventory"]}


def menu_widgets(game):
    """The room menu's buttons and lines."""
    return game.view()["screen"]["buttons"]


def buttons(game):
    """The room menu as (label, action), with None as the action of a line of text."""
    return [(w.get("label") or w.get("text"), w.get("action")) for w in menu_widgets(game)]


def labels(game):
    return [label for label, _ in buttons(game)]


def panel(game):
    return game.view()["panel"]


def ctx(game):
    return panel(game)["ctx"]


def feedback(game):
    return ctx(game)["feedback"]["text"]


def html(app, game):
    with app.test_request_context():
        return render_template("game/screen.html", view=game.view())


def clicks(page, label):
    """The (action, args) that each button reading label on the page sends."""
    sent = re.findall(r'data-action="([^"]+)" data-args=\'([^\']*)\'[^>]*>' + re.escape(label) + "</button>", page)
    return [(action, json.loads(args)) for action, args in sent]


def give(game, *item_ids):
    for item_id in item_ids:
        add_to_inventory(game.player_data, get_item_definition(item_id))
    return game


def hold(game, left=None, right=None):
    """Put these items in the hands, leaving a hand given no item empty."""
    game.player_data["hands"] = {"left": left and get_item_definition(left),
                                 "right": right and get_item_definition(right)}
    return game


def index_of(game, item_id):
    return next(i for i, item in enumerate(game.player_data["inventory"]) if item.get("id") == item_id)


def select_item(game, index):
    game.ui["panels"] = []
    game.open_panel("inventory")
    game.perform("panel.select", {"index": index})


def item_action(game, index, action):
    select_item(game, index)
    game.perform("panel.actions", {})
    game.perform("panel.item_action", {"name": action})


def go(game, section):
    game.perform("room.go_to", {"section": section})
    return game


def serve(game):
    game.perform("room.serve_order", {"duty_id": duty_id(game)})


def open_station(game, room_mode, action):
    game.ui["panels"] = []
    game.ui["room_mode"] = room_mode
    game.perform(f"room.{action}", {})
    return game


def reopen(game, panel_type, **state):
    game.ui["panels"] = []
    game.open_panel(panel_type, **state)
    return game


def choose(game, label):
    choice = game.view()["choice"]
    game.perform("game.choose", {"id": choice["id"], "index": choice["buttons"].index(label)})


STATION_ITEMS = {row["name"]: item_id
                 for table in (PRODUCE, CHEMISTRY_ITEMS, CHEMICALS, INGREDIENT_ITEMS, DISH_ITEMS, DRINK_ITEMS)
                 for item_id, row in table.items()}


def called(name):
    return STATION_ITEMS.get(name, name)


def listed(rows):
    return [row["name"] for row in rows]


def add_ingredients(game, *names):
    for name in names:
        game.perform("panel.select_ingredient", {"id": called(name)})
        game.perform("panel.add_ingredient", {})


def at(game, seconds, tick=None):
    game.player_data["game_clock"]["elapsed_seconds"] = seconds
    if tick:
        tick(game)
    return game


def tick_after(game, seconds=60):
    """Run game.tick() as if seconds of real time had passed since the last one."""
    game.player_data["game_clock"]["last_real_time"] = game_clock.now() - seconds
    game.tick()
    return game


def suffocate(monkeypatch, game):
    """Run a tick in which the air kills the player. In a Peaceful round they wake up in Quarters."""
    monkeypatch.setattr(main, "apply_oxygen_tick", lambda *args: {"crossed_warnings": [], "died": True})
    return tick_after(game)


def fix_random(monkeypatch, *modules, roll=0.0, pick=lambda options: list(options)[0],
               randint=lambda low, high: high, **draws):
    """Fix every random draw in these modules: random() returns roll, choice() and randint() go through pick and
    randint, shuffle() keeps the order and sample() takes the first ones. draws replaces or adds a draw by name,
    such as uniform."""
    fake = SimpleNamespace(random=lambda: roll, choice=pick, randint=randint, shuffle=lambda items: None,
                           sample=lambda items, count: list(items)[:count])
    vars(fake).update(draws)
    for module in modules:
        monkeypatch.setattr(module, "random", fake)


def job_event(monkeypatch, game, roll=0.0, **fixed):
    """The job event the game would offer now, with job_events fixed as fix_random does."""
    fix_random(monkeypatch, job_events, roll=roll, **fixed)
    return job_events.build_job_event(game)


CATEGORY = {title: category for category, events in random_events.HALLWAY_EVENTS.items() for title, _, _ in events}


def event_title(option):
    """The title of a job or flight event, or of a hallway event's row. None for any other pick."""
    if isinstance(option, dict) and "effect" in option:
        return option["title"]
    if isinstance(option, tuple) and callable(option[-1]):
        return option[0]
    return None


def by_title(title, pick):
    """A random.choice that takes the event called title from a list of events and sends every other pick to pick."""
    def choice(options):
        options = list(options)
        titles = [event_title(option) for option in options]
        if options and None not in titles:
            return options[titles.index(title)]
        return pick(options)
    return choice


def prefer(wanted):
    """A pick that takes wanted when it is offered, and the first option otherwise."""
    return lambda options: wanted if wanted in options else options[0]


def recorder(answer=lambda options: options[0]):
    """A stand-in for random.choice, or random.randint, that answers with answer and keeps what each call was
    offered in its offered list."""
    def pick(*offered):
        pick.offered.append(list(offered[0]) if len(offered) == 1 else offered)
        return answer(*offered)
    pick.offered = []
    return pick


def said(lines, title=None):
    """The messages of these drained log lines, only those titled title when one is given."""
    return [line["message"] for line in lines if title in (None, line["title"])]


def happen(monkeypatch, game, title, pick=lambda options: options[0], randint=lambda low, high: high, roll=0.0):
    """Make the hallway or job event called title happen; every other random pick goes through pick and randint."""
    category = CATEGORY.get(title)
    pick_event = by_title(title, pick)

    def choice(options):
        options = list(options)
        if options and all(option in EVENT_CATEGORIES for option in options):
            return category
        return pick_event(options)

    fix_random(monkeypatch, random_events, job_events, pick=choice, randint=randint, roll=roll)
    if category:
        random_events.maybe_trigger_hallway_event(game)
    else:
        game.player_data["round"]["next_job_event_at"] = 0
        job_events.tick_job_events(game)
    alerts = drain(game)
    assert [alert["title"] for alert in alerts] == [title]
    return alerts[0]["message"]


def fill_air(game, fractions):
    """Replace the station's air with `fractions` ({gas: share}) at standard pressure."""
    game.player_data["atmos"]["air"] = gas_mix.mix_of(fractions, AIR_MOLES, ROOM_TEMP)
    return game


def stale_air(game):
    """Leave the station's air with no Oxygen in it, so everyone breathing it takes oxygen damage at the worst rate."""
    return fill_air(game, {"Nitrogen": 1})


def atmos(game):
    return game.player_data["atmos"]


def canister(game, index):
    return atmos(game)["canisters"][index]


def pure(gas, moles, temp=ROOM_TEMP):
    return gas_mix.mix_of({gas: 1}, moles, temp)


def tank_mix(gas, fill=1.0, temp=ROOM_TEMP):
    """A Gas Tank's worth of one gas at fill times the tank's rating."""
    return pure(gas, gas_mix.moles_at(fill * GAS_TANK["rated"], GAS_TANK["volume"], temp), temp)


def tank_item(mix, valve_open=False):
    tank = get_item_definition("gas_tank")
    tank["attributes"].update(contents=mix, valve_open=valve_open)
    return tank


def give_tank(game, mix=None):
    """Add a Gas Tank to the inventory, empty unless mix is given. Returns its inventory index."""
    add_to_inventory(game.player_data, get_item_definition("gas_tank") if mix is None else tank_item(mix))
    return len(game.player_data["inventory"]) - 1
