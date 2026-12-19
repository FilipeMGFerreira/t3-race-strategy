"""Keep the laps and stops of the public timing page, which does not send them again after a restart."""
import json
import time

from django.db import Error, close_old_connections, connection, transaction

from .models import LiveTimingCar
from .publictiming import SAME_HEAT

SAVE_SECONDS = 10


class LiveHistory:
    """Shares one event's history between the processes that follow it, through the database."""

    def __init__(self, event, clock=time.monotonic):
        self.event = event
        self.clock = clock
        self.heat = None
        self.saved = {}
        self.due = 0
        self.problem = ""

    def sync(self, session):
        """Restore a heat when it is first seen, then save the cars that changed."""
        heat, states = session.history_states()
        if heat is None or self.clock() < self.due and (heat == self.heat or self.problem):
            return
        self.due = self.clock() + SAVE_SECONDS
        close_old_connections()
        try:
            if heat != self.heat:
                stored = list(self.rows(heat))
                if stored:
                    heat = heat[0], stored[0].start
                session.restore(heat, {row.number: row.state for row in stored})
                self.heat, self.saved = heat, {}
                _heat, states = session.history_states()
            changed = {number: state for number, state in states.items()
                       if self.saved.get(number) != json.dumps(state)}
            if changed:
                self.save(session, changed)
            self.problem = ""
        except Error as error:
            connection.close()
            problem = f"Live timing history is not being saved. {type(error).__name__}: {error}"
            if problem != self.problem:
                print(problem, flush=True)
            self.problem = problem

    def rows(self, heat):
        name, start = heat
        return LiveTimingCar.objects.filter(
            event=self.event, heat=name[:200], start__range=(start - SAME_HEAT, start + SAME_HEAT)).order_by("start")

    def save(self, session, changed):
        with transaction.atomic():
            stored = {row.number: row for row in self.rows(self.heat).select_for_update().filter(number__in=changed)}
            # Another process may have seen laps that this one missed.
            session.restore(self.heat, {number: row.state for number, row in stored.items()})
            heat, states = session.history_states()
            if heat != self.heat:
                return
            states = {number: states[number] for number in changed}
            for number, state in states.items():
                row = stored.get(number)
                if row is None:
                    LiveTimingCar.objects.create(event=self.event, heat=heat[0][:200], start=heat[1],
                                                 number=number, state=state)
                elif row.state != state:
                    row.state = state
                    row.save(update_fields=["state", "updated_at"])
        self.saved.update({number: json.dumps(state) for number, state in states.items()})
