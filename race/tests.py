import json
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Invitation, Membership, Section, Workspace

KEY = "portimao-24h-plan-v1"


class WorkspaceTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(username="engineer-one")
        self.colleague = User.objects.create_user(username="engineer-two")
        self.space = Workspace.objects.create(name="T3 Practice", source="simulation",
                                               started_at=timezone.now()-timedelta(seconds=30))
        self.private = Workspace.objects.create(name="Private Replay", source="simulation")
        Membership.objects.create(workspace=self.space, user=self.owner, role="owner")
        Membership.objects.create(workspace=self.private, user=self.colleague, role="owner")
        self.client.force_login(self.owner)

    def save(self, value, revision=0, client=None):
        return (client or self.client).post(reverse("state", args=[self.space.pk]),
            {"key": KEY, "value": json.dumps(value), "revision":revision},
            content_type="application/json")

    def test_isolation_for_dashboard_timing_and_state(self):
        for endpoint in ("dashboard", "timing", "state"):
            route = reverse(endpoint, args=[self.private.pk])
            self.assertEqual(self.client.get(route).status_code, 404)
            self.assertEqual(Client().get(route).status_code, 302)
        self.assertEqual(self.client.post(reverse("state", args=[self.private.pk]),
                                          {}, content_type="application/json").status_code, 404)

    def test_independent_replays_and_restart(self):
        other = Client()
        other.force_login(self.colleague)
        original = self.client.get(reverse("timing", args=[self.space.pk])).json()
        separate = other.get(reverse("timing", args=[self.private.pk])).json()
        self.assertGreater(original["elapsed"], separate["elapsed"]+800)
        self.assertNotEqual(original["session"], separate["session"])
        self.assertEqual(self.client.post(reverse("restart", args=[self.space.pk])).status_code, 302)
        restarted = self.client.get(reverse("timing", args=[self.space.pk])).json()
        self.assertLess(restarted["elapsed"], 10)
        self.assertNotEqual(restarted["session"], original["session"])

    def test_shared_edits_and_stale_revision(self):
        Membership.objects.create(workspace=self.space,user=self.colleague,role="editor")
        self.assertEqual(self.save({"config": {"fuel": 35}}).json(), {"revision":1})
        other = Client()
        other.force_login(self.colleague)
        state_url = reverse("state", args=[self.space.pk])
        record = other.get(state_url).json()["sections"][KEY]
        self.assertEqual(json.loads(record["value"]), {"config":{"fuel":35}})
        self.assertEqual(self.save({"config":{"fuel":37}},revision=1,client=other).status_code, 200)
        self.assertEqual(self.save({},revision=1).status_code, 409)
        self.assertEqual(self.client.get(state_url).json()["sections"][KEY]["editor"], self.colleague.username)

    def test_viewer_writes_and_csrf_are_rejected(self):
        Membership.objects.create(workspace=self.space,user=self.colleague,role="viewer")
        other = Client()
        other.force_login(self.colleague)
        self.assertEqual(other.get(reverse("dashboard", args=[self.space.pk])).status_code, 200)
        self.assertEqual(self.save({},client=other).status_code, 403)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.owner)
        self.assertEqual(self.save({},client=strict).status_code, 403)

    def test_invite_is_single_use_and_assigns_access(self):
        token = "A"*43
        with patch("race.views.secrets.token_urlsafe", return_value=token):
            self.assertEqual(self.client.post(reverse("invite", args=[self.space.pk]),{"role":"editor"}).status_code, 200)
        self.assertFalse(Invitation.objects.filter(digest=token).exists())
        other = Client()
        join_url = reverse("accept", args=[token])
        response = other.post(join_url, {
            "username":"new-engineer", "password1":"Practice-Only-462!", "password2":"Practice-Only-462!",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Membership.objects.get(workspace=self.space,user__username="new-engineer").role,"editor")
        self.assertEqual(Client().get(join_url).status_code, 404)

    def test_workspace_name_is_escaped_in_dashboard_bootstrap(self):
        self.space.name = "</script><script>alert(1)</script>"
        self.space.save()
        response = self.client.get(reverse("dashboard",args=[self.space.pk]))
        self.assertNotContains(response,self.space.name)
        self.assertContains(response,"\\u003c/script\\u003e")

    def test_sign_in_with_password_and_sign_out(self):
        self.owner.set_password("Practice-Only-462!")
        self.owner.save()
        visitor = Client()
        route = reverse("login")
        invalid = visitor.post(route, {"username":self.owner.username,"password":"invalid"})
        self.assertContains(invalid,"Please enter a correct username and password")
        valid = visitor.post(route, {"username":self.owner.username,"password":"Practice-Only-462!"})
        self.assertRedirects(valid, reverse("workspaces"))
        self.assertEqual(visitor.get(reverse("dashboard", args=[self.space.pk])).status_code, 200)
        visitor.post(reverse("logout"))
        self.assertEqual(visitor.get(reverse("dashboard", args=[self.space.pk])).status_code, 302)

    def test_shanghai_workspace_uses_provider_snapshot(self):
        self.space.source = Workspace.Source.SHANGHAI
        self.space.save(update_fields=["source"])
        url = reverse("timing", args=[self.space.pk])
        dashboard = self.client.get(reverse("dashboard", args=[self.space.pk]))
        self.assertContains(dashboard, '"mode": "shanghai"')
        self.assertContains(dashboard, "https://livetiming.getraceresults.com/demo#screen-results")
        timing = {
            "status":"TeamStream connected", "name":"Shanghai fixture",
            "cars":[{"no":45,"laps":1}], "elapsed":100,
        }
        with patch("race.views.shanghai_snapshot", return_value=timing) as connector:
            self.assertEqual(self.client.get(url).json(), timing)
            self.client.force_login(self.colleague)
            self.assertEqual(self.client.get(url).status_code, 404)
        connector.assert_called_once()

    def test_each_workspace_keeps_its_own_car(self):
        created = self.client.post(reverse("workspaces"), {
            "name": "Car 19", "source": "simulation", "car_number": 19,
        })
        self.assertEqual(created.status_code, 302)
        space = Workspace.objects.get(name="Car 19")
        self.assertEqual(space.car_number, 19)
        self.assertEqual(Section.objects.get(workspace=space, key="portimao-team-number-v1").value, "19")
        self.assertContains(self.client.get(reverse("board", args=[space.pk])), '"car": 19')
        desk = self.client.get(reverse("dashboard", args=[space.pk]))
        self.assertContains(desk, '"portimao-team-number-v1"')
        self.assertContains(desk, '"value": "19"')
        self.space.car_number = 45
        self.space.save(update_fields=["car_number"])
        own = self.client.get(reverse("board", args=[self.space.pk]))
        self.assertContains(own, '"car": 45')
        self.assertNotContains(own, '"car": 19')

    def test_pit_tv_is_member_only(self):
        route = reverse("board", args=[self.space.pk])
        page = self.client.get(route)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, reverse("timing", args=[self.space.pk]))
        self.assertContains(page, "Pit TV")
        self.assertContains(page, "Next in the car")
        self.assertEqual(self.client.get(reverse("board", args=[self.private.pk])).status_code, 404)
        self.assertEqual(Client().get(route).status_code, 302)

    def test_replay_start_positions_keep_race_order(self):
        from race.replay import ROSTER, PortimaoReplay
        snap = PortimaoReplay().snapshot(0)
        by_no = {car["no"]: car for car in snap["cars"]}
        class_index = {}
        for index, (number, _name, category) in enumerate(ROSTER):
            class_index[category] = class_index.get(category, 0) + 1
            car = by_no[number]
            self.assertEqual(car["startPos"], index + 1)
            self.assertEqual(car["startClassPos"], class_index[category])
            self.assertIn("leader", car)
            self.assertIn("laps", car)
        self.assertEqual(by_no[248]["pos"], 8)
        self.assertEqual(by_no[248]["startPos"], 1)
        self.assertEqual(by_no[248]["stintPos"], by_no[248]["pos"])
        self.assertEqual(by_no[248]["stintClassPos"], by_no[248]["classPos"])
        later = PortimaoReplay().snapshot(400 / 30)
        moved = {car["no"]: car for car in later["cars"]}[248]
        self.assertEqual(moved["stintPos"], 8)
        self.assertLess(moved["pos"], moved["stintPos"])
        self.assertEqual(moved["stintClassPos"], by_no[248]["classPos"])
        self.assertLess(moved["classPos"], moved["stintClassPos"])

    def test_teamstream_records_first_position_and_keeps_latest(self):
        from race.teamstream import TimingSession
        session = TimingSession()
        session.session = ("Event", "Track", "Race", "", "")
        session.loops = {"L": ("", 1, False)}
        session.enrolled[7] = {"team": "Ace", "category": "C1", "drivers": {"1": "Ada"}, "solo": None}
        session.events["early"] = {"stamp": 5000, "no": 7, "loop": "L", "lap": 1, "pos": 5, "classPos": 3,
                                    "seconds": 100.0, "driver": "1"}
        session.events["late"] = {"stamp": 15000, "no": 7, "loop": "L", "lap": 2, "pos": 2, "classPos": 1,
                                   "seconds": 90.0, "driver": "1"}
        car = session.snapshot()["cars"][0]
        self.assertEqual(car["pos"], 2)
        self.assertEqual(car["classPos"], 1)
        self.assertEqual(car["startPos"], 5)
        self.assertEqual(car["startClassPos"], 3)
        self.assertEqual(car["stintPos"], 5)
        self.assertEqual(car["stintClassPos"], 3)

    def test_live_proposal_pit_call_moves_after_a_stop(self):
        node = shutil.which("node")
        self.assertIsNotNone(node, "Node is required to check the pit-call copy")
        script = r"""
const {nextPitCall, defaults, newStops} = require("./race/assets/proposal.js");
const stops = newStops(defaults);
const early = nextPitCall({settings:defaults, stops, alternate:null, edits:{}, inPits:false, timing:{
  session:"s-248", elapsed:600, stints:[{start:0, driver:"Driver 1"}], lapTimes:[]}});
const done = nextPitCall({settings:defaults, stops, alternate:null, edits:{}, inPits:false, timing:{
  session:"s-248", elapsed:5000, lapTimes:[],
  stints:[{start:0, entry:4000, exit:4200, driver:"Driver 1"}, {start:4200, driver:"Driver 2"}]}});
const finished = nextPitCall({settings:defaults, stops, alternate:null, edits:{}, inPits:false, timing:{
  session:"s-248", elapsed:24*3600, stints:[{start:0, driver:"Driver 1"}], lapTimes:[]}});
const pitted = nextPitCall({settings:defaults, stops, alternate:null, edits:{}, inPits:true, timing:{
  session:"s-248", elapsed:4300, lapTimes:[],
  stints:[{start:0, entry:4000, driver:"Driver 1"}]}});
const assigned = {...defaults, stintDrivers:{1:"Driver 5"}};
const open = {session:"s-248", elapsed:600, stints:[{start:0, driver:"Driver 1"}], lapTimes:[]};
const planned = nextPitCall({settings:assigned, stops:newStops(assigned), alternate:null, edits:{}, inPits:false, timing:open});
const alternative = nextPitCall({settings:defaults, stops, edits:{}, inPits:false, timing:open, alternate:{
  view:"alternate", stints:[
    {driver:"Driver 1", start:0, finish:4000, stop:{kind:"long", tyres:true, brakes:true, extra:30}},
    {driver:"Driver 4", start:4300, finish:8000, stop:{kind:"short", tyres:false, brakes:false, extra:0}}
  ]}});
const blocked = nextPitCall({settings:defaults, stops, alternate:null, edits:{}, inPits:false, timing:{
  session:"s-248", elapsed:1200, lapTimes:[],
  stints:[{start:0, entry:500, exit:700, driver:"Driver 1"}, {start:700, driver:"Driver 2"}]}});
process.stdout.write(JSON.stringify({early, done, finished, pitted, planned, alternative, blocked}));
"""
        result = subprocess.run([node, "-e", script], cwd=Path(__file__).resolve().parents[1],
                                capture_output=True, text=True, check=True)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["early"]["state"], "pit")
        self.assertGreater(payload["early"]["timeLeft"], 0)
        self.assertTrue(payload["early"]["driver"])
        self.assertGreater(payload["done"]["target"], payload["early"]["target"])
        self.assertEqual(payload["finished"]["state"], "none")
        self.assertIsNone(payload["finished"]["timeLeft"])
        self.assertIn("Race duration", payload["finished"]["message"])
        self.assertEqual(payload["pitted"]["state"], "exit")
        self.assertTrue(payload["pitted"]["driver"])
        self.assertEqual(payload["planned"]["driver"], "Driver 5")
        self.assertLessEqual(payload["early"]["window"]["earliest"], payload["early"]["window"]["latest"])
        self.assertFalse(payload["early"]["window"]["inPit"])
        self.assertTrue(payload["pitted"]["window"]["inPit"])
        self.assertEqual(payload["early"]["stint"], 1)
        self.assertEqual(payload["early"]["nextStint"], 2)
        self.assertEqual(payload["done"]["stint"], 2)
        self.assertEqual(payload["alternative"]["stint"], 1)
        self.assertEqual(payload["alternative"]["nextStint"], 2)
        self.assertEqual(payload["early"]["stopClass"], "short")
        self.assertIn(payload["early"]["nextClass"], ("short", "long", "finish"))
        self.assertEqual(payload["alternative"]["driver"], "Driver 4")
        self.assertEqual(payload["alternative"]["stopClass"], "long")
        self.assertEqual(payload["alternative"]["nextClass"], "short")
        self.assertEqual(payload["alternative"]["service"], ["Tyres", "Brake pads", "Extra"])
        self.assertEqual(payload["alternative"]["nextService"], [])
        self.assertEqual(payload["early"]["shortDone"], 0)
        self.assertEqual(payload["early"]["longDone"], 0)
        self.assertEqual(payload["early"]["shortPlanned"], 10)
        self.assertEqual(payload["early"]["longPlanned"], 5)
        self.assertGreater(payload["pitted"]["pitTarget"], 0)
        self.assertEqual(payload["early"]["pitTarget"], payload["pitted"]["pitTarget"])
        self.assertGreaterEqual(payload["alternative"]["pitTarget"], 360)
        self.assertEqual(payload["blocked"]["state"], "pit")
        self.assertGreater(payload["blocked"]["timeLeft"], 0)
        self.assertGreater(payload["blocked"]["target"], 700)
