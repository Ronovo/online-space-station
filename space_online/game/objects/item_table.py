"""How the item tables are written: one item() per entry, gathered into a table by id.

Attributes more than one station reads:
    shelves       {mixing station panel: shelf group} for each station that keeps the item on its shelf
    ingredients   [item id] of what the item is mixed, cooked or brewed from
    section       the heading of its station's recipe book the item is listed under
    reagent_type  the id of the chemical the item goes into the Chemistry beaker as
    price         what the counter that sells the item charges for it
"""


def item(item_id, name, description, category, actions, plural=False, **attributes):
    """An item definition. plural is for a name that takes 'some' in place of 'a': some wirecutters."""
    entry = {"id": item_id, "name": name, "description": description, "category": category,
             "attributes": attributes, "actions": actions}
    if plural:
        entry["plural"] = True
    return entry


def remedy(item_id, name, description, heals, **attributes):
    """A remedy, which Use treats with: heals is {"limbs" | a damage type | "alcohol": amount}."""
    return item(item_id, name, description, "Healing", ["use", "drop"], heals=heals, **attributes)


def food(item_id, name, description, **attributes):
    return item(item_id, name, description, "Food", ["eat", "drop"], **attributes)


def ingredient(item_id, name, description, shelves, **attributes):
    """Something a mixing station keeps on its shelf to make things with."""
    return item(item_id, name, description, "Ingredient", ["drop"], shelves=shelves, **attributes)


def by_id(*entries):
    return {entry["id"]: entry for entry in entries}
