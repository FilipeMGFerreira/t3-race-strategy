"""The race clock of one workspace: the feed's clock without the time the race was stopped.

By default a red flag stops the clock and the next green flag starts it again. The stops come from the
flag history in each snapshot, so they survive a restart. Engineers can also stop and resume the clock or
set the remaining time. Those changes are stored with the feed time at which they were made.
"""
import json

from django.db import transaction

from .models import Section, Workspace

KEY = "race-clock-v1"
PLAN_KEY = "portimao-24h-plan-v1"
ACTIONS = ("stop", "resume", "edit", "auto")
MAX_REMAINING = 48 * 3600
JOINED = 5  # Seconds. The flag list and the current flag can disagree by a moment about a change.
SAME_START = 600


class ClockError(ValueError):
    """The clock cannot be changed now."""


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


def red_stops(snapshot):
    """Feed times from each red flag to the next green one. The last is open while the race is stopped."""
    stops, joined = [], False
    for period in sorted(snapshot.get("neutralizations") or [], key=lambda period: period["from"]):
        if joined and period["from"] - stops[-1][1] <= JOINED:
            stops[-1][1] = max(stops[-1][1], period["to"])  # Still not green, such as SC straight after red.
        elif period["label"] == "Red":
            stops.append([period["from"], period["to"]])
            joined = True
        else:
            joined = False
    if (stops and snapshot.get("flag") not in (None, "Green", "Finished")
            and stops[-1][1] >= snapshot["elapsed"] - JOINED):
        stops[-1][1] = None
    return stops


def manual_stops(actions, now):
    """The stops made by hand, and the moments at which the clock was resumed by hand."""
    stops, resumes = [], []
    for action in actions:
        if action["at"] > now:
            continue  # A replay was moved back to before this change.
        running = not stops or stops[-1][1] is not None
        if action["do"] == "stop" and running:
            stops.append([action["at"], None])
        elif action["do"] == "resume":
            resumes.append(action["at"])
            if not running:
                stops[-1][1] = action["at"]
    return stops, resumes


class RaceClock:
    def __init__(self, snapshot, state, planned=None):
        self.now = feed_now(snapshot)
        self.state = state
        actions = state.get("actions", [])
        manual, resumes = manual_stops(actions, self.now)
        reds = red_stops(snapshot)
        for stop in reds:
            early = next((at for at in resumes if stop[0] <= at and (stop[1] is None or at < stop[1])), None)
            if early is not None:
                stop[1] = early
        self.reason = ("manual" if manual and manual[-1][1] is None
                       else "red" if reds and reds[-1][1] is None else None)
        self.stops = []
        for begin, end in sorted(([begin, self.now if end is None else min(end, self.now)]
                                  for begin, end in manual + reds), key=lambda stop: stop[0]):
            if self.stops and begin <= self.stops[-1][1]:
                self.stops[-1][1] = max(self.stops[-1][1], end)
            elif end > begin or self.reason:
                self.stops.append([begin, end])
        end = state.get("end")
        self.edited = end["seconds"] if end and end["at"] <= self.now else None
        self.manual = self.edited is not None or any(action["at"] <= self.now for action in actions)
        self.elapsed = self.race_time(self.now)
        self.remaining = self.time_left(snapshot, planned)

    @property
    def lost(self):
        return sum(end - begin for begin, end in self.stops)

    def race_time(self, at):
        if at is None:
            return None
        return at - sum(min(end, at) - begin for begin, end in self.stops if at > begin)

    def time_left(self, snapshot, planned):
        if self.edited is not None:
            return max(0, self.edited - self.elapsed)
        if not self.stops:
            return snapshot.get("remaining")
        remaining = snapshot.get("remaining")
        # At the scheduled end the feed stays at zero, while the time lost is still to be raced.
        length = self.now + remaining if remaining else snapshot.get("duration")
        if length is None:
            return remaining
        # A timekeeper may already have moved the end by the time lost. Do not add that time twice.
        planned = planned or 24 * 3600
        length = min(length, length - self.lost, key=lambda seconds: abs(seconds - planned))
        return max(0, length - self.elapsed)

    def summary(self):
        return {"stopped": self.reason is not None, "reason": self.reason, "manual": self.manual,
                "lost": self.lost, "raceSeconds": self.edited}


def stored_state(space, snapshot):
    value = Section.objects.filter(workspace=space, key=KEY).values_list("value", flat=True).first()
    state = json.loads(value) if value else {}
    return state if same_session(state.get("session", ""), session_identity(snapshot.get("session"))) else {}


def planned_seconds(space):
    value = Section.objects.filter(workspace=space, key=PLAN_KEY).values_list("value", flat=True).first()
    try:
        return float(json.loads(value)["config"]["hours"]) * 3600 if value else None
    except (ValueError, KeyError, TypeError):
        return None


def read_clock(space, snapshot):
    state = stored_state(space, snapshot)
    return RaceClock(snapshot, state, planned_seconds(space) if state or red_stops(snapshot) else None)


def in_race_time(snapshot, space):
    """A copy of the feed's snapshot with every time on the race clock. The feed's own stays as it is."""
    if snapshot is None or feed_now(snapshot) is None:
        return snapshot
    clock = read_clock(space, snapshot)
    result = dict(snapshot, clock=clock.summary())
    if clock.edited is not None:
        result.update(duration=clock.edited, remaining=clock.remaining)
    if not clock.stops:
        return result
    age = snapshot.get("clockAge") or 0 if snapshot.get("running") and not clock.reason else 0
    result.update(elapsed=max(0, clock.elapsed - age), remaining=clock.remaining)
    if clock.remaining is not None:
        result["duration"] = clock.elapsed + clock.remaining
    if clock.reason:
        result.update(running=False, clockAge=0)

    def moved(entry, *names):
        return entry | {name: clock.race_time(entry[name]) for name in names if entry.get(name) is not None}

    result["messages"] = [moved(message, "time") | {"feedTime": message.get("time")}
                          for message in snapshot.get("messages") or []]
    result["feedElapsed"] = snapshot["elapsed"]
    result["neutralizations"] = [moved(period, "from", "to") for period in snapshot.get("neutralizations") or []]
    result["cars"] = [car | {
        "lapTimes": [moved(lap, "time") for lap in car.get("lapTimes") or []],
        "pits": [moved(pit, "entry", "exit") for pit in car.get("pits") or []],
        "stints": [moved(stint, "start", "entry", "exit") for stint in car.get("stints") or []],
    } for car in snapshot.get("cars") or []]
    return result


def change_clock(space, snapshot, action, user, remaining=None):
    """Apply one engineer's change. Repeating a change that is already in effect does nothing."""
    if action not in ACTIONS:
        raise ClockError("Choose a clock action.")
    if action == "edit" and (type(remaining) not in (int, float) or not 0 <= remaining <= MAX_REMAINING):
        raise ClockError("Enter a remaining time up to 48 hours.")
    if snapshot is None or feed_now(snapshot) is None or not snapshot.get("session"):
        raise ClockError("The race clock has not started yet.")
    with transaction.atomic():
        Workspace.objects.select_for_update().get(pk=space.pk)
        clock = read_clock(space, snapshot)
        # A change made in a replay replaces the ones that were still ahead.
        state = {"session": session_identity(snapshot["session"]),
                 "actions": [entry for entry in clock.state.get("actions", []) if entry["at"] <= clock.now]}
        if clock.edited is not None:
            state["end"] = clock.state["end"]
        if action == "auto":
            state = {}
        elif action == "edit":
            state["end"] = {"at": clock.now, "seconds": max(1, clock.elapsed + remaining)}
        elif (action == "stop") == (clock.reason is not None):
            return
        else:
            state["actions"].append({"at": clock.now, "do": action})
        section, created = Section.objects.get_or_create(
            workspace=space, key=KEY, defaults={"value": json.dumps(state), "updated_by": user})
        if not created:
            section.value = json.dumps(state)
            section.revision += 1
            section.updated_by = user
            section.save(update_fields=["value", "revision", "updated_by", "updated_at"])
