"""Server-side UI state for the web client: the panel stack and choices.

The browser only renders what these structures describe. Panels are
overlays on the screen (only the top of the stack is visible) and choices are
modal button prompts the player must answer.
"""

import functools

from space_online.game.helper_methods import game_clock

PANELS = {}
PANEL_ACTIONS = {}
CHOICE_HANDLERS = {}
BACK_TO_PDA = "Back to PDA"
KEPT_NUMBER_CHARS = 8

def default_ui_state():
    return {"room_mode": "menu", "panels": [], "choices": [], "announcement_active": False}


def register_panel(panel_type, title, template=None, close_label="Close", close_action="game.close_panel"):
    """Register context_fn(game, state) -> dict, or None to auto-close the panel.

    template names the panel's template when several panel types share one. close_label and close_action are the
    button in the panel's header that leaves it; close_label=None is for a panel whose way out is among its own
    buttons. A context can word the header itself, with its own title, close_label or header_buttons
    ([{label, action}], drawn before the close button).
    """
    def decorator(context_fn):
        PANELS[panel_type] = {"title": title, "context": context_fn, "template": template or panel_type,
                              "close_label": close_label, "close_action": close_action}
        return context_fn
    return decorator


def panel_action(panel_type, name=None):
    """Register fn(game, state, args) as an action of the top panel."""
    def decorator(fn):
        PANEL_ACTIONS[(panel_type, name or fn.__name__)] = fn
        return fn
    return decorator


def register_configured(config, panel_type, title, template, context, actions, close_label="Close"):
    """Register one of the panel types that share a template and differ by their config: its context is
    context(config, game, state), and each of actions ({name: fn}) runs as fn(config, game, state, args).
    Returns config."""
    register_panel(panel_type, title, template=template, close_label=close_label)(functools.partial(context, config))
    for name, action in actions.items():
        panel_action(panel_type, name)(functools.partial(action, config))
    return config


def choice_handler(name):
    """Register fn(game, **args) run when the matching choice button is picked."""
    def decorator(fn):
        CHOICE_HANDLERS[name] = fn
        return fn
    return decorator


def select_index(game, state, args):
    """The panel action for picking a row of the panel's list by its index."""
    state["selected"] = int(args["index"])


def typed_int(args, key):
    """The whole number typed into the form field key, or None when it isn't one."""
    try:
        return int(str(args.get(key, "")).strip())
    except ValueError:
        return None


def kept_number(args, key):
    """What was typed into the number field key, cut short, for a panel to keep in its state and print back."""
    return str(args.get(key, ""))[:KEPT_NUMBER_CHARS]


def panel_state(game, panel_type):
    """The state of the open panel of panel_type nearest the top, or None when none is open."""
    return next((state for state in reversed(game.ui["panels"]) if state["type"] == panel_type), None)


def set_feedback(state, text, tone="info", seconds=3):
    """Show a panel feedback line in tone, one of the stylesheet's tone-<name> classes (ok, caution, warn, bad, info,
    muted); seconds=None keeps it until replaced."""
    state["feedback"] = {
        "text": text,
        "tone": tone,
        "until": game_clock.now() + seconds if seconds else None,
    }


def current_feedback(state):
    feedback = state.get("feedback")
    if not feedback:
        return None
    until = feedback["until"]
    if until is not None and game_clock.now() >= until:
        del state["feedback"]
        return None
    return feedback

