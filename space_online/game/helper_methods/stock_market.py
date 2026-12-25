"""Stock market simulation, master-timer cycles, and the quarters trading terminal."""

import random

from space_online.game.helper_methods.credits import can_afford, pay_credits
from space_online.game.helper_methods.game_clock import get_elapsed_seconds
from space_online.game.helper_methods.ui_panels import (
    BACK_TO_PDA,
    kept_number,
    panel_action,
    register_panel,
    typed_int,
)
from space_online.game.helper_methods.wording import counted

DEFAULT_COMPANY_NAMES = [
    "TechCorp",
    "GlobalBank",
    "HealthCare Plus",
    "EnergyCo",
    "FoodChain",
    "AutoMakers",
    "RetailGiant",
    "PharmaTech",
    "RealEstate Co",
    "MediaGroup",
    "Aerospace Inc",
    "TechStart",
    "GreenEnergy",
    "DigitalBank",
    "SmartHome",
]

CYCLE_INTERVAL_SECONDS = 300
# How far a company with no real news about it moves in a cycle, as a fraction of the price.
CYCLE_MOVE_RANGE = (-0.10, 0.10)
STARTING_PRICE_RANGE = (10, 1000)
STARTING_HISTORY_CYCLES = 5
MAX_PRICE_HISTORY = 50

NEWS_PER_CYCLE = 3
NEWS_REAL_CHANCE = 0.6
# How far a headline that turns out to be real moves its company, as a fraction of the price.
NEWS_MOVE_RANGE = (0.03, 0.12)
NEWS_HEADLINES = {
    "up": (
        "{name} beats its earnings forecast",
        "Analysts upgrade {name} to a strong buy",
        "{name} lands a major station supply contract",
        "Rumours of a buyout offer for {name}",
    ),
    "down": (
        "{name} recalls its flagship product",
        "Regulators open an inquiry into {name}",
        "{name} misses its quarterly targets",
        "A senior executive resigns from {name}",
    ),
}


def new_company(name, value):
    return {"name": name, "current_value": value, "previous_value": value, "price_history": [value]}


def move_price(company, direction=None):
    """Move the price for a new cycle: at random, or up or down when real news pushes it."""
    company["previous_value"] = company["current_value"]
    if direction is None:
        change = random.uniform(*CYCLE_MOVE_RANGE)
    else:
        change = random.uniform(*NEWS_MOVE_RANGE) * (1 if direction == "up" else -1)
    company["current_value"] = max(1.0, company["current_value"] * (1 + change))
    company["price_history"].append(company["current_value"])
    del company["price_history"][:-MAX_PRICE_HISTORY]


def generate_news(companies):
    """This cycle's headlines: each names a company and a direction, and only some of them are real.

    A real headline pushes its company that way at the next cycle; the rest are noise.
    """
    news = []
    for company in random.sample(companies, min(NEWS_PER_CYCLE, len(companies))):
        direction = random.choice(("up", "down"))
        news.append({
            "company": company["name"],
            "direction": direction,
            "text": random.choice(NEWS_HEADLINES[direction]).format(name=company["name"]),
            "real": random.random() < NEWS_REAL_CHANCE,
        })
    return news


def new_stock_market():
    """The stock_market block of a new shift: every company with a few cycles of prices behind it, and the first
    cycle's news."""
    companies = [new_company(name, random.uniform(*STARTING_PRICE_RANGE)) for name in DEFAULT_COMPANY_NAMES]
    for _ in range(STARTING_HISTORY_CYCLES):
        for company in companies:
            move_price(company)
    return {"cycle_number": 1, "companies": companies, "news": generate_news(companies), "trade_log": []}


def tick_market(player_data):
    """Advance the market to match the master timer: cycle N ends at N * CYCLE_INTERVAL_SECONDS."""
    market = player_data["stock_market"]
    target_cycle = int(get_elapsed_seconds(player_data) // CYCLE_INTERVAL_SECONDS) + 1
    while market["cycle_number"] < target_cycle:
        pushed = {item["company"]: item["direction"] for item in market["news"] if item["real"]}
        for company in market["companies"]:
            move_price(company, pushed.get(company["name"]))
        market["news"] = generate_news(market["companies"])
        market["cycle_number"] += 1


def get_seconds_until_next_cycle(elapsed_seconds):
    return int(CYCLE_INTERVAL_SECONDS - elapsed_seconds % CYCLE_INTERVAL_SECONDS)


# The trade log keeps this many of the most recent cycles that had trades.
MAX_TRADE_LOG_CYCLES = 50


def record_trade(player_data, cycle, side, company_name, shares, price, total):
    """Append or merge a buy/sell entry in the current cycle trade log."""
    trade_log = player_data["stock_market"]["trade_log"]
    current_cycle_entry = next((entry for entry in trade_log if entry["cycle"] == cycle), None)
    if not current_cycle_entry:
        current_cycle_entry = {
            "cycle": cycle,
            "trades": {"bought": {}, "sold": {}},
        }
        trade_log.append(current_cycle_entry)
        del trade_log[:-MAX_TRADE_LOG_CYCLES]

    side_trades = current_cycle_entry["trades"][side]
    if company_name in side_trades:
        existing = side_trades[company_name]
        existing["amount"] += shares
        existing["total"] += total
        existing["price"] = existing["total"] / existing["amount"]
    else:
        side_trades[company_name] = {
            "amount": shares,
            "price": price,
            "total": total,
        }


def generate_market_tip(news):
    """Return one of the cycle's headlines as an overheard tip, or None when there is no news."""
    if not news:
        return None
    return f"Overheard in the hall: {random.choice(news)['text']}."


FILTER_GROUPS = (
    ("filter", "Filter Stocks:", (("All", "Show All"), ("Affordable", "Affordable"), ("Expensive", "Expensive"))),
    ("sort", "Sort By Price:", (("price_asc", "Low to High"), ("price_desc", "High to Low"))),
    ("ownership", "Ownership:", (("all", "All Stocks"), ("owned", "Owned"), ("not_owned", "Not Owned"))),
    ("trend", "Trend:", (("all", "All"), ("rising", "Rising"), ("falling", "Falling"))),
)
FILTER_VALUES = {group: {value for value, _ in options} for group, _, options in FILTER_GROUPS}
SHARE_OPTIONS = (1, 5, 10, 25, 50, 100)
MAX_SHARES = 1_000_000

CHART_WIDTH = 560
CHART_HEIGHT = 300
CHART_MARGINS = (60, 16, 30, 44)  # left, right, top, bottom


def _market_filters(state):
    return {group: state.get(group, options[0][0]) for group, _, options in FILTER_GROUPS}


def _price_change(company):
    """(credits, percent) the company's price moved by this cycle."""
    change = company["current_value"] - company["previous_value"]
    return change, change / company["previous_value"] * 100


def _filtered_companies(player_data, filters):
    """Companies passing the affordability/ownership/trend filters, price-sorted."""
    holdings = player_data["stock_holdings"]
    listed = []
    for company in player_data["stock_market"]["companies"]:
        affordable = can_afford(player_data, company["current_value"])
        passes_affordability = (
            filters["filter"] == "All"
            or (filters["filter"] == "Affordable" and affordable)
            or (filters["filter"] == "Expensive" and not affordable)
        )

        is_owned = holdings.get(company["name"], 0) > 0
        passes_ownership = (
            filters["ownership"] == "all"
            or (filters["ownership"] == "owned" and is_owned)
            or (filters["ownership"] == "not_owned" and not is_owned)
        )

        price_change, _ = _price_change(company)
        passes_trend = (
            filters["trend"] == "all"
            or (filters["trend"] == "rising" and price_change > 0)
            or (filters["trend"] == "falling" and price_change < 0)
        )

        if passes_affordability and passes_ownership and passes_trend:
            listed.append(company)

    listed.sort(key=lambda c: c["current_value"], reverse=filters["sort"] == "price_desc")
    return listed


def _listed_and_selected(game, state):
    """Return (listed companies, selected company); selection falls back to the first row."""
    listed = _filtered_companies(game.player_data, _market_filters(state))
    selected = next((c for c in listed if c["name"] == state.get("selected")), None)
    if selected is None and listed:
        selected = listed[0]
    return listed, selected


def _price_chart(company):
    """Polyline points and axis ticks for an inline SVG price-history chart."""
    prices = company["price_history"]
    left, right, top, bottom = CHART_MARGINS
    plot_w = CHART_WIDTH - left - right
    plot_h = CHART_HEIGHT - top - bottom
    low, high = min(prices), max(prices)
    if high == low:
        low, high = low - 1, high + 1
    span_x = max(1, len(prices) - 1)
    label_format = "{:.2f}" if high - low < 10 else "{:.0f}"

    def px(i):
        return left + plot_w * i / span_x

    def py(value):
        return top + plot_h * (1 - (value - low) / (high - low))

    return {
        "width": CHART_WIDTH,
        "height": CHART_HEIGHT,
        "left": left,
        "top": top,
        "right": CHART_WIDTH - right,
        "bottom": CHART_HEIGHT - bottom,
        "points": " ".join(f"{px(i):.1f},{py(v):.1f}" for i, v in enumerate(prices)),
        "tone": "ok" if prices[-1] >= prices[0] else "bad",
        "y_ticks": [
            {"y": py(low + (high - low) * k / 4), "label": label_format.format(low + (high - low) * k / 4)}
            for k in range(5)
        ],
        "x_ticks": [{"x": px(i), "label": str(i)} for i in sorted({0, span_x // 2, span_x})],
        "title": f"{company['name']} Price History",
    }


def _company_row(company, holdings):
    """One line of the company list: its price, how it moved this cycle, and the shares held."""
    _, change_pct = _price_change(company)
    return {
        "name": company["name"],
        "price": company["current_value"],
        "change_pct": change_pct,
        "trend": "up" if change_pct > 0 else "down" if change_pct < 0 else "flat",
        "owned": holdings.get(company["name"], 0),
    }


@register_panel("stock_market", "Stock Market")
def stock_market_panel(game, state):
    listed, selected = _listed_and_selected(game, state)
    credits = game.player_data["credits"]
    market = game.player_data["stock_market"]

    remaining = get_seconds_until_next_cycle(get_elapsed_seconds(game.player_data))
    if remaining == 0:
        timer = {"text": "Updating Market...", "tone": "ok"}
    else:
        timer = {
            "text": f"Next Update: {remaining // 60:02d}:{remaining % 60:02d}",
            "tone": "caution" if remaining > 15 else "warn" if remaining > 5 else "bad",
        }

    detail = None
    if selected is not None:
        price_change, change_pct = _price_change(selected)
        owned = game.player_data["stock_holdings"].get(selected["name"], 0)
        detail = {
            "name": selected["name"],
            "price": selected["current_value"],
            "change": price_change,
            "change_pct": change_pct,
            "change_tone": "ok" if price_change >= 0 else "bad",
            "owned": owned,
            "total_value": owned * selected["current_value"],
            "max_buy": int(credits / selected["current_value"]),
            "max_sell": owned,
            "chart": _price_chart(selected),
        }

    holdings = game.player_data["stock_holdings"]
    prices = {company["name"]: company["current_value"] for company in market["companies"]}
    read_only = bool(state.get("read_only"))
    return {
        "close_label": BACK_TO_PDA if read_only else "Back to Computer",
        "cycle": market["cycle_number"],
        "timer": timer,
        "credits": credits,
        "portfolio_value": sum(shares * prices.get(name, 0) for name, shares in holdings.items()),
        "news": [{"text": item["text"], "direction": item["direction"]} for item in market["news"]],
        "filter_groups": FILTER_GROUPS,
        "filters": _market_filters(state),
        "companies": [_company_row(company, holdings) for company in listed],
        "selected": selected["name"] if selected else None,
        "detail": detail,
        "share_options": SHARE_OPTIONS,
        "max_shares": MAX_SHARES,
        "shares": state.get("shares") or 1,
        "read_only": read_only,
    }


@panel_action("stock_market")
def set_filter(game, state, args):
    group, value = args["group"], args["value"]
    if value in FILTER_VALUES.get(group, ()):
        state[group] = value


@panel_action("stock_market")
def select(game, state, args):
    name = str(args["name"])
    if any(company["name"] == name for company in game.player_data["stock_market"]["companies"]):
        state["selected"] = name
        state.pop("shares", None)


def _requested_shares(game, args):
    shares = typed_int(args, "shares") or 0
    if not 0 < shares <= MAX_SHARES:
        game.alert("Input Error", "Please enter a valid number of shares.", kind="error")
        return None
    return shares


def _trade(game, state, args, side):
    """Buy or sell the requested shares of the selected company at today's price. A market opened from the PDA
    is for looking only."""
    if state.get("read_only"):
        return
    state["shares"] = kept_number(args, "shares")
    _, company = _listed_and_selected(game, state)
    shares = _requested_shares(game, args)
    if company is None or shares is None:
        return

    player_data = game.player_data
    holdings = player_data["stock_holdings"]
    name, price = company["name"], company["current_value"]
    total = shares * price
    if side == "bought" and not can_afford(player_data, total):
        game.alert("Transaction Failed", "Not enough credits for this purchase.", kind="error")
        return
    if side == "sold" and shares > holdings.get(name, 0):
        game.alert("Transaction Failed", "You don't own that many shares.", kind="error")
        return

    sign = 1 if side == "bought" else -1
    pay_credits(player_data, -sign * total)
    holdings[name] = holdings.get(name, 0) + sign * shares
    if holdings[name] <= 0:
        del holdings[name]
    record_trade(player_data, player_data["stock_market"]["cycle_number"], side, name, shares, price, total)
    verb = side.title()
    game.add_note(f"{verb} {counted(shares, 'share')} of {name} at {price:.2f} cr/share (Total: {total:.2f} cr)")
    state["selected"] = name
    del state["shares"]
    game.alert("Transaction Complete", f"{verb} {counted(shares, 'share')} of {name} for {total:.2f} credits.")


@panel_action("stock_market")
def buy(game, state, args):
    _trade(game, state, args, "bought")


@panel_action("stock_market")
def sell(game, state, args):
    _trade(game, state, args, "sold")


@panel_action("stock_market")
def history(game, state, args):
    game.open_panel("trade_history")


@register_panel("trade_history", "Trade History")
def trade_history_panel(game, state):
    return {"entries": list(reversed(game.player_data["stock_market"]["trade_log"]))}

