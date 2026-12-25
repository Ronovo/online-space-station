"""Flask web front end for Space Station Explorer."""

import hashlib
import os
import secrets

from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from markupsafe import Markup
from ronovo_portfolio_auth import portfolio_sso

from space_online.game.character_methods.character_creation import (
    JOBS,
    MAX_NAME_LENGTH,
    NPC_NAMES,
    group_jobs_by_department,
    new_shift,
)
from space_online.game.helper_methods.career import (
    LADDER,
    PAY_INTERVAL_MINUTES,
    empty_save,
    finish_round,
    job_salary,
    jobs_to_pick_from,
    new_career,
    revive_cost,
    salary_label,
    start_career_shift,
    unlock_job,
    unlocked_jobs,
)
from space_online.game.helper_methods.rounds import ANTAGONIST, CAREER, MODE_DESCRIPTIONS, PEACEFUL, round_over
from space_online.game.helper_methods.ui_panels import default_ui_state
from space_online.game.main import SpaceStationGame
from space_online.webapp import auth, db
from space_online.webapp.auth import login_required
from space_online.webapp.wiki import wiki

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
COVERAGE_DIR = os.path.join(ROOT, "coverage")


def _load_secret_key(instance_path):
    """SPACE_ONLINE_SECRET_KEY env var, else a key generated once into the instance folder."""
    env_key = os.environ.get("SPACE_ONLINE_SECRET_KEY")
    if env_key:
        return env_key
    os.makedirs(instance_path, exist_ok=True)
    key_path = os.path.join(instance_path, "secret_key")
    if not os.path.exists(key_path):
        with open(key_path, "w", encoding="utf-8") as f:
            f.write(secrets.token_hex(32))
    with open(key_path, encoding="utf-8") as f:
        return f.read().strip()


def create_app(test_config=None):
    app = Flask(__name__, instance_path=os.path.join(ROOT, "instance"))
    app.config.update(
        DATABASE=os.path.join(app.instance_path, "space_online.sqlite3"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("SECURE_COOKIES") == "1",
    )
    if test_config:
        app.config.update(test_config)
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = _load_secret_key(app.instance_path)

    app.teardown_appcontext(db.close_db)
    os.makedirs(os.path.dirname(app.config["DATABASE"]), exist_ok=True)
    db.init_db(app)
    _register_routes(app)
    app.register_blueprint(wiki)
    return app


def _csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(16)
    return session["csrf_token"]


def _csrf_field():
    return Markup('<input type="hidden" name="csrf_token" value="{}">').format(_csrf_token())


def _check_csrf():
    sent = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token")
    if not sent or not secrets.compare_digest(sent.encode("utf-8"), session.get("csrf_token", "").encode("utf-8")):
        abort(400, description="Invalid or missing CSRF token. Reload the page and try again.")


def _run_game(user_id, action=None, args=None):
    """Tick the round's clock, apply one action and save. Returns (view, endpoint): the view to show, or the page
    to go to in its place, which is home when no round is in progress and the summary when this ended it."""
    def run(save, ui_state):
        if not save["shift"]:
            return (None, "home"), save, ui_state
        game = SpaceStationGame(save["shift"], ui_state)
        game.tick()
        if action:
            game.perform(action, args or {})
        over = round_over(game.player_data)
        view = None if over else game.view()
        save["shift"] = game.to_save_data()
        if over:
            finish_round(save)
            return (None, "round_summary"), save, default_ui_state()
        return (view, view["redirect"]), save, game.ui
    return db.update_character(user_id, run) or (None, "home")


def _can_abandon(shift):
    return shift["round"]["mode"] != CAREER


def _render_screen(view):
    """The screen's HTML, and the JSON the page script reads: its hash, title and any open choice."""
    html = render_template("game/screen.html", view=view)
    screen_hash = hashlib.sha1(html.encode("utf-8")).hexdigest()[:16]
    return html, {"hash": screen_hash, "title": view["title"], "choice": view["choice"]}


def _register_routes(app):
    @app.context_processor
    def inject_globals():
        return {"csrf_token": _csrf_token, "csrf_field": _csrf_field, "current_user": session.get("username"),
                "portfolio": portfolio_sso.enabled(),
                "portfolio_url": portfolio_sso.portfolio_url() if portfolio_sso.enabled() else ""}

    # The portfolio login callback is posted by the portfolio, so it carries no CSRF token. Its signed login token
    # and the state cookie set by /sso/login are what prove it.
    @app.before_request
    def protect_posts():
        if request.method == "POST" and request.endpoint != "sso_callback":
            _check_csrf()

    auth.register_routes(app)

    @app.get("/coverage/", defaults={"path": ""})
    @app.get("/coverage/<path:path>")
    def coverage(path):
        if not path or path.endswith("/"):
            path += "index.html"
        return send_from_directory(COVERAGE_DIR, path)

    @app.route("/")
    @login_required
    def home():
        save, updated_at = db.load_save(session["user_id"])
        save = save or empty_save()
        career = save["career"]
        unlocked = unlocked_jobs(career) if career else []
        return render_template(
            "home.html",
            career=career,
            shift=save["shift"],
            can_abandon=bool(save["shift"]) and _can_abandon(save["shift"]),
            career_over=save["summary"] if not career and save["summary"] and save["summary"]["career_over"] else None,
            open_panel=request.args.get("panel"),
            updated_at=updated_at,
            unlocked=unlocked,
            locked=[job for job in LADDER if job not in unlocked],
            pick_from=jobs_to_pick_from(career),
            revive_cost=revive_cost(career) if career else None,
            departments=group_jobs_by_department(),
            jobs=JOBS,
            salary_label=salary_label,
            max_name_length=MAX_NAME_LENGTH,
            mode_descriptions=MODE_DESCRIPTIONS,
            npc_names=NPC_NAMES,
        )

    def _change_save(change, round_changes=False):
        """Apply change(save) to the account's save, which starts empty. change returns an error message, or None
        when it went through. One that starts or ends the round (round_changes) clears the round's screen with it."""
        def run(save, ui_state):
            error = change(save)
            return error, save, default_ui_state() if round_changes and error is None else ui_state

        error = db.update_character(session["user_id"], run, default=(empty_save(), default_ui_state()))
        if error:
            flash(error, "error")
        return error is None

    @app.route("/career/new", methods=["POST"])
    @login_required
    def new_career_route():
        def change(save):
            if save["career"]:
                return "You already have a career."
            try:
                save["career"] = new_career(request.form.get("name", ""))
            except ValueError as error:
                return str(error)
            save["summary"] = None
            return None

        if _change_save(change):
            flash("Career started. Pick a job and start your first shift.", "info")
            return redirect(url_for("home", panel="career"))
        return redirect(url_for("home"))

    @app.route("/career/unlock", methods=["POST"])
    @login_required
    def unlock_job_route():
        def change(save):
            if not save["career"]:
                return "Start a career first."
            try:
                unlock_job(save["career"], request.form.get("job", ""))
            except ValueError as error:
                return str(error)
            return None

        _change_save(change)
        return redirect(url_for("home"))

    @app.route("/round/start", methods=["POST"])
    @login_required
    def start_round():
        mode = request.form.get("mode")
        job = request.form.get("job", "")

        def change(save):
            if save["shift"]:
                return "You already have a round in progress."
            try:
                if mode == CAREER:
                    if not save["career"]:
                        return "Start a career first."
                    save["shift"] = start_career_shift(save["career"], job)
                elif mode in (PEACEFUL, ANTAGONIST):
                    save["shift"] = new_shift(request.form.get("name", ""), job, mode=mode)
                else:
                    return "Choose a kind of round."
            except ValueError as error:
                return str(error)
            save["summary"] = None
            return None

        return redirect(url_for("play" if _change_save(change, round_changes=True) else "home"))

    @app.route("/round/abandon", methods=["POST"])
    @login_required
    def abandon_round():
        def change(save):
            if not save["shift"]:
                return "You have no round in progress."
            if not _can_abandon(save["shift"]):
                return "A career shift can't be abandoned. See it through to the shuttle."
            save["shift"] = None
            return None

        _change_save(change, round_changes=True)
        return redirect(url_for("home"))

    @app.route("/round/summary")
    @login_required
    def round_summary():
        save, _ = db.load_save(session["user_id"])
        if not save or not save["summary"]:
            return redirect(url_for("home"))
        career = save["career"]
        return render_template("round_summary.html", summary=save["summary"], career=career,
                               job_salary=job_salary, pay_minutes=PAY_INTERVAL_MINUTES,
                               salary_label=salary_label, pick_from=jobs_to_pick_from(career))

    @app.route("/character/delete", methods=["POST"])
    @login_required
    def delete_character():
        if request.form.get("confirm") != "yes":
            flash("Tick the confirmation box to delete your career.", "error")
            return redirect(url_for("home"))
        db.delete_character(session["user_id"])
        flash("Your career and any round in progress have been deleted.", "info")
        return redirect(url_for("home"))

    @app.route("/play")
    @login_required
    def play():
        view, endpoint = _run_game(session["user_id"])
        if endpoint:
            return redirect(url_for(endpoint))
        html, initial = _render_screen(view)
        return render_template("play.html", screen_html=html, initial_state=initial)

    @app.route("/api/act", methods=["POST"])
    @login_required
    def act():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            payload = {}
        action = payload.get("action")
        view, endpoint = _run_game(session["user_id"], None if action == "tick" else action, payload.get("args"))
        if endpoint:
            return jsonify({"redirect": url_for(endpoint)})

        html, response = _render_screen(view)
        if response["hash"] != payload.get("hash"):
            response["html"] = html
        return jsonify(response)
