from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Membership, Profile, Section, TimingPlayback, TimingRecording, Workspace
from .recordings import capture, capture_active_recordings, create_playback


class RecordingTests(TestCase):
    def setUp(self):
        self.engineer = get_user_model().objects.create_user("recording-engineer")
        Profile.ensure(self.engineer, Profile.Role.ENGINEER)
        self.space = Workspace.objects.create(name="Portimão Race", source=Workspace.Source.PORTIMAO)
        Membership.join(workspace=self.space, user=self.engineer)
        self.client.force_login(self.engineer)
        self.route = reverse("recordings", args=[self.space.pk])

    def snapshot(self, elapsed, laps, session="Portimão | Algarve | Race | 16:00 | 16:00"):
        return {
            "status": "TeamStream connected", "session": session, "elapsed": elapsed,
            "running": True, "clockAge": 1, "cars": [{"no": 248, "lapTimes": laps}],
            "messages": [], "neutralizations": [],
        }

    def start(self):
        response = self.client.post(self.route, {"action": "start", "name": "Race archive"})
        self.assertRedirects(response, self.route)
        return TimingRecording.objects.get(workspace=self.space)

    def test_official_viewer_and_waiting_for_credentials(self):
        self.assertContains(self.client.get(reverse("dashboard", args=[self.space.pk])),
                            "https://livetiming.getraceresults.com/autodromodoalgarve")
        route = reverse("timing", args=[self.space.pk])
        with patch.dict("os.environ", {"PORTIMAO_TEAMSTREAM_HOST": "", "PORTIMAO_TEAMSTREAM_KEY": ""}):
            self.assertIn("credentials required", self.client.get(route).json()["status"])
        snapshot = self.snapshot(300, [])
        with patch("race.views.portimao_snapshot", return_value=snapshot):
            self.assertEqual(self.client.get(route).json(), snapshot)

    def test_capture_save_replay_and_seek(self):
        recording = self.start()
        self.start()
        laps = [{"time": 140, "seconds": 140.0}]
        with patch("race.recordings.workspace_snapshot", return_value=self.snapshot(150, laps)):
            capture_active_recordings(self.fail)
        recording.refresh_from_db()
        first = recording.first_frame_at
        extra_laps = laps + [{"time": 152, "seconds": 12}]
        capture(recording.pk, self.snapshot(153, extra_laps), first + timedelta(seconds=5))
        capture(recording.pk, self.snapshot(160, extra_laps), first + timedelta(seconds=10))
        self.assertEqual(list(recording.frames.values_list("keyframe", flat=True).order_by("offset")), [True, False])
        key = "portimao-24h-plan-v1"
        Section.objects.create(workspace=self.space, key=key, value='{"config":{"hours":"24"}}')
        self.client.post(self.route, {"action": "stop", "recording": recording.pk})
        self.assertIsNotNone(TimingRecording.objects.get(pk=recording.pk).stopped_at)
        original = Section.objects.get(workspace=self.space, key=key)
        original.value = "{}"
        original.save(update_fields=["value"])
        self.assertEqual(self.client.post(self.route, {"action": "replay", "recording": recording.pk}).status_code, 302)
        playback = TimingPlayback.objects.get(recording=recording)
        self.assertEqual(Section.objects.get(workspace=playback.workspace, key=key).value, '{"config":{"hours":"24"}}')
        replay_url = reverse("recordings", args=[playback.workspace_id])
        timing_url = reverse("timing", args=[playback.workspace_id])
        self.assertEqual(self.client.get(timing_url).json()["cars"][0]["lapTimes"], laps)
        self.client.post(replay_url, {"action": "seek", "offset": "10", "speed": "5"})
        replayed = self.client.get(timing_url).json()
        self.assertEqual(replayed["cars"][0]["lapTimes"], extra_laps)
        self.assertEqual(replayed["elapsed"], 161)
        self.assertFalse(replayed["running"])
        self.client.post(replay_url, {"action": "play", "speed": 5})
        playback.refresh_from_db()
        self.assertEqual(playback.offset, 0)
        self.assertEqual(playback.speed, 5)
        self.assertIsNotNone(playback.playing_since)
        self.client.post(replay_url, {"action": "pause"})
        playback.refresh_from_db()
        self.assertIsNone(playback.playing_since)
        visitor = get_user_model().objects.create_user("recording-outsider")
        self.client.force_login(visitor)
        self.assertEqual(self.client.get(timing_url).status_code, 404)
        self.assertEqual(self.client.post(replay_url, {"action": "play"}).status_code, 404)

    def test_replay_copies_everyone_with_their_roles(self):
        from .views import assign_driver, driver_membership, set_account_roles
        driver = get_user_model().objects.create_user("recording-driver")
        Profile.ensure(driver, Profile.Role.DRIVER)
        own = Membership.join(self.space, driver, driver_name="Driver 1")
        boss = get_user_model().objects.create_user("recording-boss")
        Profile.ensure(boss, Profile.Role.ADMIN, Profile.Role.DRIVER)
        recording = self.start()
        replay = create_playback(recording, boss)
        tasks = {member.user: member.role_values for member in Membership.objects.filter(workspace=replay)}
        self.assertEqual(tasks, {self.engineer: {"engineer"}, driver: {"driver"}, boss: {"admin"}})
        self.assertEqual(Membership.objects.get(workspace=replay, user=driver).driver_name, "Driver 1")
        self.assertEqual(self.client.get(reverse("recordings", args=[replay.pk])).status_code, 200)
        # The copy is not a second car: the driver can still be renamed, saved and sent home.
        self.assertEqual(assign_driver(self.space, driver, "Driver 2"), "")
        self.assertEqual(set_account_roles(driver, [Profile.Role.DRIVER]), "")
        self.assertEqual(driver_membership(driver), own)
        other = Workspace.objects.create(name="Other car", source="sample")
        self.assertIn("already belongs", assign_driver(other, driver, "Driver 2"))

    def test_session_change_saves_previous_session(self):
        recording = self.start()
        now = timezone.now()
        capture(recording.pk, self.snapshot(100, []), now)
        capture(recording.pk, self.snapshot(110, [], "Portimão | Algarve | Race | 16:00 | 17:00"),
                now + timedelta(seconds=10))
        capture(recording.pk, self.snapshot(10, [], "Portimão | Algarve | Qualifying | 17:00 | 18:00"),
                now + timedelta(seconds=20))
        recording.refresh_from_db()
        self.assertIsNotNone(recording.stopped_at)
        self.assertEqual(recording.frames.count(), 2)
