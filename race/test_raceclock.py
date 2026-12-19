import json
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Membership, Profile, Section, Workspace
from .raceclock import KEY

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

    def test_the_feed_is_shown_as_it_is_also_after_a_red_flag(self):
        for snapshot in (feed(2000), feed(1100, [(600, 1100, "Red")], "Red"), feed(2000, [(600, 1100, "Red")])):
            shown = self.see(snapshot)
            self.assertEqual({key: shown[key] for key in snapshot}, snapshot)
            self.assertEqual(shown["clock"], {"raceSeconds": None})

    def test_edit_and_back_to_automatic(self):
        answer = self.act(feed(1500), "edit", remaining=2 * HOUR)
        self.assertEqual(answer.json()["clock"], {"raceSeconds": 1500 + 2 * HOUR})
        edited = self.see(feed(1600))
        self.assertEqual((edited["elapsed"], edited["remaining"], edited["duration"]), (1600, 2 * HOUR - 100, 1500 + 2 * HOUR))
        delayed = self.see(feed(1600, clockAge=20))
        self.assertEqual((delayed["elapsed"], delayed["remaining"]), (1600, 2 * HOUR - 120))
        self.assertEqual(self.see(feed(20000))["remaining"], 0)
        self.assertIsNone(self.see(feed(1000))["clock"]["raceSeconds"], "A replay moved back to before the change")
        self.act(feed(1700), "edit", remaining=HOUR)
        self.assertEqual(self.see(feed(1700))["remaining"], HOUR)
        self.act(feed(2100), "auto")
        self.assertEqual(self.see(feed(2200))["remaining"], 24 * HOUR - 2200)
        self.assertNotIn(KEY, self.client.get(reverse("state", args=[self.space.pk])).json()["sections"])

    def test_a_change_belongs_to_one_session(self):
        self.act(feed(1000), "edit", remaining=HOUR)
        self.assertEqual(self.see(feed(1100, session="Portimão | Race | 1004"))["remaining"], HOUR - 100)
        self.assertIsNone(self.see(feed(1100, session="Portimão | Race | 90000"))["clock"]["raceSeconds"])

    def test_stops_stored_by_an_earlier_version_are_ignored(self):
        Section.objects.create(workspace=self.space, key=KEY, value=json.dumps(
            {"session": "Portimão | Race | 1000", "actions": [{"at": 500, "do": "stop"}]}))
        self.assertEqual(self.see(feed(2000))["remaining"], 24 * HOUR - 2000)

    def test_rejected_changes(self):
        for body in ({}, {"remaining": -1}, {"remaining": "10"}, {"remaining": True}, {"remaining": 49 * HOUR}):
            self.assertEqual(self.act(feed(1000), "edit", **body).status_code, 400, body)
        self.assertEqual(self.act(feed(1000), "stop").status_code, 400)
        waiting = {"session": None, "elapsed": None, "cars": [], "messages": [], "neutralizations": []}
        self.assertEqual(self.act(waiting, "edit", remaining=HOUR).status_code, 400)
        self.assertEqual(self.see(waiting)["elapsed"], None)
        guest = get_user_model().objects.create_user("clock-guest")
        Profile.ensure(guest, Profile.Role.GUEST)
        Membership.join(self.space, guest)
        self.client.force_login(guest)
        self.assertEqual(self.act(feed(1000), "edit", remaining=HOUR).status_code, 403)
        self.assertFalse(Section.objects.filter(key=KEY).exists())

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
