"""Access requests: a request to change jobs, waiting on the Head of Personnel.

player_data["access_request"], while there is one, holds requested_job, requester_name and decide_at: the game second
the NPC Head of Personnel answers the player's own request at, or None for a crew member's request waiting on the
player as Head of Personnel.
"""


def pending_access_request(player_data):
    """The access request waiting for the Head of Personnel, or None."""
    return player_data.get("access_request")


def new_access_request(requested_job, requester_name, decide_at=None):
    return {"requested_job": requested_job, "requester_name": requester_name, "decide_at": decide_at}
