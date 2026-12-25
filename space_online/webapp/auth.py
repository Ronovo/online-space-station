"""Accounts: registering, logging in here or with a portfolio account, and resetting a password."""

import functools
import hashlib
import re
import secrets
import time

from flask import flash, redirect, render_template, request, session, url_for
from ronovo_portfolio_auth import portfolio_sso, security_questions
from ronovo_portfolio_auth.login_limiter import LockedOut, LoginLimiter
from werkzeug.security import check_password_hash, generate_password_hash

from space_online.webapp import db

MIN_USERNAME_LENGTH = 3
MAX_USERNAME_LENGTH = 32
USERNAME_PATTERN = re.compile(rf"[A-Za-z0-9_.\-]{{{MIN_USERNAME_LENGTH},{MAX_USERNAME_LENGTH}}}")
MIN_PASSWORD_LENGTH = 6
MAX_PASSWORD_LENGTH = 128
FIELD_LIMITS = {
    "min_username": MIN_USERNAME_LENGTH,
    "max_username": MAX_USERNAME_LENGTH,
    "username_pattern": USERNAME_PATTERN.pattern,
    "min_password": MIN_PASSWORD_LENGTH,
    "max_password": MAX_PASSWORD_LENGTH,
}
PORTFOLIO_CHOICE_SECONDS = 600


def login_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        user = db.get_user(session["user_id"]) if session.get("user_id") is not None else None
        if user is None or not secrets.compare_digest(session.get("session_key", ""), _session_key(user)):
            session.clear()
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def _session_key(user):
    """Changes whenever the password does, so a login session stored with it ends when the password is reset."""
    return hashlib.sha256(user["password_hash"].encode("utf-8")).hexdigest()[:16]


def _enter(user, next_path=None):
    session.clear()
    session["user_id"] = user["id"]
    session["username"] = user["username"]
    session["session_key"] = _session_key(user)
    return redirect(next_path or url_for("home"))


def _login_error(logins, username, password):
    """The account this username and password log in to, and why not when they don't: (user, None) or
    (None, message). Wrong passwords count toward a lockout."""
    user = db.get_user_by_name(username)
    try:
        if logins.attempt(username, lambda: user is not None and check_password_hash(user["password_hash"], password)):
            return user, None
    except LockedOut as locked:
        return None, str(locked)
    return None, "Incorrect username or password."


def _password_error(password, confirm):
    """Why a new password can't be used, or None."""
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        return f"Passwords must be {MIN_PASSWORD_LENGTH}-{MAX_PASSWORD_LENGTH} characters."
    if password != confirm:
        return "Passwords do not match."
    return None


def _portfolio_user(account):
    """A new account linked to a portfolio account and named after it. Its password is random and never shown,
    so logging in with the portfolio account is the only way in."""
    user = db.get_user_by_portfolio(account["sub"])
    base = account["username"] if USERNAME_PATTERN.fullmatch(account["username"]) else "player"
    n = 1
    while user is None:
        name = base if n == 1 else f"{base[:32 - len(str(n))]}{n}"
        # None when the name is taken, or when a second login for this portfolio account got there first.
        if db.create_user(name, generate_password_hash(secrets.token_urlsafe(32)), account["sub"]) is None:
            n += 1
        user = db.get_user_by_portfolio(account["sub"])
    return user


def register_routes(app):
    logins = LoginLimiter()

    @app.context_processor
    def field_limits():
        return {"limits": FIELD_LIMITS}

    # The first portfolio login here asks whether to link an account the player already has or make a new one,
    # so it waits in the session until they choose.
    def portfolio_login(account, next_path):
        user = db.get_user_by_portfolio(account["sub"])
        if user is not None:
            return _enter(user, next_path)
        session.clear()
        session["portfolio_pending"] = {**account, "expires": time.time() + PORTFOLIO_CHOICE_SECONDS}
        return redirect(url_for("link_account"))

    def portfolio_error(reason):
        flash(portfolio_sso.LOGIN_MESSAGES[reason], "error")
        return redirect(url_for("login"))

    portfolio_sso.add_flask_routes(app, "space-online", portfolio_login, portfolio_error)

    @app.route("/link-account", methods=["GET", "POST"])
    def link_account():
        pending = session.get("portfolio_pending")
        if not pending or pending["expires"] < time.time():
            session.pop("portfolio_pending", None)
            flash("Log in with your portfolio account again.", "error")
            return redirect(url_for("login"))
        username = request.form.get("username", pending["username"]).strip()
        action = request.form.get("action")
        if action == "cancel":
            session.clear()
            return redirect(url_for("login"))
        if action == "new":
            return _enter(_portfolio_user(pending))
        if action == "link":
            user, error = _login_error(logins, username, request.form.get("password", ""))
            if error:
                flash(error, "error")
            elif not db.link_portfolio(user["id"], pending["sub"]):
                flash("That account is already linked to another portfolio account.", "error")
            else:
                return _enter(user)
        return render_template("link_account.html", name=pending["username"], username=username)

    @app.route("/register", methods=["GET", "POST"])
    def register():
        username = request.form.get("username", "").strip()
        question = request.form.get("question", "")
        if request.method == "POST":
            password = request.form.get("password", "")
            answer = request.form.get("answer", "")
            if not USERNAME_PATTERN.fullmatch(username):
                error = (f"Usernames are {MIN_USERNAME_LENGTH}-{MAX_USERNAME_LENGTH} characters: "
                         "letters, numbers, dot, dash, or underscore.")
            else:
                error = (_password_error(password, request.form.get("confirm_password", ""))
                         or security_questions.problem(question, answer))
            if error is None:
                user_id = db.create_user(
                    username, generate_password_hash(password), question=question,
                    answer_hash=generate_password_hash(security_questions.normalize_answer(answer)))
                if user_id is not None:
                    return _enter(db.get_user(user_id))
                error = "That username is already taken."
            flash(error, "error")
        return render_template("register.html", username=username, question=question,
                               questions=security_questions.QUESTIONS)

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            user, error = _login_error(logins, username, request.form.get("password", ""))
            if error:
                flash(error, "error")
                return render_template("login.html", username=username)
            return _enter(user)
        return render_template("login.html", username="")

    # Two steps: the username brings up its security question, then the answer and a new password change it.
    # Too many wrong answers lock resets for a while. Usernames are public (registering says when one is taken),
    # so the first step says plainly when there is no such account.
    @app.route("/reset-password", methods=["GET", "POST"])
    def reset_password():
        username = request.form.get("username", "").strip()
        if request.method == "GET" or not username:
            return render_template("reset_password.html", username="", question=None)
        user = db.get_reset_user(username)
        if user is None:
            flash("That account logs in with the portfolio and has no security question."
                  if db.get_user_by_name(username) else "There is no account with that username.", "error")
            return render_template("reset_password.html", username="", question=None)
        question = user["security_question"]
        if "answer" in request.form:
            password = request.form.get("password", "")
            error = _password_error(password, request.form.get("confirm_password", ""))
            if error is None:
                tries = db.count_reset_try(user["id"], time.time())
                if tries is None or tries > security_questions.MAX_RESET_FAILURES:
                    error = (f"Too many wrong answers. Try again in "
                             f"{security_questions.RESET_LOCK_SECONDS // 60} minutes.")
                elif not check_password_hash(
                        user["security_answer_hash"], security_questions.normalize_answer(request.form["answer"])):
                    error = "That answer is wrong."
                    if tries == security_questions.MAX_RESET_FAILURES:
                        db.lock_resets(user["id"], time.time() + security_questions.RESET_LOCK_SECONDS)
                else:
                    db.set_password(user["id"], generate_password_hash(password))
                    flash("Password changed. Log in with your new password.", "info")
                    return redirect(url_for("login"))
            flash(error, "error")
        return render_template("reset_password.html", username=username, question=question)

    @app.route("/logout", methods=["POST"])
    def logout():
        session.clear()
        return redirect(url_for("login"))
