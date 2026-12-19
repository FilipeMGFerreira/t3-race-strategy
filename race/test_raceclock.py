import json
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Membership, Profile, Section, Workspace
from .raceclock import KEY, in_race_time
from .telegram import is_stale

HOUR = 3600


def feed(elapsed, periods=(), flag="Green", duration=24 * HOUR, **extra):
    return {
        "session": "Portimão | Race | 1000", "status": "Public live timing connected", "elapsed": elapsed,
        "duration": duration, "remaining": duration - elapsed, "flag": flag,
        "running": flag not in ("Red", "Finished"),
        "neutralizations": [{"from": begin, "to": end, "label": label} for begin, end, label in periods],
        "messages": [{"time": 650, "text": "Red flag"}, {"time": 1300, "text": "Green flag"}],
        "cars": [{"no": 248, "lapTimes": [{"no": 1, "time": 500, "seconds": 140}, {"no": 2, "time": 1400, "seconds": 900}],
                  "pits": [{"entry": 1500, "exit": 1630}],
                  "stints": [{"start": 0, "entry": 1500, "exit": 1630}, {"start": 1630, "driver": None}]}],
    } | extra


class RaceClockTests(TestCase):
    def setUp(self):
        self.engineer = get_user_model().objects.create_user("clock-engineer")
        Profile.ensure(self.engineer, Profile.Role.ENGINEER)
        self.space = Workspace.objects.create(name="Race", source=Workspace.Source.PORTIMAO)
        Membership.join(self.space, self.engineer)
        self.client.force_login(self.engineer)

    def see(self, snapshot):
        with patch("race.views.portimao_snapshot", return_value=snapshot):
            return self.client.get(reverse("timing", args=[self.space.pk])).json()

    def act(self, snapshot, action, **body):
        with patch("race.views.portimao_snapshot", return_value=snapshot):
            return self.client.post(reverse("race_clock", args=[self.space.pk]), {"action": action, **body},
                                    content_type="application/json")

    def test_without_stops_the_feed_is_untouched(self):
        snapshot = feed(2000)
        shown = self.see(snapshot)
        self.assertEqual({key: shown[key] for key in snapshot}, snapshot)
        self.assertEqual(shown["clock"], {"stopped": False, "reason": None, "manual": False, "lost": 0, "raceSeconds": None})

    def test_red_flag_stops_the_clock_until_green(self):
        for now in (700, 1100):
            red = self.see(feed(now, [(600, now, "Red")], "Red"))
            self.assertEqual((red["elapsed"], red["remaining"], red["running"]), (600, 24 * HOUR - 600, False))
            self.assertEqual((red["clock"]["stopped"], red["clock"]["reason"]), (True, "red"))
        # Behind the safety car it is not green yet.
        behind = self.see(feed(1150, [(600, 1100, "Red"), (1100, 1150, "SC")], "SC"))
        self.assertEqual((behind["elapsed"], behind["running"]), (600, False))
        before = feed(2000, [(600, 1100, "Red"), (1100, 1200, "SC")])
        green = self.see(before)
        self.assertEqual((green["elapsed"], green["remaining"], green["running"]), (1400, 24 * HOUR - 1400, True))
        self.assertEqual([lap["time"] for lap in green["cars"][0]["lapTimes"]], [500, 800])
        self.assertEqual(green["cars"][0]["pits"], [{"entry": 900, "exit": 1030}])
        self.assertEqual(green["cars"][0]["stints"][1], {"start": 1030, "driver": None})
        self.assertEqual([(item["time"], item["feedTime"]) for item in green["messages"]], [(600, 650), (700, 1300)])
        self.assertEqual(before["cars"][0]["pits"], [{"entry": 1500, "exit": 1630}], "The shared feed must not change")

    def test_a_safety_car_before_the_red_does_not_stop_the_clock(self):
        shown = self.see(feed(1000, [(400, 600, "SC"), (600, 800, "Red")]))
        self.assertEqual(shown["elapsed"], 800)

    def test_time_the_timekeeper_gave_back_is_not_added_twice(self):
        shown = self.see(feed(2000, [(600, 1200, "Red")], duration=24 * HOUR + 600))
        self.assertEqual((shown["elapsed"], shown["remaining"]), (1400, 24 * HOUR - 1400))

    def test_lost_time_counts_down_after_the_scheduled_end(self):
        """As in Q1 at Portimão on 19 December 2026: 90 minutes with two red flags."""
        reds = [(594, 1045, "Red"), (1646, 2001, "Red")]
        for now, left in ((5399, 807), (5400, 806), (5600, 606), (6206, 0), (6300, 0)):
            shown = self.see(feed(now, reds, duration=5400, remaining=max(0, 5400 - now)))
            self.assertEqual((shown["remaining"], shown["duration"]), (left, max(5400, now - 806)), now)

    def test_delayed_feed_keeps_its_age(self):
        shown = self.see(feed(2000, [(600, 1200, "Red")], clockAge=20, remaining=24 * HOUR - 2020))
        self.assertEqual((shown["elapsed"], shown["clockAge"], shown["remaining"]), (1400, 20, 24 * HOUR - 1420))

    def test_stop_resume_edit_and_automatic(self):
        self.assertEqual(self.act(feed(1000), "stop").json()["clock"]["reason"], "manual")
        self.act(feed(1050), "stop")  # A second press changes nothing.
        stopped = self.see(feed(1100))
        self.assertEqual((stopped["elapsed"], stopped["running"]), (1000, False))
        self.act(feed(1300), "resume")
        running = self.see(feed(1500))
        self.assertEqual((running["elapsed"], running["remaining"], running["running"]), (1200, 24 * HOUR - 1200, True))
        self.assertEqual(self.act(feed(1500), "edit", remaining=2 * HOUR).status_code, 200)
        edited = self.see(feed(1600))
        self.assertEqual((edited["remaining"], edited["clock"]["raceSeconds"]), (2 * HOUR - 100, 1200 + 2 * HOUR))
        red = self.see(feed(2000, [(1700, 2000, "Red")], "Red"))
        self.assertEqual(red["remaining"], 2 * HOUR - 200)
        self.act(feed(2100), "auto")
        self.assertEqual(self.see(feed(2200))["elapsed"], 2200)
        self.assertNotIn(KEY, self.client.get(reverse("state", args=[self.space.pk])).json()["sections"])

    def test_resume_by_hand_ends_only_this_red_flag(self):
        self.act(feed(900, [(600, 900, "Red")], "Red"), "resume")
        early = self.see(feed(1000, [(600, 1000, "Red")], "Red", running=True))
        self.assertEqual((early["elapsed"], early["clock"]["stopped"]), (700, False))
        second = self.see(feed(2100, [(600, 1100, "Red"), (2000, 2100, "Red")], "Red"))
        self.assertEqual((second["elapsed"], second["clock"]["reason"]), (1700, "red"))

    def test_a_manual_stop_holds_through_green(self):
        self.act(feed(500), "stop")
        shown = self.see(feed(2000, [(600, 1200, "Red")]))
        self.assertEqual((shown["elapsed"], shown["clock"]["reason"]), (500, "manual"))

    def test_changes_belong_to_one_session(self):
        self.act(feed(1000), "stop")
        self.assertTrue(self.see(feed(1100, session="Portimão | Race | 1004"))["clock"]["stopped"])
        self.assertFalse(self.see(feed(1100, session="Portimão | Race | 90000"))["clock"]["manual"])

    def test_rejected_changes(self):
        for body in ({}, {"remaining": -1}, {"remaining": "10"}, {"remaining": True}, {"remaining": 49 * HOUR}):
            self.assertEqual(self.act(feed(1000), "edit", **body).status_code, 400, body)
        self.assertEqual(self.act(feed(1000), "pause").status_code, 400)
        waiting = {"session": None, "elapsed": None, "cars": [], "messages": [], "neutralizations": []}
        self.assertEqual(self.act(waiting, "stop").status_code, 400)
        self.assertEqual(self.see(waiting)["elapsed"], None)
        guest = get_user_model().objects.create_user("clock-guest")
        Profile.ensure(guest, Profile.Role.GUEST)
        Membership.join(self.space, guest)
        self.client.force_login(guest)
        self.assertEqual(self.act(feed(1000), "stop").status_code, 403)
        self.assertFalse(Section.objects.filter(key=KEY).exists())

    def test_old_messages_stay_old_during_a_red_flag(self):
        shown = in_race_time(feed(5000, [(600, 5000, "Red")], "Red"), self.space)
        self.assertTrue(is_stale(shown, shown["messages"][0]))

    def test_driver_choice_and_race_length_in_the_shared_rules(self):
        script = """
const {driverOnCar, liveStints} = require("./race/assets/proposal.js");
const open = [{start:0, entry:4000, exit:4130, driver:"Ana"}, {start:4130}];
const pits = [{start:0, entry:4000, driver:"Ana"}];
const end = raceSeconds => liveStints({timing:{session:"s", elapsed:5000, stints:open}, edits:{}, raceSeconds}).rows.at(-1).finish;
process.stdout.write(JSON.stringify([driverOnCar(open), driverOnCar(open, {2:{driver:"Rui"}}),
  driverOnCar(open, {1:{stopAndGo:true}}), driverOnCar(pits, {2:{driver:"Rui"}}), driverOnCar([]), end(), end(80000)]));
"""
        result = subprocess.run([shutil.which("node"), "-e", script], cwd=Path(__file__).resolve().parents[1],
                                capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout), ["", "Rui", "Ana", "Rui", "", 86400, 80000])
