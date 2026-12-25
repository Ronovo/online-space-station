"""Service rooms: the Bar and the Kitchen.

Both make things at a mixing station into a stock, sell those and their basics from a menu, serve crew
orders from the stock, and pass ingredients to each other through the service window.
"""

from dataclasses import dataclass
from typing import Callable

from space_online.game.helper_methods.credits import charge
from space_online.game.helper_methods.errands import duty_by_id, finish_duty, open_duties
from space_online.game.helper_methods.mixing import add_to_stock, match_recipe, take_from_stock
from space_online.game.helper_methods.ui_panels import register_configured
from space_online.game.helper_methods.wording import with_article
from space_online.game.objects.items import ALL_ITEMS, add_to_inventory, get_item_definition, item_name
from space_online.game.special_rooms.service_window import SIDES
from space_online.game.special_rooms.shared import (
    SpecialRoomBase,
    button,
    npc_contact_widgets,
    room_action,
)


@dataclass(frozen=True)
class ServiceCounter:
    job: str
    room: str
    place: str
    noun: str
    menu_panel: str
    menu_title: str
    stock_key: str
    basics: tuple  # the item ids that are always on the menu
    made: tuple  # the item ids that are on the menu while in stock
    categories: Callable  # (basics, made items in stock) -> {category: item ids}
    make_verb: str
    pour: str
    poured: str
    order_label: str
    make_label: str
    serve_label: str
    window_gives: list  # the ids of the ingredients this counter can pass through the service window
    window_wants: tuple  # the ids of what its crew member asks the other side of the window for


def _menu_categories(counter, player_data):
    stock = player_data[counter.stock_key]
    in_stock = [item_id for item_id, qty in stock.items() if qty > 0 and item_id in counter.made]
    return counter.categories(list(counter.basics), in_stock)


def _menu_category(counter, game, state):
    categories = _menu_categories(counter, game.player_data)
    return state.get("category", next(iter(categories))), categories


def _menu_items(counter, game, state):
    category, categories = _menu_category(counter, game, state)
    return categories.get(category, [])


def _on_the_house(counter, player_data):
    """Whoever holds the counter's job eats and drinks free at it."""
    return player_data["job"] == counter.job


def _menu_context(counter, game, state):
    stock = game.player_data[counter.stock_key]
    category, categories = _menu_category(counter, game, state)
    items = categories.get(category, [])
    free = _on_the_house(counter, game.player_data)
    rows = []
    for item_id in items:
        price = "free" if free else f"{ALL_ITEMS[item_id]['attributes']['price']} credits"
        quantity = f" (Qty: {stock.get(item_id, 0)})" if item_id in counter.made else ""
        rows.append({"id": item_id, "label": f"{item_name(item_id)}{quantity} - {price}"})

    selected = state.get("selected")
    if selected not in items:
        selected = None
    return {
        "labels": counter,
        "credits": game.player_data["credits"],
        "categories": list(categories),
        "category": category,
        "rows": rows,
        "selected": selected,
        "description": (ALL_ITEMS[selected]["description"] if selected
                        else f"Select a {counter.noun} to see its description"),
    }


def _menu_pick_category(counter, game, state, args):
    if args["name"] in _menu_categories(counter, game.player_data):
        state["category"] = args["name"]
        state.pop("selected", None)


def _menu_select(counter, game, state, args):
    if args["id"] in _menu_items(counter, game, state):
        state["selected"] = args["id"]


def _menu_order(counter, game, state, args):
    player_data = game.player_data
    item_id = state.get("selected")
    if item_id not in _menu_items(counter, game, state):
        game.alert("Selection Needed", f"Please select a {counter.noun} first")
        return

    name = item_name(item_id)
    price = 0 if _on_the_house(counter, player_data) else ALL_ITEMS[item_id]["attributes"]["price"]
    if not charge(game, price, name, "order"):
        return

    if item_id in counter.made:
        stock = player_data[counter.stock_key]
        take_from_stock(stock, item_id)
        if item_id not in stock:
            state.pop("selected", None)

    add_to_inventory(player_data, get_item_definition(item_id))

    if not price:
        game.alert("Order Successful", f"You {counter.pour} yourself {with_article(name)} on the house. "
                                       f"It has been added to your inventory.",
                   note=f"{counter.poured} {with_article(name)} on the house. Added to inventory.")
        return
    game.alert(
        "Order Successful",
        f"You've ordered {with_article(name)} for {price} credits. It has been added to your inventory.",
        note=f"Purchased {name} at the {counter.place} for {price} credits. Added to inventory.",
    )


def make_for_stock(counter, made, where, botched, advice):
    """The mix function for counter's station: ingredients that match a recipe in counter.made go into its stock as
    that. made is the past verb ("cooked") and where the place for the note ("in the kitchen"). Ingredients that
    match nothing get botched and then advice(ingredients)."""
    def make(game, ingredients):
        item_id = match_recipe(counter.made, ingredients)
        if not item_id:
            return {"text": f"{botched} {advice(ingredients)}", "tone": "bad"}
        quantity = add_to_stock(game.player_data[counter.stock_key], item_id)
        name = item_name(item_id)
        game.add_note(f"Successfully {made} {with_article(name)} {where}.")
        return {
            "text": f"Success! You've {made} {with_article(name)}.\n{ALL_ITEMS[item_id]['description']}\n"
                    f"(Qty: {quantity})",
            "tone": "ok",
        }
    return make


MENU_ACTIONS = {"category": _menu_pick_category, "select": _menu_select, "order": _menu_order}


def register_service_menu(counter):
    SIDES[counter.place] = counter
    return register_configured(counter, counter.menu_panel, counter.menu_title, "service_menu", _menu_context,
                               MENU_ACTIONS, close_label="Close Menu")


def _orders(counter, player_data):
    """The crew orders waiting to be served at this counter."""
    return open_duties(player_data, ("serve",), counter.room)


class ServiceRoom(SpecialRoomBase):
    COUNTER = None
    STATION = None
    STATION_MODE = "service_station"

    def __init_subclass__(cls):
        super().__init_subclass__()
        cls.DOOR_KEY = cls.COUNTER.room
        cls.CONTACT_POSTS = {cls.COUNTER.job: cls.COUNTER.room}

    def extra_options(self):
        return []

    def station_extras(self):
        return []

    def room_options(self):
        counter = self.COUNTER
        widgets = npc_contact_widgets(
            self.game,
            counter.job,
            self.DOOR_KEY,
            talk_label=counter.order_label,
            talk_action="show_menu",
            absent_flavor=f"The {counter.job.lower()} is away from the {counter.place}.",
        )
        return widgets + self.extra_options()

    def station_buttons(self, mode):
        widgets = [
            button(self.COUNTER.make_label, "room.show_mixer"),
            button("View Recipes", "room.show_recipes"),
            button(self.COUNTER.serve_label, "room.show_menu"),
            button("Service Window", "room.show_window"),
            *self.station_extras(),
        ]
        return widgets + [button(f"Serve {item_name(order['item'])} to {order['patron']}", "room.serve_order",
                                 duty_id=order["id"]) for order in _orders(self.COUNTER, self.player_data)]

    @room_action(station=STATION_MODE, npc=lambda room: room.COUNTER.job)
    def show_menu(self):
        """Order from the menu (the counter's NPC present) or serve from it (at the station)."""
        self.game.open_panel(self.COUNTER.menu_panel)

    @room_action(station=STATION_MODE)
    def show_mixer(self):
        self.game.open_panel(self.STATION.panel)

    @room_action(station=STATION_MODE)
    def show_recipes(self):
        self.game.open_panel(self.STATION.book)

    @room_action(station=STATION_MODE)
    def show_window(self):
        self.game.open_panel("service_window", side=self.COUNTER.place, mode="pass")

    @room_action(station=STATION_MODE)
    def serve_order(self, duty_id):
        """Serve a crew order from the stock, for the item's price."""
        counter = self.COUNTER
        order = duty_by_id(self.player_data, duty_id)
        if order not in _orders(counter, self.player_data):
            return
        item_id, patron, reward = order["item"], order["patron"], order["reward"]
        name = item_name(item_id)
        stock = self.player_data[counter.stock_key]
        if stock.get(item_id, 0) <= 0:
            self.game.alert("Not in Stock", f"There's no {name} ready. {counter.make_verb} one first.")
            return
        take_from_stock(stock, item_id)
        finish_duty(self.game, order, f"Served {with_article(name)} to {patron} for {reward} credits.",
                    f"You serve {patron} {with_article(name)}. They pay you {reward} credits.", reward)
