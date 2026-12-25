"""Accounts: registering, logging in here or with a portfolio account, and resetting a password."""

import functools

from flask import current_app, flash, redirect, render_template, request, url_for
from ronovo_portfolio_auth import portfolio_sso, web_session
from ronovo_portfolio_auth.accounts import (
    MAX_PASSWORD_LENGTH,
    MAX_USERNAME_LENGTH,
    MIN_PASSWORD_LENGTH,
    MIN_USERNAME_LENGTH,
    PASSWORD_RULE,
    USERNAME_PATTERN,
    USERNAME_RULE,
    AccountError,
    Accounts,
)
from ronovo_portfolio_auth.security_questions import QUESTIONS

from space_online.webapp import db

ACCOUNT_RULES = {
    "username": USERNAME_RULE,
    "password": PASSWORD_RULE,
    "min_username": MIN_USERNAME_LENGTH,
    "max_username": MAX_USERNAME_LENGTH,
    "username_pattern": USERNAME_PATTERN.pattern,
    "min_password": MIN_PASSWORD_LENGTH,
    "max_password": MAX_PASSWORD_LENGTH,
}


def current_account():
    return current_app.extensions["login"].account()


def login_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        return view(*args, **kwargs) if current_account() else redirect(url_for("login"))
    return wrapped


def register_routes(app):
    accounts = Accounts(db.connect)
    app.extensions["login"] = login = web_session.LoginSession(accounts)

    @app.context_processor
    def account_rules():
        return {"rules": ACCOUNT_RULES}

    def portfolio_login(portfolio_account):
        return redirect(url_for("home" if login.portfolio_login(portfolio_account) else "link_account"))

    def portfolio_error(reason):
        flash(portfolio_sso.LOGIN_MESSAGES[reason], "error")
        return redirect(url_for("login"))

    portfolio_sso.add_flask_routes(app, "space-online", portfolio_login, portfolio_error)

    @app.route("/link-account", methods=["GET", "POST"])
    def link_account():
        name = login.waiting_name()
        if name is None:
            flash(web_session.CHOICE_EXPIRED, "error")
            return redirect(url_for("login"))
        username = request.form.get("username", name)
        action = request.form.get("action")
        if action == "cancel":
            login.log_out()
            return redirect(url_for("login"))
        try:
            if action == "new":
                login.create_waiting()
                return redirect(url_for("home"))
            if action == "link":
                login.link_waiting(username, request.form.get("password", ""))
                return redirect(url_for("home"))
        except AccountError as error:
            flash(str(error), "error")
        return render_template("link_account.html", name=name, username=username)

    @app.route("/register", methods=["GET", "POST"])
    def register():
        username = request.form.get("username", "")
        question = request.form.get("question", "")
        if request.method == "POST":
            try:
                login.log_in(accounts.register(username, web_session.new_password(), question,
                                               request.form.get("answer", "")))
                return redirect(url_for("home"))
            except AccountError as error:
                flash(str(error), "error")
        return render_template("register.html", username=username, question=question, questions=QUESTIONS)

    @app.route("/login", methods=["GET", "POST"], endpoint="login")
    def login_page():
        username = request.form.get("username", "")
        if request.method == "POST":
            try:
                login.log_in(accounts.check_login(username, request.form.get("password", "")))
                return redirect(url_for("home"))
            except AccountError as error:
                flash(str(error), "error")
        return render_template("login.html", username=username)

    # Two steps: the username brings up its security question, then the answer and a new password change it.
    @app.route("/reset-password", methods=["GET", "POST"])
    def reset_password():
        username = request.form.get("username", "")
        question = None
        if request.method == "POST":
            try:
                question = accounts.security_question(username)
                if "answer" in request.form:
                    accounts.reset_password(username, request.form["answer"], web_session.new_password())
                    flash("Password changed. Log in with your new password.", "info")
                    return redirect(url_for("login"))
            except AccountError as error:
                flash(str(error), "error")
        return render_template("reset_password.html", username=username, question=question)

    @app.route("/logout", methods=["POST"])
    def logout():
        login.log_out()
        return redirect(url_for("login"))
