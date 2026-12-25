"""The random events of walking the hallways, what they do to the player, and the runner every event goes through."""

import functools
import random

from space_online.game.helper_methods.credits import pay_credits, take_credits_up_to
from space_online.game.helper_methods.health_bands import (
    DAMAGE_TYPES,
    add_damage,
    change_limb,
    limb_label,
    reduce_damage,
)
from space_online.game.helper_methods.jail import arrest_member, warrant_reason_text, warrants_enforced
from space_online.game.helper_methods.power_constants import system_online
from space_online.game.helper_methods.stock_market import generate_market_tip
from space_online.game.objects.items import (
    FINDABLE_ITEM_IDS,
    add_to_inventory,
    get_item_definition,
    stack_into,
)

HALLWAY_EVENT_CHANCE = 0.20

# What each bad hallway event says and does, in the order it happens: "credits" (low, high) lost, "limb"
# (limb, low, high) with None for a random limb, and "burn" or "poison" (low, high) damage.
HALLWAY_ACCIDENTS = {
    "Lost Credits": {
        "desc": "You dropped some credits and couldn't find them all. You bumped your head looking for them.",
        "credits": (10, 50), "limb": ("head", 5, 10)},
    "Small Explosion": {
        "desc": "A nearby conduit explodes, showering you with hot sparks and debris!",
        "limb": (None, 10, 25), "burn": (5, 15)},
    "Slip and Fall": {"desc": "You slipped on a wet floor and fell hard.", "limb": (None, 10, 20)},
    "Steam Leak": {
        "desc": "A pipe bursts, releasing scalding steam that burns your arm!",
        "limb": ("left_arm", 5, 10), "burn": (15, 30)},
    "Falling Debris": {"desc": "A ceiling panel breaks loose and hits your head!", "limb": ("head", 15, 35)},
    "Maintenance Accident": {"desc": "Your leg gets caught in an open floor grate!", "limb": ("right_leg", 10, 20)},
    "Chemical Spill": {
        "desc": "You walk through a chemical spill! Your leg is burned and you feel ill.",
        "limb": ("left_leg", 5, 10), "burn": (5, 15), "poison": (10, 20)},
}


def event(title, desc, effect):
    """An event for run_event: desc is its line in the log and effect() makes it happen."""
    return {"title": title, "desc": desc, "effect": effect}


def _health_and_floor(game, where):
    player_data = game.player_data
    return dict(player_data["limbs"]), dict(player_data["damage"]), len(player_data["floor"].get(where, []))


def _needs_attention(before, after):
    """Whether an event hurt the player or left something on the floor at their feet."""
    (limbs, damage, floor), (limbs_now, damage_now, floor_now) = before, after
    return (any(limbs_now[limb] < health for limb, health in limbs.items())
            or any(damage_now[kind] > amount for kind, amount in damage.items()) or floor_now > floor)


def run_event(game, event):
    """Apply an event and log it as one line: its description, then whatever its effects reported. One that hurt the
    player or left something at their feet, where they stood when it began, goes to the PDA too."""
    where = game.location_key()
    before = _health_and_floor(game, where)
    game.event_messages = []
    try:
        event["effect"]()
        body = event["desc"]
        if game.event_messages:
            body = body + "\n\n" + "\n".join(game.event_messages)
        game.alert(event["title"], body)
        if _needs_attention(before, _health_and_floor(game, where)):
            game.page(event["title"], body)
    finally:
        game.event_messages = None


def report_effect(game, title, message):
    """Log what an effect did, or hold it for the event it is part of to log with its own line."""
    if game.event_messages is not None:
        game.event_messages.append(message)
    else:
        game.alert(title, message)


def _add_damage_type(game, dtype, min_damage, max_damage):
    damage = random.randint(min_damage, max_damage)
    _, total = add_damage(game.player_data, dtype, damage)
    report_effect(game, f"{dtype.title()} Damage",
                  f"You suffered {damage}% {dtype} damage! Total {dtype} damage: {total}%.")
    game.add_note(f"Suffered {dtype} damage: Took {damage}% damage (total now {total}%)")


def hallway_accident(game, title):
    """Do to the player what HALLWAY_ACCIDENTS says the bad hallway event called title does."""
    hurts = HALLWAY_ACCIDENTS[title]
    if "credits" in hurts:
        lose_credits(game, random.randint(*hurts["credits"]))
    limb, low, high = hurts["limb"]
    if limb is None:
        damage_random_limb(game, low, high)
    else:
        damage_limb(game, limb, low, high)
    for dtype in ("burn", "poison"):
        if dtype in hurts:
            _add_damage_type(game, dtype, *hurts[dtype])


def damage_random_limb(game, min_damage, max_damage):
    limb = random.choice(list(game.player_data["limbs"].keys()))
    damage_limb(game, limb, min_damage, max_damage)


def damage_limb(game, limb, min_damage, max_damage):
    damage = random.randint(min_damage, max_damage)
    before, after = change_limb(game.player_data, limb, -damage)
    limb_name = limb_label(limb)
    report_effect(game, "Injury", f"Your {limb_name} took {damage}% damage and is now at {after}%.")
    game.add_note(f"Suffered damage to {limb_name}: Took {damage}% damage (from {before}% to {after}%)")


def add_credits(game, amount):
    pay_credits(game.player_data, amount)
    report_effect(game, "Credits Added", f"You gained {amount} credits.")
    game.add_note(
        f"Found {amount} credits. New balance: {game.player_data['credits']} credits."
    )


def lose_credits(game, amount):
    lost = take_credits_up_to(game.player_data, amount)
    report_effect(game, "Credits Lost", f"You lost {lost} credits.")
    game.add_note(
        f"Lost {lost} credits. New balance: {game.player_data['credits']} credits."
    )


def _random_item():
    return get_item_definition(random.choice(FINDABLE_ITEM_IDS))


def add_random_item(game):
    item = _random_item()
    add_to_inventory(game.player_data, item)
    report_effect(game, "Item Found", f"You found {item['name']} and added it to your inventory.")
    game.add_note(f"Found {item['name']} ({item['id']}) and added it to inventory.")


def _leave_on_floor(game, item_id, title, message, note):
    """Put one item_id on the floor where the player stands, to be picked up, and report it."""
    stack_into(game.floor_here(), get_item_definition(item_id))
    report_effect(game, title, message)
    game.add_note(note)


def leave_random_item(game):
    item = _random_item()
    _leave_on_floor(game, item["id"], "Item Found", f"You found {item['name']}. It's on the floor here.",
                    f"Found {item['name']} ({item['id']}) on the floor.")


def add_market_knowledge(game):
    message = generate_market_tip(game.player_data["stock_market"]["news"])
    if message is None:
        report_effect(game, "Market Tip", "You heard a stock tip, but there is no market news to pin it on.")
        return

    report_effect(game, "Market Tip", message)
    game.add_note(f"Market Tip: {message}")


def station_announcement(game):
    announcements = [
        "Reminder to all crew: safety protocols must be followed at all times.",
        "The cafeteria is now serving special meal rations.",
        "Maintenance is scheduled in Sector 7 shortly.",
        "All personnel are reminded to report suspicious activity to security.",
        "The crew meeting is postponed until further notice.",
        "Environmental controls are being recalibrated. Expect minor temperature fluctuations.",
    ]

    if not system_online(game.player_data, "communication_array"):
        report_effect(game, "Station Announcement", "The PA speakers crackle, but only static comes through.")
        return
    announcement = random.choice(announcements)
    report_effect(
        game,
        "Station Announcement",
        f"The PA system crackles: '{announcement}'",
    )


def heal_limb(game, limb, min_heal, max_heal):
    original, new_health = change_limb(game.player_data, limb, random.randint(min_heal, max_heal))
    limb_name = limb_label(limb)
    healed = new_health - original

    report_effect(
        game,
        "Medical Treatment",
        f"Your {limb_name} was healed by {healed}% and is now at {new_health}%.",
    )
    game.add_note(
        f"Medical bot healed {limb_name}: +{healed}% "
        f"(from {original}% to {new_health}%)"
    )


def heal_damage_type(game, damage_key, min_heal, max_heal):
    original, new_value = reduce_damage(game.player_data, damage_key, random.randint(min_heal, max_heal))
    healed = original - new_value

    report_effect(
        game,
        "Medical Treatment",
        f"Your {damage_key} damage was reduced by {healed}% "
        f"(now {new_value}%).",
    )
    game.add_note(
        f"Medical bot treated {damage_key} damage: -{healed}% "
        f"(from {original}% to {new_value}%)"
    )


def medical_bot_heal(game):
    """Heal one random damaged limb or damage type by 1-5%."""
    candidates = []

    for limb, health in game.player_data["limbs"].items():
        if health < 100:
            candidates.append(("limb", limb))

    for damage_key in DAMAGE_TYPES:
        if game.player_data["damage"][damage_key] > 0:
            candidates.append(("damage", damage_key))

    if not candidates:
        report_effect(
            game,
            "Medical Bot",
            "A medical bot scans you, finds nothing to treat, and rolls away.",
        )
        return

    choice = random.choice(candidates)
    if choice[0] == "limb":
        heal_limb(game, choice[1], 1, 5)
    else:
        heal_damage_type(game, choice[1], 1, 5)


def bot_moves_by(game):
    bot = random.choice(["maintenance", "security", "medical"])

    if bot == "maintenance":
        report_effect(
            game,
            "Maintenance Bot",
            "A maintenance bot rolls past, scrubbing the floor as it goes.",
        )
    elif bot == "security":
        if game.player_data["warrant"] and warrants_enforced(game.player_data):
            message = ("A security bot locks onto you. You are wanted, and you are under arrest!\n"
                       f"Charge: {warrant_reason_text(game.player_data)}")
            report_effect(game, "Security Bot", message)
            arrest_member(game.player_data, reason=message, game=game, show_message=False)
        else:
            report_effect(
                game,
                "Security Bot",
                "A security bot scans you briefly and continues on its patrol.",
            )
    else:
        report_effect(
            game,
            "Medical Bot",
            "A medical bot stops beside you and runs a quick diagnostic.",
        )
        medical_bot_heal(game)


def leave_snack(game):
    _leave_on_floor(game, "snack", "Free Snack", "A free Snack drops into the tray. It's on the floor here.",
                    "Found a Snack from a vending machine on the floor.")


def vending_machine_malfunction(game):
    outcome = random.choice(["spit_out", "stuck", "free_snack"])

    if outcome == "spit_out":
        report_effect(
            game,
            "Vending Machine",
            "The machine violently spits something out at you!",
        )
        damage_random_limb(game, 1, 5)
    elif outcome == "stuck":
        report_effect(
            game,
            "Vending Machine",
            "You see a snack stuck against the glass, just out of reach.",
        )
    else:
        report_effect(
            game,
            "Vending Machine",
            "The machine clunks and a free snack drops into the tray.",
        )
        leave_snack(game)


# (title, its line in the log, effect(game)) for every hallway event, by category.
HALLWAY_EVENTS = {
    "good": (
        ("Found Credits", "You found some credits on the floor!",
         lambda game: add_credits(game, random.randint(50, 200))),
        ("Supply Crate", "You found an unsealed supply crate with useful items.", leave_random_item),
        ("Market Tip", "You overheard a market tip.", add_market_knowledge),
    ),
    "neutral": (
        ("Lost Tourist", "A confused visitor asks for directions to the bar, then wanders off the wrong way.",
         lambda game: None),
        ("Recycled Air Whiff",
         "The vents kick on with a blast of recycled air that smells faintly of coolant and coffee.",
         lambda game: None),
        ("Graffiti Tag", "Someone has scratched a crude smiley into the wall paneling. Maintenance will be thrilled.",
         lambda game: None),
        ("Announcement", "The station PA system makes an announcement.", station_announcement),
        ("Bot Moves By", "A station bot rolls past you in the hallway.", bot_moves_by),
        ("Vending Machine Malfunction", "A nearby vending machine sputters and flashes error lights.",
         vending_machine_malfunction),
    ),
    "bad": tuple((title, accident["desc"], functools.partial(hallway_accident, title=title))
                 for title, accident in HALLWAY_ACCIDENTS.items()),
}
EVENT_CATEGORIES = tuple(HALLWAY_EVENTS)


def maybe_trigger_hallway_event(game):
    if random.random() < HALLWAY_EVENT_CHANCE:
        trigger_random_event(game)


def trigger_random_event(game):
    title, desc, effect = random.choice(HALLWAY_EVENTS[random.choice(EVENT_CATEGORIES)])
    run_event(game, event(title, desc, lambda: effect(game)))
