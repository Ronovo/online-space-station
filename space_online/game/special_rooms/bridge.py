import random

from space_online.game.character_methods.character_creation import JOBS, REQUESTABLE_JOBS
from space_online.game.helper_methods.access_requests import new_access_request, pending_access_request
from space_online.game.helper_methods.errands import record_duty_done
from space_online.game.helper_methods.jail import is_jailed
from space_online.game.helper_methods.job_changes import (
    RELIEVED_JOB,
    assignment_question,
    change_job,
    job_title,
    solar_suffix,
)
from space_online.game.helper_methods.game_clock import get_elapsed_seconds
from space_online.game.helper_methods.npc_movement import everyone
from space_online.game.helper_methods.ui_panels import (
    CHOICE_HANDLERS,
    choice_handler,
    current_feedback,
    panel_action,
    panel_state,
    register_panel,
    set_feedback,
)
from space_online.game.special_rooms.shared import (
    SpecialRoomBase,
    available_npc,
    button,
    member_named,
    npc_contact_widgets,
    room_action,
    text_line,
)
from space_online.game.helper_methods.antagonists import alert_level
from space_online.game.helper_methods.rounds import (
    call_shuttle,
    captain_caller,
    recall_shuttle,
    shuttle_call_blocked,
    shuttle_recall_blocked,
)
from space_online.game.maps.donut import BRIDGE_KEY

# A Head of Personnel answers the player's own access request this many game seconds after it is put in.
ACCESS_DECISION_SECONDS_RANGE = (30, 60)
ACCESS_PENDING = "Decision pending: the Head of Personnel will answer on your PDA"


class Bridge(SpecialRoomBase):
    ROOM_TITLE = "Bridge"
    ROOM_HEADING = "Station Bridge"
    ROOM_DESCRIPTION = (
        "The bridge is the command center of the station. Multiple workstations with monitors "
        "displaying various station systems are arranged around the room. This is where the Captain "
        "and Department Heads coordinate station operations."
    )
    DOOR_KEY = BRIDGE_KEY
    STATION_ENTRIES = (
        {"label": "Enter Captain's Station", "mode": "captain_station", "subdepartments": {"Captain"}},
        {"label": "Enter HoP's Station", "mode": "hop_station", "subdepartments": {"Captain", "HoP"}},
    )
    CONTACT_POSTS = {"Captain": DOOR_KEY, "Head of Personnel": DOOR_KEY}

    def room_options(self):
        return [button("Talk to Ship Leadership", "room.talk_to_leadership")]

    def mode_buttons(self, mode):
        if mode == "leadership":
            return self._leadership_buttons()
        if mode == "hop_talk" and available_npc(self.game, "Head of Personnel", self.DOOR_KEY):
            return [
                text_line("Head of Personnel", style="title"),
                button("Access Control", "room.show_access_control"),
                button("Talk to HoP", "room.talk_to_hop"),
                button("Return to Bridge", "room.set_mode", mode="options"),
            ]
        return super().mode_buttons(mode)

    def station_buttons(self, mode):
        if mode == "captain_station":
            return [
                text_line("Captain's Station", style="title"),
                button("Station Status", "room.show_station_status"),
                button("Security Alerts", "room.security_alerts"),
                button("Incident Log", "room.show_incident_log"),
                button("Crew Manifest", "room.show_crew_manifest"),
                self._shuttle_button(),
            ]
        return [
            text_line("Head of Personnel Station", style="title"),
            button("Crew Manifest", "room.show_crew_manifest"),
            button("Job Assignments", "room.show_job_assignments"),
            button("Access Control", "room.show_hop_access_control_console"),
        ]

    def _shuttle_button(self):
        """Recall while the shuttle is on its way here and can still be sent back, otherwise call it. A shuttle
        that can't be recalled leaves the reason where the button was."""
        if self.player_data["round"]["shuttle"]["state"] != "called":
            return button("Call Crew Shuttle", "room.call_shuttle")
        blocked = shuttle_recall_blocked(self.player_data)
        return text_line(blocked) if blocked else button("Recall Crew Shuttle", "room.recall_shuttle")

    @room_action(station="captain_station")
    def call_shuttle(self):
        blocked = shuttle_call_blocked(self.player_data)
        if blocked:
            self.game.alert("Crew Shuttle", blocked)
            return
        self.game.ask(
            "Call Crew Shuttle",
            "Call the crew shuttle and end the shift? It can be recalled once a shift, and only until it is "
            "halfway here.",
            [("Call It", "call_shuttle", None), ("Not Yet", None, None)],
        )

    @room_action(station="captain_station")
    def recall_shuttle(self):
        blocked = shuttle_recall_blocked(self.player_data)
        if blocked:
            self.game.alert("Crew Shuttle", blocked)
            return
        self.game.ask(
            "Recall Crew Shuttle",
            "Send the crew shuttle back? It can only be recalled once a shift.",
            [("Recall It", "recall_shuttle", None), ("Not Yet", None, None)],
        )

    def _leadership_contacts(self):
        return [
            *npc_contact_widgets(
                self.game,
                "Captain",
                self.DOOR_KEY,
                talk_label="Talk to Captain",
                talk_action="talk_to_captain",
                absent_flavor="The Captain is away from the bridge.",
            ),
            *npc_contact_widgets(
                self.game,
                "Head of Personnel",
                self.DOOR_KEY,
                talk_label="Talk to HoP",
                talk_action="show_hop_talk_menu",
                absent_flavor="The Head of Personnel is away from the bridge.",
            ),
        ]

    def _leadership_buttons(self):
        return [text_line("Ship Leadership", style="title"), *self._leadership_contacts(),
                button("Return to Bridge", "room.set_mode", mode="options")]

    @room_action
    def talk_to_leadership(self):
        if not self._leadership_contacts():
            self.game.alert("Bridge", "Captain and Department Heads are not in.")
            return
        self.game.ui["room_mode"] = "leadership"

    @room_action(npc="Captain")
    def talk_to_captain(self):
        self.game.alert("Captain", "The Captain is too busy for your chats.")

    @room_action(npc="Head of Personnel")
    def show_hop_talk_menu(self):
        self.game.ui["room_mode"] = "hop_talk"

    @room_action(npc="Head of Personnel")
    def show_access_control(self):
        self.game.open_panel("access_request")

    @room_action(npc="Head of Personnel")
    def talk_to_hop(self):
        """They answer access requests on the PDA, not in person."""
        if pending_access_request(self.player_data) is None:
            self.game.alert(
                "Head of Personnel",
                "The HoP is busy. Use the Access Control terminal to put in a request.",
            )
            return
        self.game.alert("Head of Personnel", "The HoP will answer your request on your PDA.")

    @room_action(station="captain_station")
    def show_station_status(self):
        self.game.open_panel("station_status")

    @room_action(station="captain_station")
    def show_incident_log(self):
        self.game.open_panel("incident_log")

    @room_action(station="captain_station")
    def security_alerts(self):
        wanted = [member["name"] for member in everyone(self.player_data)
                  if member["warrant"] and not is_jailed(member)]
        self.game.alert("Security Alerts",
                        f"Wanted crew at large: {', '.join(wanted)}." if wanted else "No security alerts reported.")

    @room_action(station="hop_station")
    def show_crew_manifest(self):
        self.game.open_panel("crew_manifest")

    @room_action(station="hop_station")
    def show_job_assignments(self):
        self.game.open_panel("job_assignment")

    @room_action(station="hop_station")
    def show_hop_access_control_console(self):
        self.game.open_panel("hop_console")


@choice_handler("call_shuttle")
def call_shuttle_confirmed(game):
    """The Captain's own call: urgent when the station is already at Red alert."""
    if not call_shuttle(game, "the Captain has ended the shift", urgent=alert_level(game.player_data)[0] == "Red",
                        caller=captain_caller(game.player_data["name"])):
        game.alert("Crew Shuttle", shuttle_call_blocked(game.player_data))


@choice_handler("recall_shuttle")
def recall_shuttle_confirmed(game):
    if not recall_shuttle(game):
        game.alert("Crew Shuttle", shuttle_recall_blocked(game.player_data))


def _player_is_captain(player_data):
    return player_data["subdepartment"] == "Captain"


def _reassign(game, member, job, handler):
    """Give member job through the choice handler named handler, asking first when the change calls for it."""
    args = {"crew_name": member["name"], "job": job}
    question = assignment_question(game, member, job)
    if question:
        game.ask("Confirm Reassignment", question, [("Yes", handler, args), ("No", None, None)])
    else:
        CHOICE_HANDLERS[handler](game, **args)


@register_panel("access_request", "Access Control", close_label="Exit")
def access_request_panel(game, state):
    job = state.get("job")
    request = pending_access_request(game.player_data)
    if request is not None and request["decide_at"] is not None:
        result = {"text": ACCESS_PENDING, "tone": "info"}
    elif job:
        result = {"text": f"{game.player_data['name']} → {job}",
                  "tone": "ok" if state.get("submitted") else None}
    else:
        result = {"text": "Select a job to request.", "tone": "info"}
    return {
        "jobs": REQUESTABLE_JOBS,
        "selected": job,
        "result": result,
        "feedback": current_feedback(state),
    }


@panel_action("access_request", "select")
def access_request_select(game, state, args):
    if args["job"] in REQUESTABLE_JOBS:
        state["job"] = args["job"]
        state["submitted"] = False


@panel_action("access_request")
def submit(game, state, args):
    """Put the picked job in as a request. The Head of Personnel answers on the clock, where nothing can be asked,
    so a Captain confirms giving up the post here."""
    job = state.get("job")
    if not job:
        set_feedback(state, "Select a job first.", "warn")
    elif _player_is_captain(game.player_data):
        game.ask("Confirm Reassignment", assignment_question(game, game.player_data, job),
                 [("Yes", "request_job", {"job": job}), ("No", None, None)])
    else:
        request_job(game, job)


@choice_handler("request_job")
def request_job(game, job):
    player_data = game.player_data
    player_data["access_request"] = new_access_request(
        job, player_data["name"], get_elapsed_seconds(player_data) + random.randint(*ACCESS_DECISION_SECONDS_RANGE))
    state = panel_state(game, "access_request")
    if state is not None:
        state["submitted"] = True
        set_feedback(state, f"Request for {job} submitted for HoP approval.", "info")


@register_panel("hop_console", "Access Control")
def hop_console_panel(game, state):
    request = pending_access_request(game.player_data)
    return {
        "request": f"{request['requester_name']} → {request['requested_job']}" if request else None,
        "feedback": current_feedback(state),
    }


def _answered(game, request):
    """Take an answered request off the console. A crew member's request is a duty done; the player's own is not."""
    del game.player_data["access_request"]
    if request["requester_name"] != game.player_data["name"]:
        record_duty_done(game.player_data)
    game.close_panel("hop_console")


@panel_action("hop_console")
def approve(game, state, args):
    request = pending_access_request(game.player_data)
    if request is None:
        set_feedback(state, "No pending request to approve.", "warn", seconds=None)
        return
    member = member_named(game, request["requester_name"])
    if member is None:
        del game.player_data["access_request"]
        set_feedback(state, "The requester is no longer on the station. Request cleared.", "bad", seconds=None)
        return
    _reassign(game, member, request["requested_job"], "approve_access_request")


@choice_handler("approve_access_request")
def approve_access_request(game, crew_name, job):
    """Grant crew_name's request for job, unless it was answered or its requester was lost while the question
    stood."""
    member = member_named(game, crew_name)
    request = pending_access_request(game.player_data)
    if member is None or request is None or (request["requester_name"], request["requested_job"]) != (crew_name, job):
        return
    _answered(game, request)
    _, solar_activated = change_job(game, member, job)
    game.alert("Access Control", f"Approved. {crew_name} is now {job}.{solar_suffix(solar_activated)}")


@panel_action("hop_console")
def deny(game, state, args):
    request = pending_access_request(game.player_data)
    if request is None:
        set_feedback(state, "No pending request to deny.", "warn", seconds=None)
        return
    _answered(game, request)
    game.alert("Access Control", f"Denied request for {request['requested_job']}.")


def _assignable_rows(game):
    """(name, label) rows; Captain NPCs (and the player) only for a Captain."""
    player = game.player_data
    player_is_captain = _player_is_captain(player)
    rows = []
    if player_is_captain:
        rows.append((player["name"], f"{player['name']} ({player['job']}) (YOU)"))
    for npc in game.station_crew:
        if not player_is_captain and npc["job"] == "Captain":
            continue
        rows.append((npc["name"], f"{npc['name']} ({npc['job']})"))
    return rows


def _assignable_jobs(player_data):
    return [job for job in JOBS if job != "Captain" or _player_is_captain(player_data)]


@register_panel("job_assignment", "Job Assignment", close_label="Exit")
def job_assignment_panel(game, state):
    rows = _assignable_rows(game)
    crew_name = state.get("crew_name")
    if crew_name not in {name for name, _ in rows}:
        crew_name = None
    job = state.get("job")

    if crew_name is not None:
        if job:
            result = {"text": f"{crew_name} → {job}", "tone": state.get("result_tone")}
        else:
            result = {"text": f"{crew_name} - select a job.", "tone": "info"}
    elif job:
        result = {"text": f"Select an NPC for {job}.", "tone": "info"}
    else:
        result = {"text": "Select an NPC and a job to confirm.", "tone": "info"}

    return {
        "rows": [{"name": name, "label": label} for name, label in rows],
        "jobs": _assignable_jobs(game.player_data),
        "crew_name": crew_name,
        "job": job,
        "result": result,
        "feedback": current_feedback(state),
    }


@panel_action("job_assignment")
def select_member(game, state, args):
    state["crew_name"] = args["name"]
    state["result_tone"] = None


@panel_action("job_assignment")
def select_job(game, state, args):
    if args["job"] in _assignable_jobs(game.player_data):
        state["job"] = args["job"]
        state["result_tone"] = None


@panel_action("job_assignment")
def assign(game, state, args):
    crew_name = state.get("crew_name")
    job = state.get("job")
    if crew_name is None or not job:
        set_feedback(state, "Select both an NPC and a job first.", "warn")
        return
    if crew_name not in {name for name, _ in _assignable_rows(game)}:
        set_feedback(state, "Invalid NPC selection.", "bad")
        return
    _reassign(game, member_named(game, crew_name), job, "assign_role")


@choice_handler("assign_role")
def assign_role(game, crew_name, job):
    """Give crew_name job from Job Assignment, and say so on the panel while it is still open."""
    member = member_named(game, crew_name)
    if member is None:
        return
    relieved, solar_activated = change_job(game, member, job)
    game.alert("Job Assignment", " ".join([f"{member['name']} is now {job_title(job)}."]
                                          + [f"{holder['name']} is now {job_title(RELIEVED_JOB)}."
                                             for holder in relieved]))

    if member is game.player_data or any(holder is game.player_data for holder in relieved):
        game.close_panel("job_assignment")
        return

    state = panel_state(game, "job_assignment")
    if state is None:
        return
    state["result_tone"] = "ok"
    feedback = f"Assigned {member['name']} as {job}."
    if is_jailed(member):
        feedback += " They take up the post when released."
    set_feedback(state, feedback + solar_suffix(solar_activated), "info")
