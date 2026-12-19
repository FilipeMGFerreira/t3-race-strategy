from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from .models import Membership, Profile, Workspace
from .views import assign_driver, set_account_roles, workspace_drivers

ADMIN, ENGINEER, DRIVER, GUEST = (
    Profile.Role.ADMIN, Profile.Role.ENGINEER, Profile.Role.DRIVER, Profile.Role.GUEST)
PASSWORDS = {"password1": "Practice-Only-462!", "password2": "Practice-Only-462!"}


class SeveralRolesTests(TestCase):
    def setUp(self):
        self.one = Workspace.objects.create(name="Car One", source="sample")
        self.two = Workspace.objects.create(name="Car Two", source="sample")
        self.boss, self.boss_client = self.person("boss", ADMIN)
        self.ana, self.client = self.person("ana", ENGINEER, DRIVER)

    def person(self, name, *roles):
        user = get_user_model().objects.create_user(name)
        Profile.ensure(user, *roles)
        client = Client()
        client.force_login(user)
        return user, client

    def tasks(self, user, space):
        member = Membership.objects.filter(user=user, workspace=space).first()
        return member.role_values if member else set()

    def status(self, client, page, space):
        return client.get(reverse(page, args=[space.pk])).status_code

    def people(self, space, **values):
        return self.boss_client.post(reverse("members", args=[space.pk]), values)

    def test_one_person_gets_several_tasks_on_a_car(self):
        self.people(self.one, action="add-engineer", user=self.ana.pk)
        self.assertEqual(self.tasks(self.ana, self.one), {ENGINEER})
        self.assertEqual(self.status(self.client, "driver", self.one), 404)
        self.people(self.one, action="add-driver", user=self.ana.pk, driver_name="Ana")
        self.assertEqual(self.tasks(self.ana, self.one), {ENGINEER, DRIVER})
        self.assertEqual(Membership.objects.filter(user=self.ana).count(), 1)
        for page in ("dashboard", "board", "driver", "members"):
            self.assertEqual(self.status(self.client, page, self.one), 200)
        self.assertEqual(workspace_drivers(self.one), [self.ana])
        page = self.boss_client.get(reverse("members", args=[self.one.pk]))
        self.assertContains(page, "They stay on Car One with their other roles.", count=2)

    def test_tasks_on_one_car_do_not_reach_another(self):
        Membership.join(self.one, self.ana, [DRIVER], driver_name="Ana")
        Membership.join(self.two, self.ana, [ENGINEER])
        self.assertContains(self.client.get(reverse("dashboard", args=[self.one.pk])), '"canEdit": false')
        self.assertEqual(self.status(self.client, "members", self.one), 404)
        self.assertEqual(self.client.post(
            reverse("workspaces"), {"action": "delete", "workspace": self.one.pk}).status_code, 403)
        self.assertContains(self.client.get(reverse("dashboard", args=[self.two.pk])), '"canEdit": true')
        self.assertEqual(self.status(self.client, "driver", self.two), 404)
        self.assertEqual(workspace_drivers(self.two), [])

    def test_people_offers_only_roles_the_account_has(self):
        guest, _ = self.person("gil", GUEST)
        self.people(self.one, action="add-engineer", user=guest.pk)
        self.people(self.one, action="add-driver", user=guest.pk, driver_name="Gil")
        self.assertEqual(self.tasks(guest, self.one), set())

    def test_driving_is_still_one_car_only(self):
        self.assertEqual(assign_driver(self.one, self.ana, "Ana"), "")
        self.assertIn("already belongs", assign_driver(self.two, self.ana, "Ana"))
        self.people(self.two, action="add-engineer", user=self.ana.pk)
        self.assertEqual(self.tasks(self.ana, self.two), {ENGINEER})

    def test_removing_one_task_keeps_the_others(self):
        member = Membership.join(self.one, self.ana, [ENGINEER, DRIVER], driver_name="Ana")
        self.assertEqual(self.people(self.one, action="remove", membership=member.pk, role=GUEST).status_code, 404)
        self.people(self.one, action="remove", membership=member.pk, role=DRIVER)
        self.assertEqual(self.tasks(self.ana, self.one), {ENGINEER})
        member.refresh_from_db()
        self.assertEqual(member.driver_name, "")
        self.people(self.one, action="remove", membership=member.pk, role=ENGINEER)
        self.assertFalse(Membership.objects.filter(user=self.ana).exists())

    def test_admin_gives_and_takes_roles(self):
        bea, client = self.person("bea", ENGINEER)
        Membership.join(self.one, bea)
        saved = self.boss_client.post(reverse("accounts"), {
            "action": "details", "user": bea.pk, "display_name": "Bea", "roles": [ADMIN, ENGINEER, DRIVER]})
        self.assertRedirects(saved, reverse("accounts") + f"?goal=details&user={bea.pk}")
        details = self.boss_client.get(reverse("accounts") + f"?goal=details&user={bea.pk}")
        self.assertContains(details, ' checked', count=3)
        self.assertNotContains(details, "?goal=roles")
        self.assertEqual(bea.profile.role_values, {ADMIN, ENGINEER, DRIVER})
        self.assertEqual(self.tasks(bea, self.one), {ENGINEER})
        self.assertEqual(client.get(reverse("accounts")).status_code, 200)
        self.assertEqual(assign_driver(self.one, bea, "Bea"), "")
        self.assertEqual(self.status(client, "driver", self.one), 200)
        # Losing a role on the account ends that task on every car.
        self.assertEqual(set_account_roles(bea, [DRIVER]), "")
        self.assertEqual(self.tasks(bea, self.one), {DRIVER})
        self.assertEqual(client.get(reverse("accounts")).status_code, 404)
        self.assertContains(client.get(reverse("dashboard", args=[self.one.pk])), '"canEdit": false')
        empty = self.boss_client.post(reverse("accounts"), {"action": "details", "user": bea.pk})
        self.assertContains(empty, "Choose at least one role.")
        self.assertEqual(bea.profile.role_values, {DRIVER})

    def test_only_a_pure_driver_starts_in_the_driver_area(self):
        Membership.join(self.one, self.ana, [ENGINEER, DRIVER], driver_name="Ana")
        home = self.client.get(reverse("workspaces"))
        self.assertContains(home, reverse("driver", args=[self.one.pk]))
        self.assertContains(home, "Open desk")
        set_account_roles(self.ana, [DRIVER, GUEST])
        self.assertRedirects(self.client.get(reverse("workspaces")), reverse("driver", args=[self.one.pk]))

    def test_a_new_car_gives_its_creator_the_role_that_may_create_it(self):
        self.client.post(reverse("workspaces"), {
            "action": "create", "name": "Car Three", "source": "sample", "car_number": 3, "theme": "blue"})
        self.assertEqual(self.tasks(self.ana, Workspace.objects.get(name="Car Three")), {ENGINEER})

    def invite(self, *roles):
        token = "R" * 43
        with patch("race.views.secrets.token_urlsafe", return_value=token):
            self.boss_client.post(reverse("invite", args=[self.one.pk]), {"roles": roles})
        return reverse("accept", args=[token])

    def test_an_invite_creates_an_account_with_several_roles(self):
        link = self.invite(ENGINEER, DRIVER)
        joined = Client().post(link, {"username": "new-person", **PASSWORDS})
        self.assertRedirects(joined, reverse("dashboard", args=[self.one.pk]), fetch_redirect_response=False)
        user = get_user_model().objects.get(username="new-person")
        self.assertEqual(user.profile.role_values, {ENGINEER, DRIVER})
        self.assertEqual(self.tasks(user, self.one), {ENGINEER})  # Driving waits for a roster name.

    def test_an_invite_never_adds_a_role_to_an_existing_account(self):
        guest, client = self.person("gil", GUEST)
        client.post(self.invite(ENGINEER, DRIVER))
        self.assertEqual(guest.profile.role_values, {GUEST})
        self.assertEqual(self.tasks(guest, self.one), {GUEST})
