"""The Basic Tools set: pulling its tools out and putting them back."""

import copy
import uuid

from space_online.game.helper_methods.item_actions import item_use, select_item
from space_online.game.helper_methods.ui_panels import panel_action, register_panel
from space_online.game.objects.items import (
    BASIC_TOOLKIT_TOOL_IDS,
    add_to_inventory,
    format_inventory_label,
    item_at,
    item_by_uid,
    remove_one_from_inventory,
    select_row,
)


@item_use("basic_tools")
def _open_toolkit(game, state, item):
    uid = item.setdefault("uid", uuid.uuid4().hex)
    game.close_panel("item_actions")
    game.open_panel("basic_tools", uid=uid)


def _selected_tool(state, contents):
    """The index of the tool picked in the set, or None."""
    selected = state.get("selected")
    return selected if selected is not None and 0 <= selected < len(contents) else None


@register_panel("basic_tools", "Basic Tools")
def basic_tools_panel(game, state):
    toolkit = item_by_uid(game, state["uid"])
    if toolkit is None:
        return None
    contents = toolkit["attributes"]["contents"]
    return {
        "contents": [{"id": tool["id"], "name": tool["name"]} for tool in contents],
        "selected": _selected_tool(state, contents),
    }


@panel_action("basic_tools", "select")
def select_tool(game, state, args):
    toolkit = item_by_uid(game, state["uid"])
    if toolkit is not None:
        select_row(toolkit["attributes"]["contents"], state, args)


@panel_action("basic_tools")
def pull_out(game, state, args):
    toolkit = item_by_uid(game, state["uid"])
    if toolkit is None:
        return
    contents = toolkit["attributes"]["contents"]
    if not contents:
        game.alert("Basic Tools", "The set is empty.")
        return
    idx = _selected_tool(state, contents)
    if idx is None:
        game.alert("Basic Tools", "Select a tool to pull out.")
        return
    tool = contents.pop(idx)
    state.pop("selected", None)
    add_to_inventory(game.player_data, tool)
    game.add_note(f"Pulled the {tool['name']} out of the Basic Tools set.")


def _put_back_candidates(game, contents):
    """Inventory (index, item) tools that fit an empty slot in the set."""
    present_ids = {tool["id"] for tool in contents}
    return [
        (inv_idx, inv_item)
        for inv_idx, inv_item in enumerate(game.player_data["inventory"])
        if inv_item["id"] in BASIC_TOOLKIT_TOOL_IDS
        and inv_item["id"] not in present_ids
    ]


@panel_action("basic_tools")
def put_back(game, state, args):
    toolkit = item_by_uid(game, state["uid"])
    if toolkit is None:
        return
    if not _put_back_candidates(game, toolkit["attributes"]["contents"]):
        game.alert(
            "Put Back",
            "No matching tools in your inventory to put back\n"
            "(or those slots are already filled).",
        )
        return
    game.open_panel("put_back_tools", uid=state["uid"])


@register_panel("put_back_tools", "Put Back Tool", close_label=None)
def put_back_tools_panel(game, state):
    toolkit = item_by_uid(game, state["uid"])
    if toolkit is None:
        return None
    candidates = _put_back_candidates(game, toolkit["attributes"]["contents"])
    return {
        "tools": [{"index": idx, "label": format_inventory_label(item)} for idx, item in candidates],
        "selected": state.get("selected"),
    }


@panel_action("put_back_tools", "select")
def put_back_select(game, state, args):
    select_item(game, state, args)


@panel_action("put_back_tools")
def confirm(game, state, args):
    toolkit = item_by_uid(game, state["uid"])
    if toolkit is None:
        return
    contents = toolkit["attributes"]["contents"]
    if state.get("selected") is None:
        game.alert("Put Back", "Select a tool first.")
        return

    inv_idx, item_id = state["selected"], state.get("selected_id")
    candidate_indices = {idx for idx, _ in _put_back_candidates(game, contents)}
    if inv_idx not in candidate_indices or item_at(game, inv_idx, item_id) is None:
        game.alert("Error", "Inventory changed. Try again.", kind="error")
        game.close_panel("put_back_tools")
        return

    removed = remove_one_from_inventory(game.player_data, inv_idx)
    tool_entry = copy.deepcopy(removed)
    tool_entry.pop("quantity", None)
    contents.append(tool_entry)
    game.add_note(f"Put the {tool_entry['name']} back into the Basic Tools set.")
    game.close_panel("put_back_tools")
