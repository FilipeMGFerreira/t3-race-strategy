"""The remaining time of one workspace: what the timing reports, unless an engineer sets another.

A set time is stored as the moment of the feed's clock at which the race ends, so it counts down by itself.
"""
import json

from django.db import transaction

from .models import Section, Workspace

KEY = "race-clock-v1"
ACTIONS = ("edit", "auto")
MAX_REMAINING = 48 * 3600
SAME_START = 600


class ClockError(ValueError):
    """The remaining time cannot be changed now."""


def session_identity(session):
    """The provider may revise the scheduled end, the fifth part, without starting a new session."""
    return " | ".join(str(session or "").split(" | ")[:4])


def same_session(one, other):
    """The start at the end of a public timing session can be corrected by a moment."""
    if one == other:
        return True
    name, _separator, start = one.rpartition(" | ")
    other_name, _separator, other_start = other.rpartition(" | ")
    return (bool(name) and name == other_name and start.isdigit() and other_start.isdigit()
            and abs(int(start) - int(other_start)) <= SAME_START)


def feed_now(snapshot):
    elapsed = snapshot.get("elapsed")
    if elapsed is None:
        return None
    return elapsed + (snapshot.get("clockAge") or 0 if snapshot.get("running") else 0)


def edited_end(space, snapshot):
    """When the race ends on the feed's clock according to an engineer, or None."""
    value = Section.objects.filter(workspace=space, key=KEY).values_list("value", flat=True).first()
    state = json.loads(value) if value else {}
    end = state.get("end")
    if not end or not same_session(state.get("session", ""), session_identity(snapshot.get("session"))):
        return None
    # A replay can be moved back to before this change.
    return end["seconds"] if end["at"] <= feed_now(snapshot) else None


def with_clock(snapshot, space):
    """A copy of the feed's snapshot with the remaining time to show. The feed's own stays as it is."""
    if snapshot is None or feed_now(snapshot) is None:
        return snapshot
    end = edited_end(space, snapshot)
    result = dict(snapshot, clock={"raceSeconds": end})
    if end is not None:
        result.update(duration=end, remaining=max(0, end - feed_now(snapshot)))
    return result


def change_clock(space, snapshot, action, user, remaining=None):
    """Set the remaining time, or give it back to the timing."""
    if action not in ACTIONS:
        raise ClockError("Choose a clock action.")
    if action == "edit" and (type(remaining) not in (int, float) or not 0 <= remaining <= MAX_REMAINING):
        raise ClockError("Enter a remaining time up to 48 hours.")
    if snapshot is None or feed_now(snapshot) is None or not snapshot.get("session"):
        raise ClockError("The race clock has not started yet.")
    now = feed_now(snapshot)
    state = {} if action == "auto" else {
        "session": session_identity(snapshot["session"]), "end": {"at": now, "seconds": max(1, now + remaining)}}
    with transaction.atomic():
        Workspace.objects.select_for_update().get(pk=space.pk)
        section, created = Section.objects.get_or_create(
            workspace=space, key=KEY, defaults={"value": json.dumps(state), "updated_by": user})
        if not created:
            section.value = json.dumps(state)
            section.revision += 1
            section.updated_by = user
            section.save(update_fields=["value", "revision", "updated_by", "updated_at"])
