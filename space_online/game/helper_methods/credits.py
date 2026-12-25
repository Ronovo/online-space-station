"""Credits: the one place a balance is checked, added to or taken from.

A holder is anything with a "credits" balance: the player's shift, a career or a crew member.
"""


def round_credits(value):
    """Credits are kept to the cent, rounded."""
    return round(value, 2)


def can_afford(holder, amount):
    return holder["credits"] >= amount


def pay_credits(holder, amount):
    holder["credits"] = round_credits(holder["credits"] + amount)


def take_credits(holder, amount):
    """Take amount from a holder who can afford it. Returns whether it was taken."""
    if not can_afford(holder, amount):
        return False
    pay_credits(holder, -amount)
    return True


def take_credits_up_to(holder, amount):
    """Take amount from holder, or all they have when that is less. Returns what was taken."""
    taken = min(amount, holder["credits"])
    pay_credits(holder, -taken)
    return taken


def charge(game, price, name, verb="buy"):
    """Take price off the player's credits. Returns False, with an alert, when they can't afford it."""
    if not take_credits(game.player_data, price):
        game.alert("Insufficient Credits", f"You don't have enough credits to {verb} {name}.")
        return False
    return True
