"""What items do: the inventory, hands and item menu panels, and where an item's actions are registered."""

from space_online.game.helper_methods import gas_mix
from space_online.game.helper_methods.health_bands import LIMBS, change_limb, limb_label, reduce_damage
from space_online.game.helper_methods.needs import DEFAULT_FEEDS, DEFAULT_QUENCHES, satisfy
from space_online.game.helper_methods.ui_panels import panel_action, register_panel
from space_online.game.helper_methods.wording import with_article
from space_online.game.objects.gases import GAS_TANK, STATION_AIR
from space_online.game.objects.items import (
    BOMB_ID,
    GAS_ANALYZER_ID,
    GAS_TANK_ID,
    HAND_SIDES,
    PDA_ID,
    add_to_inventory,
    heals_of,
    held_items,
    holding,
    is_lit,
    item_at,
    item_rows,
    remove_one_from_inventory,
    stack_into,
    tank_gauge,
    tank_readout,
)

NO_SCANNER = "Your PDA has no scanner for this."


def _selected_item(game, state):
    return item_at(game, state.get("selected"), state.get("selected_id"))


def select_item(game, state, args, predicate=None):
    index = int(args["index"])
    item = item_at(game, index)
    if item is not None and (predicate is None or predicate(item)):
        state["selected"] = index
        state["selected_id"] = item["id"]


def _always(item):
    return True


class Registry(dict):
    """{key: (fn, offered)}, filled by using it as a decorator: @registry(key) files the function it decorates. With
    offered=fn(item), that function is only found for the items it is on offer for."""

    def __call__(self, key, offered=_always):
        def decorator(fn):
            self[key] = (fn, offered)
            return fn
        return decorator

    def find(self, key, item):
        """The function filed under key, or None when there is none or it is not on offer for item."""
        fn, offered = self.get(key, (None, _always))
        return fn if offered(item) else None


# job -> fn(item) -> the line the job's PDA reads off an inventory item.
item_scanner = Registry()
# item id -> fn(item) -> the sentence examining that item adds to its description.
examine_detail = Registry()
# action name -> fn(game, state, item) for what an item does from its inventory menu.
item_action = Registry()
# item id -> fn(game, state, item) for what Use does with that item.
item_use = Registry()
# action name -> fn(game, side, item) for what an item does from the hand that holds it.
held_action = Registry()


@examine_detail(GAS_TANK_ID)
def _tank_gauge(item):
    return f"Its gauge reads {tank_gauge(item['attributes']['contents'])}."


def _other_actions(item):
    """The registered actions an item's menu offers now."""
    return [name for name in item.get("actions", []) if item_action.find(name, item)]


def _action_rows(actions):
    """The name and button label of each action."""
    return [{"name": action, "label": action.replace("_", " ").title()} for action in actions]


def _is_equippable(item):
    return "equip" in item.get("actions", [])


def _held_actions(item):
    """The actions a held item offers now."""
    return [name for name in item.get("held_actions", []) if held_action.find(name, item)]


def _hand_rows(player_data, with_actions=False):
    hands = player_data["hands"]
    rows = []
    for side, label in HAND_SIDES:
        held = hands[side]
        row = {
            "side": side,
            "label": label,
            "held": (f"{held['name']} (lit)" if is_lit(held) else held["name"]) if held else None,
        }
        if with_actions:
            row["actions"] = _action_rows(_held_actions(held)) if held else []
        rows.append(row)
    return rows


def _unequip(game, side):
    """Return a held item from hand back into inventory. Something lit stays in the hand."""
    hands = game.player_data["hands"]
    item = hands[side]
    if item is None:
        return
    if is_lit(item):
        game.alert(item["name"], item["lit_warning"])
        return
    add_to_inventory(game.player_data, item)
    hands[side] = None
    game.add_note(f"Unequipped the {item['name']} from your {side} hand.")


def _equip_to_hand(game, index, item_id, side):
    """Move one inventory unit into the given hand slot. Returns True on success."""
    hands = game.player_data["hands"]
    if hands[side] is not None:
        game.alert(
            "Hand Occupied",
            f"Your {side} hand is already holding something. Unequip it first.",
        )
        return False

    if item_at(game, index, item_id) is None:
        game.alert("Error", "Invalid item index for equip.", kind="error")
        return False

    removed = remove_one_from_inventory(game.player_data, index)
    removed.pop("quantity", None)
    hands[side] = removed
    game.add_note(f"Equipped the {removed['name']} to your {side} hand.")
    return True


@register_panel("inventory", "Inventory")
def inventory_panel(game, state):
    selected = _selected_item(game, state)
    return {
        "hands": _hand_rows(game.player_data, with_actions=True),
        "item_rows": item_rows(game),
        "selected": state.get("selected") if selected else None,
        "can_examine": selected is not None,
        "can_act": selected is not None and bool(_other_actions(selected)),
        "can_scan": selected is not None and holding(game.player_data, PDA_ID),
    }


@panel_action("inventory")
def select(game, state, args):
    select_item(game, state, args)


@panel_action("inventory")
def examine(game, state, args):
    item = _selected_item(game, state)
    if item is None:
        game.alert("Error", "Could not identify the selected item.", kind="error")
        return
    item_name = item["name"]
    text = item["description"]
    detail = examine_detail.find(item["id"], item)
    if detail:
        text += f" {detail(item)}"
    game.alert(f"Examine: {item_name}", text, note=f"Examined the {item_name}.")


@panel_action("inventory")
def scan(game, state, args):
    """Read the selected item with the PDA in the player's hand. What it reads depends on their job."""
    item = _selected_item(game, state)
    if item is None or not holding(game.player_data, PDA_ID):
        return
    scanner = item_scanner.find(game.player_data["job"], item)
    game.alert(f"PDA Scan: {item['name']}", scanner(item) if scanner else NO_SCANNER)


@panel_action("inventory", "held_action")
def do_held_action(game, state, args):
    """Run one of the actions the item held in a hand offers."""
    item = game.player_data["hands"][args["side"]]
    name = args["name"]
    if item is None or name not in _held_actions(item):
        return
    held_action.find(name, item)(game, args["side"], item)


@panel_action("inventory")
def actions(game, state, args):
    item = _selected_item(game, state)
    if item is None:
        game.alert("Error", "Cannot perform actions on this item.", kind="error")
        return
    if not _other_actions(item):
        game.alert("No Actions", f"No special actions available for {item['name']}.")
        return
    game.open_panel("item_actions", index=state["selected"], item_id=item["id"])


@register_panel("item_actions", "Actions", close_label=None)
def item_actions_panel(game, state):
    item = item_at(game, state["index"], state["item_id"])
    if item is None:
        return None
    return {
        "title": f"Actions: {item['name']}",
        "actions": _action_rows(_other_actions(item)),
    }


@panel_action("item_actions", "item_action")
def do_item_action(game, state, args):
    item = item_at(game, state["index"], state["item_id"])
    name = args["name"]
    if item is None or name not in _other_actions(item):
        return
    item_action.find(name, item)(game, state, item)


@item_action("read")
def _read_item(game, state, item):
    game.add_note(f"Read the {item['name']}.")
    game.open_panel("read_item", index=state["index"], item_id=state["item_id"])


@item_action("drop")
def _drop_item(game, state, item):
    """Put one of the item down where the player is standing. It stays there until it is picked up."""
    dropped = remove_one_from_inventory(game.player_data, state["index"])
    stack_into(game.floor_here(), dropped)
    game.close_panel("item_actions")
    game.alert("Drop", f"You put the {item['name']} down. It will stay here.", note=f"Dropped the {item['name']}.")


@item_action("drink")
def _drink_item(game, state, item):
    item_name = item["name"]
    attributes = item["attributes"]
    alcohol_content = attributes["alcohol_content"]

    remove_one_from_inventory(game.player_data, state["index"])
    game.close_panel("item_actions")
    thirst = satisfy(game.player_data, "thirst", attributes.get("quenches", DEFAULT_QUENCHES))

    if alcohol_content:
        game.player_data["alcohol_percent"] += alcohol_content
        alc = game.player_data["alcohol_percent"]
        game.alert("Drink", f"You finish the {item_name}.\nThirst: {thirst:.0f}%\nAlcohol: {alc:.1f}%",
                   note=f"Drank the {item_name}. Alcohol is now {alc:.1f}%.")
    else:
        game.alert("Drink", f"You finish the {item_name}.\nThirst: {thirst:.0f}%", note=f"Drank the {item_name}.")


@item_action("eat")
def _eat_item(game, state, item):
    item_name = item["name"]
    remove_one_from_inventory(game.player_data, state["index"])
    game.close_panel("item_actions")
    hunger = satisfy(game.player_data, "hunger", item["attributes"].get("feeds", DEFAULT_FEEDS))
    mended = _apply_heals(game.player_data, heals_of(item) or {})
    game.alert("Eat", "\n".join([f"You eat the {item_name}.", f"Hunger: {hunger:.0f}%", *mended]),
               note=f"Ate the {item_name}.")


def _use_of(item):
    """fn(game, state, item) for what Use does with an item, or None when it has no use."""
    if heals_of(item):
        return _use_remedy
    return item_use.find(item["id"], item)


@item_action("use", offered=_use_of)
def _use_item(game, state, item):
    _use_of(item)(game, state, item)


def _apply_heals(player_data, heals):
    """Treat what a remedy's heals cover and return a 'before → after' line for each thing it changed."""
    lines = []
    for target, amount in heals.items():
        if target == "limbs":
            for limb in LIMBS:
                if player_data["limbs"][limb] < 100:
                    before, after = change_limb(player_data, limb, amount)
                    lines.append(f"{limb_label(limb)}: {before}% → {after}%")
        elif target == "alcohol":
            before = player_data["alcohol_percent"]
            if before > 0:
                player_data["alcohol_percent"] = max(0, before - amount)
                lines.append(f"Alcohol: {before:.1f}% → {player_data['alcohol_percent']:.1f}%")
        elif player_data["damage"][target] > 0:
            before, after = reduce_damage(player_data, target, amount)
            lines.append(f"{target.title()}: {before}% → {after}%")
    return lines


def _use_remedy(game, state, item):
    """Treat whatever the remedy heals; it is only used up when it treated something."""
    name = item["name"]
    lines = _apply_heals(game.player_data, heals_of(item))
    if not lines:
        game.alert(name, f"You have nothing for the {name.lower()} to treat. It is not needed.")
        return
    remove_one_from_inventory(game.player_data, state["index"])
    game.close_panel("item_actions")
    game.alert(name, f"You use the {name.lower()}:\n\n" + "\n".join(lines), note=f"Used {with_article(name.lower())}.")


@item_use(GAS_ANALYZER_ID)
def _use_analyzer(game, state, item):
    """Read the station's air, every Gas Tank the player carries or holds, and each tank on a bomb they carry into the
    log."""
    carried = game.player_data["inventory"] + held_items(game.player_data)
    lines = [f"The air here: {gas_mix.readout(game.player_data['atmos']['air'], STATION_AIR['volume'])}"]
    lines += [f"Gas Tank: {tank_readout(tank)}" for tank in carried if tank["id"] == GAS_TANK_ID]
    lines += [f"Bomb tank {side}: {gas_mix.readout(mix, GAS_TANK['volume'])}"
              for bomb in carried if bomb["id"] == BOMB_ID
              for side, mix in enumerate(bomb["attributes"]["contents"], 1)]
    game.close_panel("item_actions")
    game.alert("Gas Analyzer", "\n".join(lines), note="Read the gas analyzer: " + " ".join(lines))


@item_action("equip")
def _equip_item(game, state, item):
    game.open_panel("equip_hand", index=state["index"], item_id=state["item_id"])


def _set_valve(open_valve):
    def handler(game, state, item):
        item["attributes"]["valve_open"] = open_valve
        game.close_panel("item_actions")
        game.alert("Gas Tank", "You open the tank's valve. Hold it in a hand to breathe from it." if open_valve
                   else "You close the tank's valve.")
    return handler


item_action("open_valve", offered=lambda tank: not tank["attributes"]["valve_open"])(_set_valve(True))
item_action("close_valve", offered=lambda tank: tank["attributes"]["valve_open"])(_set_valve(False))


@register_panel("read_item", "Reading")
def read_item_panel(game, state):
    item = item_at(game, state["index"], state["item_id"])
    if item is None:
        return None
    item_name = item["name"]
    return {
        "title": f"Reading: {item_name}",
        "name": item_name,
        "content": item["attributes"]["content"],
        "is_map": item["id"] == "station_map",
    }


@register_panel("equip_hand", "Equip", close_label=None)
def equip_hand_panel(game, state):
    item = item_at(game, state["index"], state["item_id"])
    if item is None:
        return None
    item_name = item["name"]
    return {"title": f"Equip: {item_name}", "item_name": item_name, "sides": HAND_SIDES}


@panel_action("equip_hand")
def choose(game, state, args):
    game.close_panel("equip_hand")
    if _equip_to_hand(game, state["index"], state["item_id"], args["side"]):
        game.close_panel("item_actions")


@register_panel("hands", "Hands")
def hands_panel(game, state):
    selected = _selected_item(game, state)
    rows = _hand_rows(game.player_data)
    for row in rows:
        row["can_equip"] = row["held"] is None and selected is not None
    return {
        "hands": rows,
        "item_rows": item_rows(game, _is_equippable),
        "selected": state.get("selected") if selected else None,
    }


@panel_action("hands", "select")
def hands_select(game, state, args):
    select_item(game, state, args, predicate=_is_equippable)


@panel_action("hands", "equip")
def hands_equip(game, state, args):
    item = _selected_item(game, state)
    if item is None or not _is_equippable(item):
        return
    if _equip_to_hand(game, state["selected"], state["selected_id"], args["side"]):
        state.pop("selected", None)
        state.pop("selected_id", None)


@panel_action("inventory")
@panel_action("hands")
def unequip(game, state, args):
    _unequip(game, args["side"])
