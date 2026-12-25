"""The service window panel: each side passes its own ingredients through for the other side's station to use."""

from space_online.game.helper_methods.mixing import add_to_stock, take_from_stock
from space_online.game.helper_methods.npc_movement import able_holder
from space_online.game.helper_methods.ui_panels import (
    current_feedback,
    kept_number,
    panel_action,
    register_panel,
    set_feedback,
    typed_int,
)
from space_online.game.helper_methods.window_stock import other_side
from space_online.game.objects.items import item_name, named

MAX_WINDOW_PASS = 10
WINDOW_MODES = (("pass", "Pass Through"), ("ask", "Ask For"))

# {side: its ServiceCounter}, filled by register_service_menu.
SIDES = {}


def window_partner(game, side):
    """The crew member who works the other side of the window from side, wherever they are, or None when nobody
    holds that post or they can't work."""
    return able_holder(game.station_crew, SIDES[other_side(side)].job)


def _giving_side(state):
    """The side whose ingredients the panel lists: the player's to pass, the other one's to ask for."""
    side = state["side"]
    return SIDES[side if state["mode"] == "pass" else other_side(side)]


def _stock_rows(stock):
    """[(name, count)] of a window stock, in name order."""
    return sorted((item_name(item_id), count) for item_id, count in stock.items())


@register_panel("service_window", "Service Window")
def service_window_panel(game, state):
    side = state["side"]
    there = other_side(side)
    window = game.player_data["service_window"]
    giving = _giving_side(state)
    selected = state.get("selected")
    return {
        "here": SIDES[side],
        "there": SIDES[there],
        "modes": WINDOW_MODES,
        "mode": state["mode"],
        "ingredients": named(giving.window_gives),
        "selected": selected if selected in giving.window_gives else None,
        "waiting": _stock_rows(window["stock"][side]),
        "sent": _stock_rows(window["stock"][there]),
        "requests": _stock_rows(window["requests"][there]),
        "max": MAX_WINDOW_PASS,
        "amount": state.get("amount") or 1,
        "feedback": current_feedback(state),
    }


@panel_action("service_window", "mode")
def window_mode(game, state, args):
    state["amount"] = kept_number(args, "amount")
    if args["name"] in dict(WINDOW_MODES):
        state["mode"] = args["name"]
        state.pop("selected", None)


@panel_action("service_window", "select")
def window_select(game, state, args):
    state["amount"] = kept_number(args, "amount")
    if args["id"] in _giving_side(state).window_gives:
        state["selected"] = args["id"]


def _pass_through(game, side, item_id, amount):
    """Put amount of an ingredient on the window. The other side's crew member takes what they asked for first."""
    there = other_side(side)
    window = game.player_data["service_window"]
    requests = window["requests"][there]
    taken = min(amount, requests.get(item_id, 0))
    if taken:
        take_from_stock(requests, item_id, taken)
    if amount > taken:
        add_to_stock(window["stock"][there], item_id, amount - taken)

    name = item_name(item_id)
    job = SIDES[there].job
    game.add_note(f"Passed {amount} {name} through the service window to the {SIDES[there].place}.")
    if taken:
        return f"You pass {amount} {name} through the window. The {job} takes {taken}."
    return f"You put {amount} {name} on the window for the {SIDES[there].place}."


def _hand_over(game, side, item_id, amount):
    """The other side's crew member puts amount of an ingredient on the window for side. Returns the line saying
    so."""
    job = SIDES[other_side(side)].job
    add_to_stock(game.player_data["service_window"]["stock"][side], item_id, amount)
    name = item_name(item_id)
    game.add_note(f"The {job} passed {amount} {name} through the service window.")
    return f"The {job} passes {amount} {name} through the window."


def _ask_for(game, side, item_id, amount):
    """Have the other side's crew member pass amount of an ingredient through. While they can't work, the request
    waits for them."""
    if window_partner(game, side) is not None:
        return _hand_over(game, side, item_id, amount)
    job = SIDES[other_side(side)].job
    add_to_stock(game.player_data["service_window"]["requests"][side], item_id, amount)
    name = item_name(item_id)
    game.add_note(f"Asked the {job} for {amount} {name} at the service window.")
    return f"The {job} can't pass you {name} right now. It will come through the window when they can."


def tick_service_window(game):
    """Each side's crew member passes through what the other side asked for once they can work. What is asked of
    the player's own job waits for the player."""
    for side, asked in game.player_data["service_window"]["requests"].items():
        if asked and SIDES[other_side(side)].job != game.player_data["job"] and window_partner(game, side):
            for item_id, amount in asked.items():
                game.alert("Service Window", _hand_over(game, side, item_id, amount))
            asked.clear()


@panel_action("service_window")
def confirm(game, state, args):
    state["amount"] = kept_number(args, "amount")
    item_id = state.get("selected")
    if item_id not in _giving_side(state).window_gives:
        game.alert("Service Window", "Select an ingredient first.")
        return
    amount = typed_int(args, "amount") or 0
    if not 1 <= amount <= MAX_WINDOW_PASS:
        game.alert("Service Window", f"Enter an amount from 1 to {MAX_WINDOW_PASS}.")
        return

    act = _pass_through if state["mode"] == "pass" else _ask_for
    del state["amount"]
    set_feedback(state, act(game, state["side"], item_id, amount))
