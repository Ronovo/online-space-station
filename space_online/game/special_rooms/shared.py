from space_online.game.character_methods.character_creation import group_jobs_by_department
from space_online.game.helper_methods.door_control import (
    can_control_door,
    toggle_door_lock,
)
from space_online.game.helper_methods.atmos import tank_index
from space_online.game.helper_methods.credits import charge
from space_online.game.helper_methods.lighting_helper import lighting_style
from space_online.game.helper_methods.hazards import HAZARDS, fix_hazard, room_hazard
from space_online.game.helper_methods.npc_movement import call_npc, crew_named, everyone
from space_online.game.helper_methods.posts import ASLEEP, HAZARD, HURT, JAILED, holder_reason, post_status
from space_online.game.helper_methods.power_constants import system_online
from space_online.game.helper_methods.jail import (
    is_jailed,
    jailed_away_text,
    offer_player_arrest_choice,
    player_jail_text,
)
from space_online.game.helper_methods.errands import (
    ROOM_ERRAND_KINDS,
    duty_by_id,
    finish_duty,
    open_duties,
)
from space_online.game.helper_methods.game_clock import get_elapsed_seconds
from space_online.game.helper_methods.stores import STORE_ROOMS, add_to_stores, send_from_inventory, store_of
from space_online.game.helper_methods.ui_panels import panel_action, register_panel
from space_online.game.maps.donut import SECURITY_KEY
from space_online.game.objects.botany_items import water_npc_planters
from space_online.game.objects.items import (
    add_to_inventory,
    carried_or_held,
    get_item_definition,
    inventory_index,
    item_name,
    remove_one_from_inventory,
)

def lighting_chrome(player_data, place="room"):
    """The style dict for a room or hallway at the station's current lighting."""
    return lighting_style(player_data["station_power"]["system_levels"]["hallway_lighting"], place=place)


def button(label, action, **args):
    """Room menu widget: a button that posts action with args."""
    return {"kind": "button", "label": label, "action": action, "args": args}


def text_line(text, *, tone=None, style=None):
    """Room menu widget: a line of text. style is None, 'title' or 'italic'."""
    return {"kind": "text", "text": text, "tone": tone, "style": style}


def room_action(fn=None, *, station=None, npc=None):
    """Allow a room method to be called from the client.

    station: a station-menu mode the player must be authorized for.
    npc: the job of the crew member who must be at their post in the room and able to work, or a function of the
    room that gives it.
    An action that names both takes either. What it opens or asks closes again once neither holds.
    """
    def wrap(method):
        method.room_action = True
        method.station = station
        method.npc = npc
        return method
    return wrap(fn) if fn is not None else wrap


def back_button():
    return button("Back to Station Menu", "room.set_mode", mode="menu")


def member_named(game, name):
    """The player or the crew member called name, or None."""
    if name == game.player_data["name"]:
        return game.player_data
    return crew_named(game.station_crew, name)


def no_signal(game):
    """Say so and return True when the Communication Array is down, so nobody can be called."""
    if system_online(game.player_data, "communication_array"):
        return False
    game.alert("No Signal", "The Communication Array is down. Nobody can be called.", kind="warning")
    return True


def incapacitated_text(member):
    return f"{member['name']} is too badly hurt to work and needs a doctor."


# The title of the alert that answers a call to a post holder who can't come, by why they can't.
UNCALLABLE_TITLES = {JAILED: "In Jail", HURT: "Hurt", ASLEEP: "Asleep"}


def available_npc(game, job_name, room_key):
    """The NPC posted as job_name in room_key if they are at their post and able to work (never a post the player
    holds), or None. A hazard in the room clears them out of it."""
    status = post_status(game, job_name, room_key)
    return status.holder if status.reason is None else None


def unavailable_text(game, npc, job_name, room_key):
    """Why npc, posted as job_name in room_key, can't work there: jailed, too hurt, cleared out by a hazard, or asleep
    at the post. None when nothing but being away from the post keeps them."""
    reason = holder_reason(game.player_data, npc)
    if reason == JAILED:
        return jailed_away_text(npc, get_elapsed_seconds(game.player_data))
    if reason == HURT:
        return incapacitated_text(npc)
    if reason == HAZARD:
        hazard = room_hazard(game.player_data, room_key)
        return f"The {job_name} has cleared out until the {HAZARDS[hazard]['name']} is dealt with."
    if reason == ASLEEP:
        return f"{npc['name']} is asleep at their post."
    return None


def npc_contact_widgets(game, job_name, room_key, *, talk_label=None, talk_action=None, absent_flavor=None):
    """Widgets for an NPC-dependent action, gated on the NPC posted as job_name in room_key being present.

    - If the player themself holds that post, or nobody holds it at all, nothing is shown.
    - If an on-duty NPC holds it, show the normal action button, or nothing with no talk_label.
    - If that NPC is jailed, show their release countdown.
    - If that NPC is too badly hurt to work, say so.
    - If a hazard has cleared the room, say so.
    - If that NPC is off duty, show a status line plus a "Call {name}" button.
    - If that NPC is asleep at the post, say so.
    """
    holder, reason, _ = post_status(game, job_name, room_key)
    if holder is None:
        return []

    if reason is None:
        return [button(talk_label, f"room.{talk_action}")] if talk_label else []

    unavailable = unavailable_text(game, holder, job_name, room_key)
    if unavailable:
        return [text_line(unavailable, tone="warn", style="italic")]

    return [
        text_line(absent_flavor or f"The {job_name} is away from their post.", tone="muted", style="italic"),
        button(f"Call {holder['name']}", "room.call_npc", job=job_name),
    ]


def scientist_widgets(room):
    """The contact widgets every science lab shows for its Scientist."""
    return npc_contact_widgets(
        room.game,
        "Scientist",
        room.DOOR_KEY,
        talk_label="Talk to Scientist",
        talk_action="talk_to_scientist",
        absent_flavor="The scientist is away from the lab.",
    )


class RoomBase:
    """A room whose @room_action methods the client can call."""

    ROOM_TITLE = ""
    DOOR_KEY = None
    # Station menu entries: {"label", "mode", "subdepartments"?}
    STATION_ENTRIES = ()

    def __init__(self, game):
        self.game = game
        self.player_data = game.player_data
        self.station_crew = game.station_crew

    @classmethod
    def stations_for(cls, subdepartment):
        """The station menu entries someone of subdepartment may work here: none without control of the door."""
        if not can_control_door({"subdepartment": subdepartment}, cls.DOOR_KEY):
            return []
        return [entry for entry in cls.STATION_ENTRIES
                if entry.get("subdepartments") is None or subdepartment in entry["subdepartments"]]

    def perform(self, name, args):
        method = getattr(self, name, None)
        if not callable(method) or not getattr(method, "room_action", False):
            return
        gate = None
        if method.station or method.npc:
            npc = method.npc(self) if callable(method.npc) else method.npc
            gate = {"room": self.DOOR_KEY, "station": method.station, "npc": npc}
            if not self.gate_allowed(gate):
                return
        self.game.run_gated(gate, lambda: method(**args))


class SpecialRoomBase(RoomBase):
    """Shared shell for door-keyed special rooms (not Quarters)."""

    ROOM_HEADING = ""
    ROOM_DESCRIPTION = ""
    # The posts whose NPCs this room's contact sections can call back: {job: room key of the post}.
    CONTACT_POSTS = {}

    def can_control(self):
        return can_control_door(self.player_data, self.DOOR_KEY)

    def available_stations(self):
        """The stations here the player may work. A prisoner works none."""
        return [] if is_jailed(self.player_data) else self.stations_for(self.player_data["subdepartment"])

    def station_allowed(self, mode):
        return any(entry["mode"] == mode for entry in self.available_stations())

    def gate_allowed(self, gate):
        """Whether the player passes a room action's gate: its station is theirs to work, or its crew member is at
        their post here."""
        return ((gate["station"] is not None and self.station_allowed(gate["station"]))
                or (gate["npc"] is not None and available_npc(self.game, gate["npc"], self.DOOR_KEY) is not None))

    def hazard(self):
        """The kind of hazard in this room, or None."""
        return room_hazard(self.player_data, self.DOOR_KEY)

    def view(self):
        style = lighting_chrome(self.player_data)
        hazard = self.hazard()
        return {
            "type": "room",
            "title": self.ROOM_TITLE,
            "heading": self.ROOM_HEADING,
            "description": self.ROOM_DESCRIPTION,
            "light": style["light"],
            "hazard": HAZARDS[hazard]["here"] if hazard else "",
            "style": style,
            "buttons": self.buttons(),
        }

    def buttons(self):
        hazard = self.hazard()
        fix = [button(HAZARDS[hazard]["fix"], "room.fix_hazard")] if hazard else []
        return fix + self.menu_buttons()

    def menu_buttons(self):
        mode = self.game.ui["room_mode"]
        if mode == "options":
            return self.options()
        if mode != "menu":
            widgets = self.mode_buttons(mode)
            if widgets is not None:
                return widgets
        return self.station_menu()

    def mode_buttons(self, mode):
        """The menu of a station the player may work, which the room gives as station_buttons(mode), with the way
        back. None for any other mode."""
        if not self.station_allowed(mode):
            return None
        return self.station_buttons(mode) + [back_button()]

    def options(self):
        """Room options, led by a button for each duty that is done here. Whoever can control the door also gets
        the way back to the station menu."""
        return self.duty_widgets() + self.room_options() + ([back_button()] if self.can_control() else [])

    def room_duties(self):
        """The deliver and help duties for this room whose giver is here to take them."""
        return [duty for duty in open_duties(self.player_data, ROOM_ERRAND_KINDS, self.DOOR_KEY)
                if available_npc(self.game, duty["giver"], self.DOOR_KEY) is not None]

    def duty_widgets(self):
        return [
            button(f"Deliver {item_name(duty['item'])}" if duty["kind"] == "deliver"
                   else f"Help the {duty['giver']} {duty['label']}", "room.complete_duty", duty_id=duty["id"])
            for duty in self.room_duties()
        ]

    def station_menu(self):
        """Authorized station menu, or the regular room options."""
        if not self.can_control():
            return self.options()
        widgets = [
            button(entry["label"], "room.open_station", mode=entry["mode"])
            for entry in self.available_stations()
        ]
        widgets.append(button("Lock/Unlock Door", "room.toggle_door"))
        widgets.append(button("Room Options", "room.set_mode", mode="options"))
        return widgets

    @room_action
    def set_mode(self, mode):
        if mode in ("menu", "options"):
            self.game.ui["room_mode"] = mode

    @room_action
    def open_station(self, mode):
        if self.station_allowed(mode):
            self.game.ui["room_mode"] = mode

    @room_action
    def toggle_door(self):
        toggle_door_lock(self.game, self.DOOR_KEY)

    @room_action
    def fix_hazard(self):
        fix_hazard(self.game, self.DOOR_KEY)

    @room_action
    def call_npc(self, job):
        room_key = self.CONTACT_POSTS.get(job)
        if room_key is None:
            return
        holder, reason, _ = post_status(self.game, job, room_key)
        if holder is None:
            return

        if reason in UNCALLABLE_TITLES:
            self.game.alert(UNCALLABLE_TITLES[reason], unavailable_text(self.game, holder, job, room_key))
            return
        if no_signal(self.game):
            return

        success, message = call_npc(holder)
        self.game.alert("Call Successful" if success else "No Answer", message)
        if success:
            offer_player_arrest_choice(self.game, holder, place="call")

    @room_action
    def complete_duty(self, duty_id):
        """Finish a deliver or help duty for the giver in this room."""
        duty = duty_by_id(self.player_data, duty_id)
        if duty not in self.room_duties():
            return
        giver, label, reward = duty["giver"], duty["label"], duty["reward"]
        if duty["kind"] == "help":
            if giver == "Botanist":
                water_npc_planters(self.player_data, get_elapsed_seconds(self.player_data))
            finish_duty(self.game, duty, f"Helped the {giver} {label} for {reward} credits.",
                        f"You {label}. The {giver} pays you {reward} credits.", reward)
            return
        index = (tank_index(self.player_data, duty["gas"]) if duty.get("gas")
                 else inventory_index(self.player_data, duty["item"]))
        if index is None:
            self.game.alert("Nothing to Deliver", f"You don't have {label} to deliver.")
            return
        remove_one_from_inventory(self.player_data, index)
        if STORE_ROOMS.get(store_of(duty["item"])) == self.DOOR_KEY:
            add_to_stores(self.player_data, duty["item"])
        finish_duty(self.game, duty, f"Delivered {label} to the {giver} for {reward} credits.",
                    f"The {giver} takes {label} and pays you {reward} credits.", reward)

    @room_action
    def exit(self):
        """Leave the room unless the player is jailed. A locked door only stops people coming in."""
        if is_jailed(self.player_data) and self.DOOR_KEY == SECURITY_KEY:
            self.game.alert("In Jail", player_jail_text(self.player_data))
            return
        self.game.leave_room()


def send_to_stores(game, store, where, nothing):
    """Send everything the player carries that belongs in store up to it, keeping back one of each item an open
    deliver duty asks for, and say what went and what was kept."""
    wanted = [duty["item"] for duty in open_duties(game.player_data, ("deliver",))]
    sent, kept = send_from_inventory(game.player_data, store, keep=wanted)
    kept_line = f" Kept back: {_listed(kept)}." if kept else ""
    if not sent:
        game.alert("Station Stores", nothing + kept_line)
        return
    game.alert("Station Stores", f"You send {_listed(sent)} to {where}.{kept_line}",
               note=f"Sent {_listed(sent)} to {where}.{kept_line}")


def _listed(counts):
    return ", ".join(f"{count} {name}" for name, count in counts.items())


def send_produce_to_kitchen(game):
    send_to_stores(game, "produce", "the Kitchen", "You have no produce the kitchen cooks with.")


def issue_gear(game, item_ids, title, source, kit):
    """Hand the player whichever of item_ids they aren't already carrying or holding."""
    missing = [item_id for item_id in item_ids if not carried_or_held(game.player_data, (item_id,))]
    if not missing:
        game.alert(title, f"You already have {kit}.")
        return
    for item_id in missing:
        add_to_inventory(game.player_data, get_item_definition(item_id))
    names = " and ".join(item_name(item_id) for item_id in missing)
    game.alert(title, f"You take the {names} from {source}. Equip them from Hands to use them.",
               note=f"Took the {names} from {source}.")


def sell_item(game, item_id, price, seller):
    """Charge price and put item_id in the inventory. Returns False when the player can't afford it."""
    item = get_item_definition(item_id)
    if not charge(game, price, item["name"]):
        return False
    add_to_inventory(game.player_data, item)
    game.add_note(f"Bought {item['name']} from {seller} for {price} credits.")
    return True


def sell_from_stock(game, item_id, price, seller, left, sold_out):
    """Sell item_id as sell_item does, out of left ({item id: how many remain}; an item not in it never runs out).
    At 0 nothing sells and the player is told sold_out."""
    if left.get(item_id, 1) <= 0:
        game.alert("Out of Stock", sold_out)
    elif sell_item(game, item_id, price, seller) and item_id in left:
        left[item_id] -= 1


def register_stand(panel_type, title, intro, prices, seller, stock=None):
    """A stand where a crew member sells items for the credits in prices ({item id: price}).

    stock, for a stand that can run out, is fn(game) -> {item id: how many are left}. A sale takes one off, and
    nothing sells at 0.
    """
    def stock_left(game):
        return stock(game) if stock else {}

    @register_panel(panel_type, title, template="stand")
    def stand_panel(game, state):
        left = stock_left(game)
        return {
            "intro": intro,
            "credits": game.player_data["credits"],
            "goods": [{"id": item_id, "name": item_name(item_id), "price": price,
                       **({"stock": left[item_id]} if item_id in left else {})}
                      for item_id, price in prices.items()],
        }

    @panel_action(panel_type, "buy")
    def buy(game, state, args):
        item_id = args["item_id"]
        if item_id in prices:
            sell_from_stock(game, item_id, prices[item_id], seller, stock_left(game),
                            f"{item_name(item_id)} is sold out at {seller}.")


@register_panel("crew_manifest", "Crew Manifest")
def crew_manifest_panel(game, state):
    player_data = game.player_data
    all_crew = everyone(player_data)
    departments = []
    for dept_name, jobs_in_dept in group_jobs_by_department():
        members = []
        for crew_member in sorted((member for member in all_crew if member["job"] in jobs_in_dept),
                                  key=lambda member: jobs_in_dept.index(member["job"])):
            job = crew_member["job"]
            is_player = crew_member is player_data
            tags = (
                (" (YOU)" if is_player else "")
                + (" [WANTED]" if crew_member["warrant"] else "")
                + (" [JAILED]" if is_jailed(crew_member) else "")
            )
            members.append({"text": f"- {job}: {crew_member['name']}{tags}", "is_player": is_player})
        departments.append({"name": dept_name.upper(), "members": members})
    return {"departments": departments}
