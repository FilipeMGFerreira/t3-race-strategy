from unittest.mock import patch

from django.db import OperationalError
from django.test import TestCase

from .livehistory import LiveHistory
from .models import LiveTimingCar
from .publictiming import SECOND, PublicSession
from .test_publictiming import COLUMNS, START, at, cells, passing


class Process:
    """One running copy of the app, which starts knowing nothing."""

    def __init__(self, seconds, passings=(), heat="Race", start=START):
        self.time = seconds
        self.session = PublicSession("Portimão", clock=lambda: self.time)
        self.history = LiveHistory("event", clock=lambda: self.time)
        row = cells(0, startnumber="248", name="T3", position="5", position_in_class="2")
        self.session.load([
            ["h_i", {"n": heat, "s": start, "e": at(86400), "f": 6, "q": at(seconds)}],
            ["r_i", {"l": {"h": [{"n": name, "c": ""} for name in COLUMNS]}, "r": row}],
            ["t_i", {"d": list(passings)}]], at(seconds))
        self.history.sync(self.session)

    def tell(self, handle, data, seconds):
        self.time = seconds
        self.session.ingest(handle, data)

    def lap(self, seconds, duration=150):
        self.tell("r_c", cells(0, lastRoundTime=str(duration * SECOND), State=f"E{at(seconds + duration)}"), seconds)

    def sync(self, seconds=None):
        self.time = seconds or self.time + 60
        self.history.sync(self.session)

    @property
    def car(self):
        return self.session.snapshot()["cars"][0]

    @property
    def lap_times(self):
        return [(lap["no"], lap["time"]) for lap in self.car["lapTimes"]]


class LiveHistoryTests(TestCase):
    def test_a_restart_keeps_laps_stops_and_stints(self):
        first = Process(0, [passing(248, 0)])
        first.lap(150)
        first.lap(300)
        first.tell("t_p", [passing(248, 440, -68500, -1, True)], 440)
        first.tell("t_p", [passing(248, 560, 404000, 0, True)], 560)
        first.lap(700, 400)
        first.sync()
        before = first.car
        second = Process(800, [passing(248, 760, 1616430, 1)])
        for key in ("laps", "lapTimes", "pits", "stints", "startPos", "stintPos", "stintClassPos"):
            self.assertEqual(second.car[key], before[key], key)
        self.assertEqual(second.session.snapshot()["session"], first.session.snapshot()["session"])
        second.lap(850)
        self.assertEqual(second.lap_times, [(1, 150), (2, 300), (3, 700), (4, 850)])

    def test_a_lap_estimated_on_connecting_does_not_replace_the_exact_one(self):
        first = Process(0)
        first.lap(150)
        first.sync(160)
        second = Process(240)
        # In a later sector, the page expects this car 45 seconds later than it did at the line.
        second.session.load([["r_i", {
            "l": {"h": [{"n": name, "c": ""} for name in COLUMNS]},
            "r": cells(0, startnumber="248", position="5", lastRoundTime=str(150 * SECOND), State=f"E{at(345)}")}]])
        self.assertEqual(second.lap_times, [(1, 150)])
        # The same, when the page is read before the stored history.
        LiveTimingCar.objects.all().delete()
        third = Process(240)
        third.session.load([["r_i", {
            "l": {"h": [{"n": name, "c": ""} for name in COLUMNS]},
            "r": cells(0, startnumber="248", position="5", lastRoundTime=str(150 * SECOND), State=f"E{at(345)}")}]])
        self.assertEqual(third.lap_times, [(1, 195)])
        state = {"start": None, "pits": [], "laps": [[1, at(170), 150 * SECOND, 1, 0, None]]}
        third.session.restore(("Race", START), {248: state})
        self.assertEqual(third.lap_times, [(1, 170)])
        first.lap(300)
        first.sync()
        third.sync(330)
        self.assertEqual(third.lap_times, [(1, 150), (2, 300)])

    def test_a_stop_that_ends_during_the_restart_is_closed(self):
        first = Process(0, [passing(248, 0)])
        first.tell("t_p", [passing(248, 440, -68500, -1, True)], 440)
        first.sync()
        second = Process(700, [passing(248, 650, 1616430, 1)])
        self.assertEqual(second.car["pits"], [{"entry": 440, "exit": 650}])

    def test_a_restart_during_a_stop_keeps_its_entry(self):
        first = Process(0, [passing(248, 0)])
        first.tell("t_p", [passing(248, 440, -68500, -1, True)], 440)
        first.sync()
        second = Process(600, [passing(248, 446, 225500, -1, True)])
        self.assertEqual(second.car["pits"], [{"entry": 440}])
        second.tell("t_p", [passing(248, 620, 404000, 0, True)], 620)
        self.assertEqual(second.car["pits"], [{"entry": 440, "exit": 620}])

    def test_two_processes_fill_each_others_gaps(self):
        web, worker = Process(0, [passing(248, 0)]), Process(0, [passing(248, 0)])
        web.lap(150)
        web.sync(160)
        worker.lap(300)
        worker.sync(310)
        web.lap(450)
        web.sync(460)
        self.assertEqual(web.lap_times, [(1, 150), (2, 300), (3, 450)])
        self.assertEqual(LiveTimingCar.objects.count(), 1)
        self.assertEqual(Process(470).lap_times, web.lap_times)

    def test_each_heat_has_its_own_history(self):
        first = Process(0, heat="Q1")
        first.lap(150)
        first.sync()
        self.assertEqual(Process(160, heat="Q2").lap_times, [])
        self.assertEqual(Process(7300, heat="Q1", start=at(7200)).lap_times, [])
        # A start corrected by a moment is still the same heat.
        again = Process(170, heat="Q1", start=START + 2 * SECOND)
        self.assertEqual(len(again.lap_times), 1)
        self.assertEqual(again.session.snapshot()["session"], first.session.snapshot()["session"])

    def test_only_changed_cars_are_written_and_not_on_every_message(self):
        process = Process(0)
        process.lap(150)
        process.sync(160)
        with self.assertNumQueries(0):
            process.sync(165)
            process.sync(180)
        process.lap(300)
        process.sync(310)
        self.assertEqual(len(LiveTimingCar.objects.get().state["laps"]), 2)

    def test_a_database_problem_does_not_stop_timing(self):
        process = Process(0)
        process.lap(150)
        with patch.object(LiveHistory, "rows", side_effect=OperationalError("locked")), \
                patch("race.livehistory.connection"), patch("builtins.print") as report:
            process.sync(160)
            process.sync(175)
        report.assert_called_once()
        self.assertEqual(process.lap_times, [(1, 150)])
        process.sync(190)
        self.assertEqual(LiveTimingCar.objects.count(), 1)
