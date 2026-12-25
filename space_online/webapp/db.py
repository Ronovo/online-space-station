"""SQLite storage: accounts and each account's single character save."""

import contextlib
import datetime
import json
import sqlite3

from flask import current_app, g
from ronovo_portfolio_auth import accounts

SCHEMA = """
-- user_id is the primary key, so an account can never hold two characters.
CREATE TABLE IF NOT EXISTS characters (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    player_data TEXT NOT NULL,
    ui_state TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def _now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def get_db():
    if "db" not in g:
        # isolation_level=None: transactions are opened explicitly with BEGIN IMMEDIATE.
        g.db = sqlite3.connect(current_app.config["DATABASE"], timeout=15, isolation_level=None)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(app):
    with app.app_context():
        db = get_db()
        db.execute("PRAGMA journal_mode = WAL")
        db.executescript(accounts.SCHEMA + SCHEMA)
        close_db()


@contextlib.contextmanager
def connect():
    """The request's connection, for the shared accounts module. Each statement commits by itself."""
    yield get_db()


def load_save(user_id):
    """The account's save and when it was last written, or (None, None) before it has one."""
    row = get_db().execute("SELECT player_data, updated_at FROM characters WHERE user_id = ?", (user_id,)).fetchone()
    if row is None:
        return None, None
    return json.loads(row["player_data"]), row["updated_at"]


def delete_character(user_id):
    get_db().execute("DELETE FROM characters WHERE user_id = ?", (user_id,))


def update_character(user_id, fn, default=None):
    """Load, mutate, and store an account's save atomically.

    fn(save, ui_state) -> (result, save, ui_state). Returns result. An account with no save starts from default,
    a (save, ui_state) pair. With no default nothing is stored for it and None is returned. BEGIN IMMEDIATE
    serializes concurrent requests (e.g. a poll racing a click) so neither overwrites the other's changes.
    """
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    try:
        row = db.execute(
            "SELECT player_data, ui_state FROM characters WHERE user_id = ?", (user_id,)
        ).fetchone()
        if row is None and default is None:
            db.execute("ROLLBACK")
            return None
        stored = (json.loads(row["player_data"]), json.loads(row["ui_state"])) if row else default
        result, save, ui_state = fn(*stored)
        now = _now()
        db.execute(
            "INSERT INTO characters (user_id, player_data, ui_state, created_at, updated_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT (user_id) DO UPDATE SET player_data = excluded.player_data, ui_state = excluded.ui_state, "
            "updated_at = excluded.updated_at",
            (user_id, json.dumps(save), json.dumps(ui_state), now, now),
        )
        db.execute("COMMIT")
        return result
    except Exception:
        db.execute("ROLLBACK")
        raise
