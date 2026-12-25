"""Game session engine for the web client.

A SpaceStationGame wraps one character's saved player_data plus its UI state
for the duration of a single request: advance the master clock, run one
client action, then describe the screen to render.
"""

import datetime
import logging
import uuid

from space_online.game.maps import donut
from space_online.game.helper_methods.stock_market import tick_market
from space_online.game.helper_methods.npc_movement import step_crew
from space_online.game.helper_methods.player_movement import move_direction
from space_online.game.helper_methods.jail import (
    can_hack_doors,
    can_player_arrest,
    is_jailed,
    scan_room_for_warrants,
    security_room_location,
    tick_jail_releases,
)
from space_online.game.helper_methods import game_clock
from space_online.game.helper_methods.antagonists import alert_level, sightings, step_threats, tick_threats
from space_online.game.helper_methods.career import pay_salary
from space_online.game.helper_methods.door_control import can_control_door
from space_online.game.helper_methods.needs import tick_needs
from space_online.game.helper_methods.pda import pda_button, send, tick_pda_needs
from space_online.game.objects.items import add_to_inventory, format_inventory_label, item_in
from space_online.game.helper_methods.crew_work import tick_crew_work
from space_online.game.helper_methods.errands import duties_button, tick_duty_expiry
from space_online.game.helper_methods.flight_events import tick_flight_event
from space_online.game.helper_methods.job_changes import tick_access_request
from space_online.game.helper_methods.job_events import tick_job_events
from space_online.game.helper_methods.hazards import HAZARDS, room_hazard, tick_hazards
from space_online.game.helper_methods.health_bands import health_band, overall_health
from space_online.game.helper_methods.combat import FIGHT_ACTIONS, fight_view, tick_fight
from space_online.game.helper_methods.rounds import kill_player, round_over, shuttle_status, tick_round
from space_online.game.helper_methods.power_constants import system_online
from space_online.game.helper_methods.station_power import tick_power
from space_online.game.helper_methods.oxygen_helper import (
    OXYGEN_WARNING_MESSAGES,
    OXYGEN_DEATH_TITLE,
    OXYGEN_DEATH_MESSAGE,
    OXYGEN_DEATH_NOTE,
    apply_oxygen_tick,
    apply_oxygen_death_state,
)
from space_online.game.helper_methods.alcohol_helper import apply_alcohol_tick
from space_online.game.helper_methods.atmos import tick_atmos
from space_online.game.helper_methods.engine import tick_engine
from space_online.game.helper_methods.bombs import floor_label, tick_bombs
from space_online.game.helper_methods.station_air import time_factor
from space_online.game.helper_methods.ui_panels import (
    CHOICE_HANDLERS,
    PANEL_ACTIONS,
    PANELS,
    default_ui_state,
)
from space_online.game.character_methods import character_sheet  # noqa: F401  (registers the character sheet panels)
from space_online.game.helper_methods import smoking  # noqa: F401  (registers what a held cigarette and lighter do)
from space_online.game.helper_methods import toolkit  # noqa: F401  (registers the Basic Tools panels)
from space_online.game.special_rooms.atmospherics import Atmospherics
from space_online.game.special_rooms.bar import Bar
from space_online.game.special_rooms.botany import Botany, announce_planter_changes
from space_online.game.special_rooms.bridge import Bridge
from space_online.game.special_rooms.cargo import Cargo, tick_cargo
from space_online.game.special_rooms.chemistry import Chemistry
from space_online.game.special_rooms.departures import Departures
from space_online.game.special_rooms.engineering import Engineering
from space_online.game.special_rooms.kitchen import Kitchen
from space_online.game.special_rooms.med_bay import MedBay
from space_online.game.special_rooms.mining import Mining
from space_online.game.special_rooms.quarters import Quarters, tick_rest
from space_online.game.special_rooms.research import Research
from space_online.game.special_rooms.security import Security
from space_online.game.special_rooms.service_window import tick_service_window
from space_online.game.special_rooms.shared import lighting_chrome

ROOM_CLASSES = {room.DOOR_KEY: room for room in (
    Bridge, MedBay, Security, Engineering, Bar, Kitchen, Botany, Chemistry, Mining, Cargo, Research, Atmospherics,
    Departures, Quarters)}

# Real-time NPC wander cadence. NPC steps run at most this often inside tick(),
# not scaled by elapsed time, so NPC pacing doesn't depend on player clicks or
# on how long the player was away.
NPC_MOVE_INTERVAL_SECONDS = 3.0

# Master clock interval (real seconds). The browser polls at this rate;
# requests arriving faster than this skip the tick and catch up on the next
# one, since power/oxygen/alcohol formulas are linear in elapsed time.
MASTER_TICK_INTERVAL_SECONDS = 1.0

GAME_ACTIONS = {}


def game_action(name, *, clear_screen=False, in_fight=False):
    """Register a SpaceStationGame method as the client action game.<name>, called with the click's args.
    clear_screen: refused while a panel is open. in_fight: stays open during a fight."""
    def register(method):
        GAME_ACTIONS[name] = (method, clear_screen, in_fight)
        return method
    return register


DEFAULT_TITLE = "Space Station Explorer"
SAVE_AND_EXIT_SCREENS = ("hallway", "quarters")
MAX_LOG_LINES = 200
MAX_NOTES = 200
LOG_NEW_SECONDS = 8
# What an action or a panel raises on arguments or state it cannot use. It costs that action or panel, not the request.
UNUSABLE_ERRORS = (KeyError, TypeError, ValueError, IndexError)

logger = logging.getLogger(__name__)


class SpaceStationGame:
    def __init__(self, player_data, ui_state=None):
        self.player_data = player_data
        self.ui = ui_state or default_ui_state()
        self.event_messages = None
        self.redirect = None
        self._messages = []

    @property
    def station_crew(self):
        return self.player_data["station_crew"]

    @property
    def ship_map(self):
        return self.player_data["ship_map"]

    def to_save_data(self):
        return self.player_data

    def alert(self, title, message, kind="info", note=None):
        """Add a line to the station log, which the screen shows beside the game. note=True also records the message
        as a note, and note="text" records that text instead."""
        self._messages.append((title, message, kind))
        log = self.player_data["log"]
        log.append(game_clock.log_line(game_clock.get_elapsed_seconds(self.player_data), title, message, kind))
        del log[:-MAX_LOG_LINES]
        self._record_note(message, note)

    def ask(self, title, message, buttons):
        """Queue a modal choice. buttons: (label, choice_handler_name or None, args)."""
        self.ui["choices"].append({
            "id": uuid.uuid4().hex[:12],
            "title": title,
            "message": message,
            "buttons": [
                {"label": label, "handler": handler, "args": args or {}}
                for label, handler, args in buttons
            ],
        })

    def announce(self, title, message, kind="info", note=None):
        """Log a station-wide announcement, which only gets through while the Communication Array is up. Its note,
        given as for alert, is recorded either way."""
        if system_online(self.player_data, "communication_array"):
            self.alert(title, message, kind)
        self._record_note(message, note)

    def page(self, subject, text):
        send(self.player_data, subject, text)

    def add_note(self, text):
        """Append a timestamped note, dropping the oldest once there are MAX_NOTES."""
        notes = self.player_data["notes"]
        notes.append({"timestamp": datetime.datetime.fromtimestamp(game_clock.now()).isoformat(), "text": text})
        del notes[:-MAX_NOTES]

    def _record_note(self, message, note):
        if note:
            self.add_note(message if note is True else note)

    def floor_here(self):
        """The items lying where the player is standing, as a list to add to or take from."""
        return self.player_data["floor"].setdefault(self.location_key(), [])

    def log_view(self):
        """The station log, newest first. A line reads as new for LOG_NEW_SECONDS after it is written."""
        elapsed = game_clock.get_elapsed_seconds(self.player_data)
        return [{"time": f"{int(entry['at'] // 60)}m", "title": entry["title"], "text": entry["text"],
                 "kind": entry["kind"], "new": elapsed - entry["at"] < LOG_NEW_SECONDS}
                for entry in reversed(self.player_data["log"])]

    def open_panel(self, panel_type, **state):
        self.ui["panels"].append({"type": panel_type, **state})

    def replace_panel(self, panel_type, **state):
        if self.ui["panels"]:
            self.ui["panels"].pop()
        self.open_panel(panel_type, **state)

    def top_panel(self):
        return self.ui["panels"][-1] if self.ui["panels"] else None

    def close_panel(self, expected_type=None):
        """Pop the top panel (only if it is expected_type, when given)."""
        top = self.top_panel()
        if top is not None and (expected_type is None or top["type"] == expected_type):
            self.ui["panels"].pop()

    def run_gated(self, gate, action):
        """Run action() and mark every panel it opens and every question it asks with gate, the room action's
        (see RoomBase.perform). None marks nothing, and a panel opened with a gate of its own keeps it."""
        before = self.ui["panels"] + self.ui["choices"]
        try:
            action()
        finally:
            if gate:
                for opened in self.ui["panels"] + self.ui["choices"]:
                    if not any(opened is old for old in before):
                        opened.setdefault("gate", gate)

    def _gate_holds(self, opened):
        """Whether the player is still in the room a panel's or question's gate names and still passes it there.
        One with no gate was not reached through a gated room action, so nothing can close it this way."""
        gate = opened.get("gate")
        if gate is None:
            return True
        return self.location_key() == gate["room"] and self.current_room().gate_allowed(gate)

    def _pending_choice(self):
        """The question waiting for an answer, once those whose gate no longer holds are dropped."""
        choices = self.ui["choices"]
        while choices and not self._gate_holds(choices[0]):
            choices.pop(0)
        return choices[0] if choices else None

    def reset_view(self):
        """Clear overlays and room menus, e.g. after moving to another screen."""
        self.ui["panels"] = []
        self.ui["room_mode"] = "menu"
        self.ui["announcement_active"] = False

    def tick(self):
        """Advance the master clock and every system tied to it, at most once per interval."""
        if (round_over(self.player_data)
                or game_clock.seconds_since_last_tick(self.player_data) < MASTER_TICK_INTERVAL_SECONDS):
            return

        real_seconds = game_clock.advance(self.player_data)
        # While the player breathes Nitrous Oxide they lose time: the whole station runs on ahead of them.
        factor = time_factor(self)
        game_clock.pass_time(self.player_data, real_seconds * (factor - 1))
        delta_seconds = real_seconds * factor

        for step in (
            lambda: tick_engine(self, delta_seconds),
            lambda: tick_power(self, delta_seconds),
            lambda: self.check_life_support_status(delta_seconds),
            lambda: apply_alcohol_tick(self.player_data, delta_seconds),
            lambda: tick_rest(self, delta_seconds),
            lambda: tick_hazards(self, delta_seconds),
            lambda: tick_atmos(self, delta_seconds),
            lambda: tick_bombs(self),
            lambda: tick_needs(self, delta_seconds),
            lambda: tick_jail_releases(self),
            lambda: tick_access_request(self),
            lambda: tick_market(self.player_data),
            lambda: announce_planter_changes(self),
            lambda: pay_salary(self),
            lambda: tick_cargo(self),
            lambda: tick_crew_work(self),
            lambda: tick_service_window(self),
            lambda: tick_job_events(self),
            lambda: tick_flight_event(self),
            lambda: tick_duty_expiry(self),
            lambda: tick_pda_needs(self),
            lambda: tick_threats(self),
            lambda: tick_fight(self),
            lambda: tick_round(self),
            lambda: self._tick_npc_move(factor),
        ):
            if round_over(self.player_data):
                break
            try:
                step()
            except Exception:
                logger.exception("Master clock subsystem failed")

    def _tick_npc_move(self, steps):
        """Advance NPCs `steps` steps at most once every NPC_MOVE_INTERVAL_SECONDS of real time."""
        clock = self.player_data["game_clock"]
        now = game_clock.now()
        if now - clock["last_npc_move_real"] >= NPC_MOVE_INTERVAL_SECONDS - 0.05:
            clock["last_npc_move_real"] = now
            for _ in range(steps):
                step_crew(self)
                step_threats(self)

    def check_life_support_status(self, delta_seconds):
        """Apply what the air they breathe does to the player and the NPCs."""
        events = apply_oxygen_tick(self.player_data, delta_seconds)
        for threshold in events["crossed_warnings"]:
            self.alert("Oxygen Warning", OXYGEN_WARNING_MESSAGES[threshold], kind="warning",
                       note=f"Suffered {threshold}% oxygen damage due to life support failure.")
        if events["died"] and not kill_player(self, "died when the oxygen ran out"):
            self.alert(OXYGEN_DEATH_TITLE, OXYGEN_DEATH_MESSAGE, kind="error")
            apply_oxygen_death_state(self.player_data)
            self.add_note(OXYGEN_DEATH_NOTE)
            self.place_player(donut.location_from_key(donut.QUARTERS_KEY))

    def location_key(self):
        return donut.location_key(self.player_data["location"])

    def current_room(self):
        room_class = ROOM_CLASSES.get(self.location_key())
        return room_class(self) if room_class else None

    def place_player(self, location):
        """Put the player at location and clear the screen. A trip to the planet lasts only in the Mining Bay, the
        shuttle is boarded only at Departures, and a fight does not follow them."""
        player_data = self.player_data
        player_data["location"] = location
        if self.location_key() != donut.MINING_KEY:
            player_data["mining"]["expedition"] = None
        if self.location_key() != donut.DEPARTURES_KEY:
            player_data["round"]["aboard"] = False
        player_data["fight"] = None
        self.reset_view()

    def _normalize_location(self):
        """Keep the player somewhere they can be: a prisoner in the jail, unless they ride in the shuttle's cell."""
        if (is_jailed(self.player_data) and not self.player_data["round"]["aboard"]
                and self.location_key() != donut.SECURITY_KEY):
            self.place_player(security_room_location())
        if self.location_key() not in self.ship_map:
            self.alert("Error", "Invalid location!", kind="error")
            self.place_player(donut.location_from_key(donut.QUARTERS_KEY))

    def _hallway_buttons(self, x, y):
        """(row, col, label, action, args) for the hallway nav grid at (x, y)."""
        cells = [(row, col, f"Go {direction.title()}", "game.move", {"direction": direction})
                 for direction, (row, col) in donut.DIRECTION_GRID.items()
                 if direction in donut.hallway_neighbors(x, y)]
        for room_key, room in donut.ROOMS.items():
            if room.hallway == (x, y):
                cells.append((*room.button, room.name, "game.enter_room", {"room_key": room_key}))
        return cells

    def hallway_view(self):
        location = self.ship_map[self.location_key()]
        style = lighting_chrome(self.player_data, place="hallway")
        x = self.player_data["location"]["x"]
        y = self.player_data["location"]["y"]

        grid = [[None] * 3 for _ in range(3)]
        for row, col, label, action, args in self._hallway_buttons(x, y):
            grid[row][col] = {"label": label, "action": action, "args": args}

        return {
            "type": "hallway",
            "title": DEFAULT_TITLE,
            "name": location["name"],
            "description": location["desc"],
            "light": style["light"],
            "coords": f"Location: {x} North, {y} East",
            "style": style,
            "grid": grid,
        }

    @game_action("enter_room", clear_screen=True)
    def enter_room(self, args):
        """Enter the special room whose door is on the current hallway tile."""
        room_key = args["room_key"]
        room = donut.ROOMS.get(room_key)
        location = self.player_data["location"]
        if room is None or room.hallway != (location["x"], location["y"]):
            return

        name = room.name
        if (self.ship_map[room_key].get("locked") and system_online(self.player_data, "security_systems")
                and not can_control_door(self.player_data, room_key)):
            if can_hack_doors(self.player_data):
                self.ask("Locked", f"The {name} door is locked. Force it with your screwdriver and wirecutters?",
                         [("Force the Lock", "hack_door", {"room_key": room_key}), ("Leave It", None, None)])
            else:
                self.alert("Locked", f"The {name} door is locked.")
            return

        self.place_player(donut.location_from_key(room_key))
        hazard = room_hazard(self.player_data, room_key)
        if hazard:
            self.alert("Hazard", HAZARDS[hazard]["here"] + " Staying here will hurt you.", kind="warning")

        if can_player_arrest(self.player_data) and not is_jailed(self.player_data):
            scan_room_for_warrants(self, room_key)

    def leave_room(self):
        """Step out of the current room onto the hallway tile in front of its door."""
        self.place_player(donut.location_from_tile(donut.ROOMS[self.location_key()].hallway))

    def perform(self, action, args):
        """Run one client action such as 'game.move', 'room.socialize', or 'panel.buy'."""
        scope, _, name = str(action).partition(".")
        args = args if isinstance(args, dict) else {}

        if round_over(self.player_data) or (self._pending_choice() and action != "game.choose"):
            return

        fighting = bool(self.player_data["fight"])
        try:
            if scope == "fight":
                if fighting and name in FIGHT_ACTIONS and not self.ui["panels"]:
                    FIGHT_ACTIONS[name](self)
            elif scope == "game" and name in GAME_ACTIONS:
                method, clear_screen, in_fight = GAME_ACTIONS[name]
                if (in_fight or not fighting) and not (clear_screen and self.ui["panels"]):
                    method(self, args)
            elif scope == "room":
                room = self.current_room()
                if room is not None and not self.ui["panels"] and not fighting:
                    room.perform(name, args)
            elif scope == "panel":
                top = self.top_panel()
                handler = PANEL_ACTIONS.get((top["type"], name)) if top else None
                if top is not None and not self._gate_holds(top):
                    self.close_panel()
                elif handler is not None:
                    self.run_gated(top.get("gate"), lambda: handler(self, top, args))
        except UNUSABLE_ERRORS:
            logger.exception("Action %r failed", action)
            self.alert("Error", "That action could not be completed.", kind="error")

    @game_action("move", clear_screen=True)
    def _move(self, args):
        if self.current_room() is None:
            move_direction(self, args["direction"])

    @game_action("character_sheet", clear_screen=True)
    def _character_sheet(self, args):
        self.open_panel("character_sheet")

    @game_action("duties", clear_screen=True)
    def _duties(self, args):
        self.open_panel("duties")

    @game_action("pda", clear_screen=True)
    def _pda(self, args):
        if pda_button(self.player_data):
            self.open_panel("pda")

    @game_action("hands", clear_screen=True, in_fight=True)
    def _hands(self, args):
        self.open_panel("hands")

    @game_action("pick_up", clear_screen=True)
    def _pick_up(self, args):
        items = self.floor_here()
        index = int(args["index"])
        if item_in(items, index, args.get("item_id")) is None:
            return
        item = items.pop(index)
        add_to_inventory(self.player_data, item)
        self.alert("Pick Up", f"You pick up the {format_inventory_label(item)}.", note=f"Picked up the {item['name']}.")

    @game_action("close_panel", in_fight=True)
    def _close_panel(self, args):
        self.close_panel()

    @game_action("choose", in_fight=True)
    def _choose(self, args):
        # The id guards against a stale click answering the next queued choice.
        choice = self._pending_choice()
        if choice is None or choice["id"] != args.get("id"):
            return
        picked = choice["buttons"][int(args["index"])]
        self.ui["choices"].pop(0)
        handler = CHOICE_HANDLERS.get(picked["handler"])
        if handler is not None:
            self.run_gated(choice.get("gate"), lambda: handler(self, **picked["args"]))

    @game_action("save_and_exit", clear_screen=True)
    def _save_and_exit(self, args):
        self.redirect = "home"

    def _panel_view(self):
        """Context for the visible (top) panel; panels whose subject vanished, whose gate no longer holds or that
        cannot be drawn auto-close."""
        while self.ui["panels"]:
            state = self.ui["panels"][-1]
            definition = PANELS.get(state["type"])
            context = None
            if definition and self._gate_holds(state):
                try:
                    context = definition["context"](self, state)
                except UNUSABLE_ERRORS:
                    logger.exception("Panel %r could not be shown", state["type"])
                    self.alert("Error", "That screen could not be shown.", kind="error")
            if context is None:
                self.ui["panels"].pop()
                continue
            return {
                "type": state["type"],
                "template": definition["template"],
                "title": context.get("title", definition["title"]),
                "close_label": context.get("close_label", definition["close_label"]),
                "close_action": definition["close_action"],
                "header_buttons": context.get("header_buttons", ()),
                "ctx": context,
            }
        return None

    def _status(self):
        """The bar above every screen: the alert level, the shift clock, the player's health, the shuttle, and any
        threat sightings.

        The clock is in whole minutes so the screen isn't redrawn every second for it.
        """
        level, tone = alert_level(self.player_data)
        health = overall_health(self.player_data)
        return {
            "alert": level,
            "alert_tone": tone,
            "health": int(health),
            "health_tone": health_band(health)[1],
            "clock": f"{int(game_clock.get_elapsed_seconds(self.player_data) // 60)}m",
            "shuttle": shuttle_status(self.player_data),
            "sightings": sightings(self.player_data),
        }

    def view(self):
        """Everything the client needs to draw the current screen."""
        self._normalize_location()
        room = self.current_room()
        if self.player_data["fight"]:
            screen = fight_view(self)
        else:
            screen = room.view() if room is not None else self.hallway_view()
        panel = self._panel_view()
        choice = self._pending_choice()
        return {
            "title": panel["title"] if panel else screen["title"],
            "status": self._status(),
            "screen": screen,
            "panel": panel,
            "choice": {
                "id": choice["id"],
                "title": choice["title"],
                "message": choice["message"],
                "buttons": [button["label"] for button in choice["buttons"]],
            } if choice else None,
            "floor": [{"index": index, "item_id": item["id"], "label": floor_label(self.player_data, item)}
                      for index, item in enumerate(self.player_data["floor"].get(self.location_key(), []))],
            "log": self.log_view(),
            "pda": pda_button(self.player_data),
            "duties": duties_button(self.player_data),
            "can_save_and_exit": panel is None and screen["type"] in SAVE_AND_EXIT_SCREENS,
            "redirect": self.redirect,
        }
