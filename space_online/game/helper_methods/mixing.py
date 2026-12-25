"""Mixing stations and their recipe books.

A mixing station puts ingredients in a container and mixes them: the bar's drink mixer, the kitchen stove, the
chemistry dispenser and the shuttle's coffee machine are each one. A recipe book lists what a station can make.
Ingredients and recipes are item ids: a recipe is an item with "ingredients".
"""

from dataclasses import dataclass
from typing import Callable, NamedTuple, Optional

from space_online.game.helper_methods.ui_panels import register_configured
from space_online.game.objects.items import ALL_ITEMS, item_name, named, shelf_group

MAX_QUERY_CHARS = 100


class Supply(NamedTuple):
    """Ingredients a station only has a counted number of, on top of its own shelf. A station can draw on several."""
    key: str
    heading: str
    counts: Callable  # game -> {item id: count}
    take: Callable  # (game, item id) uses one up


@dataclass(frozen=True)
class MixingStation:
    panel: str
    title: str
    name: str
    container: str
    container_label: str
    mix_label: str
    idle_text: str
    capacity: int
    shelf: dict  # {category key: (heading, item ids)}, with an "All" category
    mix: Callable  # (game, ingredients) -> {"text", "tone"}
    supplies: tuple  # of Supply
    book: str


def stocked_shelf(station, heading, groups=()):
    """The shelf of the mixing station whose panel is station: every item the item table shelves there, under "All"
    with heading and under each (group, heading) of groups."""
    stocked = {item_id: group for item_id in ALL_ITEMS if (group := shelf_group(item_id, station))}
    return {"All": (heading, list(stocked)),
            **{group: (title, [item_id for item_id, on in stocked.items() if on == group])
               for group, title in groups}}


def match_recipe(recipes, ingredients):
    """The id of the recipe among recipes that is made from exactly these ingredients, or None."""
    wanted = sorted(ingredients)
    return next((item_id for item_id in recipes
                 if wanted == sorted(ALL_ITEMS[item_id]["attributes"]["ingredients"])), None)


def in_section(recipes, section):
    """The ids among recipes that their book lists under section, in name order."""
    return sorted((item_id for item_id in recipes if ALL_ITEMS[item_id]["attributes"]["section"] == section),
                  key=item_name)


def add_to_stock(stock, item_id, count=1):
    """Put count more of an item in a stock. Returns the new quantity."""
    stock[item_id] = stock.get(item_id, 0) + count
    return stock[item_id]


def take_from_stock(stock, item_id, count=1):
    """Take count of an item out of a stock, dropping the entry when it runs out."""
    stock[item_id] -= count
    if stock[item_id] <= 0:
        del stock[item_id]


def _supply_counts(station, game):
    """{item id: count} of everything the station's supplies hold."""
    counts = {}
    for supply in station.supplies:
        for item_id, count in supply.counts(game).items():
            counts[item_id] = counts.get(item_id, 0) + count
    return counts


def _categories(station, game):
    categories = dict(station.shelf)
    heading, shelved = categories["All"]
    categories["All"] = (heading, sorted(set(shelved) | set(_supply_counts(station, game))))
    for supply in station.supplies:
        categories[supply.key] = (supply.heading, sorted(supply.counts(game)))
    return categories


def _category(station, game, state):
    return state.get("category", "All"), _categories(station, game)


def _supplied(station, game):
    """{item id: count} of the ingredients that only come from a supply."""
    shelved = station.shelf["All"][1]
    return {item_id: count for item_id, count in _supply_counts(station, game).items() if item_id not in shelved}


def _take_supplied(station, game, item_id):
    """Use up one of an ingredient from the first supply that still has some."""
    supply = next(supply for supply in station.supplies if supply.counts(game).get(item_id, 0) > 0)
    supply.take(game, item_id)


def _context(station, game, state):
    key, categories = _category(station, game, state)
    heading, items = categories[key]
    glass = state.get("glass", [])
    return {
        "labels": station,
        "categories": list(categories),
        "category": key,
        "heading": f"--- {heading} ---",
        "ingredients": named(items),
        "counts": {item_id: count - glass.count(item_id) for item_id, count in _supplied(station, game).items()},
        "selected_ingredient": state.get("selected_ingredient"),
        "glass": [{"id": item_id, "name": item_name(item_id)} for item_id in glass],
        "selected_glass": state.get("selected_glass"),
        "result": state.get("result"),
    }


def category(station, game, state, args):
    if args["name"] in _categories(station, game):
        state["category"] = args["name"]
        state.pop("selected_ingredient", None)


def select_ingredient(station, game, state, args):
    if args["id"] in _categories(station, game)["All"][1]:
        state["selected_ingredient"] = args["id"]


def add_ingredient(station, game, state, args):
    key, categories = _category(station, game, state)
    ingredient = state.get("selected_ingredient")
    glass = state.setdefault("glass", [])
    supplied = _supplied(station, game)
    if len(glass) >= station.capacity:
        game.alert(station.name, f"The {station.container} is full.", kind="warning")
    elif ingredient in supplied and glass.count(ingredient) >= supplied[ingredient]:
        game.alert(station.name, f"There is no more {item_name(ingredient)} to add.", kind="warning")
    elif ingredient in categories[key][1]:
        glass.append(ingredient)


def select_glass(station, game, state, args):
    """Pick a row of the glass by its index. A click that names the ingredient its row showed picks nothing once
    another one lies there."""
    index = int(args["index"])
    glass = state.get("glass", [])
    if 0 <= index < len(glass) and args.get("id") in (None, glass[index]):
        state["selected_glass"] = index


def remove_ingredient(station, game, state, args):
    glass = state.setdefault("glass", [])
    index = state.pop("selected_glass", None)
    if index is not None and 0 <= index < len(glass):
        glass.pop(index)


def clear_glass(station, game, state, args):
    state["glass"] = []
    state.pop("selected_glass", None)


def mix(station, game, state, args):
    ingredients = state.get("glass", [])
    if not ingredients:
        state["result"] = {"text": "You need to add ingredients first!", "tone": None}
        return

    supplied = _supplied(station, game)
    gone = sorted({item_name(item_id) for item_id in ingredients
                   if item_id in supplied and ingredients.count(item_id) > supplied[item_id]})
    if gone:
        state["result"] = {"text": f"There isn't enough {', '.join(gone)} left for that.", "tone": "warn"}
        return
    for ingredient in ingredients:
        if ingredient in supplied:
            _take_supplied(station, game, ingredient)
    state["result"] = station.mix(game, ingredients)
    state["glass"] = []
    state.pop("selected_glass", None)


def recipes(station, game, state, args):
    game.open_panel(station.book)


MIXING_ACTIONS = {action.__name__: action for action in (
    category, select_ingredient, add_ingredient, select_glass, remove_ingredient, clear_glass, mix, recipes)}


def register_mixing_station(station):
    return register_configured(station, station.panel, station.title, "mixer", _context, MIXING_ACTIONS)


@dataclass(frozen=True)
class RecipeBook:
    panel: str
    title: str
    recipes: tuple  # the item ids of what the station makes
    categories: tuple  # ((key, label), ...)
    sections: dict  # {category key: [(section title, recipe ids)]}, with an "all" category
    ingredients_panel: Optional[str] = None


def _ingredient_names(item_id):
    return [item_name(ingredient) for ingredient in ALL_ITEMS[item_id]["attributes"]["ingredients"]]


def recipe_entry(item_id):
    """What a recipe book shows of a recipe."""
    recipe = ALL_ITEMS[item_id]
    return {
        "name": recipe["name"],
        "ingredients": ", ".join(_ingredient_names(item_id)),
        "price": recipe["attributes"].get("price"),
        "desc": recipe["description"],
    }


def _book_context(book, game, state):
    query = (state.get("query") or "").lower().strip()
    context = {"labels": book, "categories": book.categories, "max_query": MAX_QUERY_CHARS}
    if not query:
        return {
            **context,
            "header": book.title.upper(),
            "sections": [{"title": title, "recipes": [recipe_entry(item_id) for item_id in recipes]}
                         for title, recipes in book.sections[state.get("category", "all")]],
            "query": "",
        }

    results = [
        recipe_entry(item_id)
        for item_id in book.recipes
        if any(query in text.lower() for text in (item_name(item_id), ALL_ITEMS[item_id]["description"],
                                                  *_ingredient_names(item_id)))
    ]
    return {
        **context,
        "header": f"SEARCH RESULTS FOR '{query}'",
        "sections": [{"title": None, "recipes": results}],
        "empty_message": None if results else "No recipes found matching your search.",
        "query": state.get("query", ""),
    }


def _book_category(book, game, state, args):
    if args["name"] in dict(book.categories):
        state["category"] = args["name"]
        state["query"] = ""


def _book_search(book, game, state, args):
    state["query"] = str(args.get("query", ""))[:MAX_QUERY_CHARS]


def _book_ingredients(book, game, state, args):
    if book.ingredients_panel:
        game.open_panel(book.ingredients_panel)


BOOK_ACTIONS = {"category": _book_category, "search": _book_search, "ingredients": _book_ingredients}


def register_recipe_book(book):
    return register_configured(book, book.panel, book.title, "recipes", _book_context, BOOK_ACTIONS)
