import ast
import pathlib

import pytest

import space_online
from helpers import last_message, messages, new_game
from space_online.game.helper_methods.credits import (
    can_afford,
    charge,
    pay_credits,
    round_credits,
    take_credits,
    take_credits_up_to,
)

SOURCE = pathlib.Path(space_online.__file__).parent


def test_credits_are_kept_to_the_cent():
    assert (round_credits(12.3456), round_credits(7)) == (12.35, 7)


def test_paying_adds_to_whoever_holds_the_credits_and_keeps_the_balance_to_the_cent():
    crew_member = {"name": "Ada", "credits": 0.1}
    pay_credits(crew_member, 0.2)
    assert crew_member == {"name": "Ada", "credits": 0.3}
    pay_credits(crew_member, 40)
    assert crew_member["credits"] == 40.3


@pytest.mark.parametrize("credits, price, affordable, left", [
    (50, 50, True, 0),
    (50, 20.5, True, 29.5),
    (50.3, 50.2, True, 0.1),
    (50, 50.01, False, 50),
    (0, 1, False, 0),
])
def test_a_price_is_only_taken_from_a_balance_that_covers_it(credits, price, affordable, left):
    wallet = {"credits": credits}
    assert can_afford(wallet, price) is affordable
    assert take_credits(wallet, price) is affordable
    assert wallet["credits"] == left


@pytest.mark.parametrize("credits, amount, taken, left", [
    (30, 100, 30, 0),
    (30, 12, 12, 18),
    (30.3, 30.2, 30.2, 0.1),
    (0, 5, 0, 0),
])
def test_taking_up_to_an_amount_takes_what_is_there_and_never_leaves_a_debt(credits, amount, taken, left):
    wallet = {"credits": credits}
    assert take_credits_up_to(wallet, amount) == taken
    assert wallet["credits"] == left


def test_charging_the_player_says_so_when_they_cannot_pay():
    game = new_game()
    game.player_data["credits"] = 10
    said_before = len(messages(game))
    assert charge(game, 25, "a medkit") is False
    assert last_message(game) == ("Insufficient Credits", "You don't have enough credits to buy a medkit.")
    assert charge(game, 10.5, "a Beer", "order") is False
    assert last_message(game) == ("Insufficient Credits", "You don't have enough credits to order a Beer.")
    assert game.player_data["credits"] == 10
    assert charge(game, 4.5, "a Beer", "order") is True
    assert (game.player_data["credits"], len(messages(game)) - said_before) == (5.5, 2)


def _works_out_a_balance(path):
    """The lines of a module that add to, subtract from or work out a credits balance themselves. Copying one
    balance into another record is not one of them."""
    def is_balance(node):
        return (isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant)
                and node.slice.value == "credits")

    lines = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.AugAssign) and is_balance(node.target):
            lines.append(node.lineno)
        elif (isinstance(node, ast.Assign) and any(is_balance(target) for target in node.targets)
              and not is_balance(node.value)):
            lines.append(node.lineno)
    return lines


def test_only_the_credits_module_adds_to_or_takes_from_a_balance():
    elsewhere = {path.relative_to(SOURCE).as_posix(): lines
                 for path in sorted(SOURCE.rglob("*.py")) if path.name != "credits.py"
                 if (lines := _works_out_a_balance(path))}
    assert elsewhere == {}
