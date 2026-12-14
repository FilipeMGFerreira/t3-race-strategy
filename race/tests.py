import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Invitation, Membership, Workspace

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
