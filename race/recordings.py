"""Durable timing snapshots and their independent workspace playback clock."""
import json
import zlib
from datetime import timedelta
from functools import lru_cache

from django.db import transaction
from django.utils import timezone

from .feeds import workspace_snapshot
from .models import Membership, Profile, Section, TimingFrame, TimingPlayback, TimingRecording, Workspace

FRAME_SECONDS = 10
KEYFRAME_SECONDS = 300
MAX_DURATION = timedelta(hours=48)
SPEEDS = (1, 5, 20)
RECORDABLE = {Workspace.Source.REPLAY, Workspace.Source.SHANGHAI, Workspace.Source.PORTIMAO}


def lap_roster(snapshot):
    return {car["no"]: car.get("lapTimes", []) for car in snapshot.get("cars", [])}


def pack(snapshot, base=None):
    if base is not None:
        baseline = lap_roster(base)
        cars = []
        for car in snapshot.get("cars", []):
            prior = baseline.get(car["no"], [])
            laps = car.get("lapTimes", [])
            if prior and laps[:len(prior)] == prior:
                car = dict(car, lapTimes=laps[len(prior):], recordedLapPrefix=len(prior))
            cars.append(car)
        snapshot = dict(snapshot, cars=cars)
    return zlib.compress(json.dumps(snapshot, separators=(",", ":"), allow_nan=False).encode(), 3)


def unpack(payload, base=None):
    snapshot = json.loads(zlib.decompress(payload))
    if base is not None:
        baseline = lap_roster(base)
        for car in snapshot["cars"]:
            prefix = car.pop("recordedLapPrefix", 0)
            if prefix:
                car["lapTimes"] = baseline[car["no"]][:prefix] + car["lapTimes"]
    return snapshot


@lru_cache(maxsize=12)
def load_keyframe(frame_id):
    return unpack(TimingFrame.objects.values_list("payload", flat=True).get(pk=frame_id))


def stop_recording(recording, now, status):
    recording.stopped_at = now
    recording.status = status
    recording.sections = dict(Section.objects.filter(workspace_id=recording.workspace_id)
                              .values_list("key", "value"))
    recording.sections.setdefault("portimao-team-number-v1", str(recording.workspace.car_number))
    recording.save(update_fields=["stopped_at", "status", "sections"])


def capture(recording_id, snapshot, now=None):
    now = now or timezone.now()
    with transaction.atomic():
        recording = TimingRecording.objects.select_for_update().filter(pk=recording_id, stopped_at=None).first()
        if not recording:
            return
        if now - recording.started_at >= MAX_DURATION:
            stop_recording(recording, now, "Stopped after the 48-hour recording limit.")
            return
        snapshot = snapshot or {}
        session = str(snapshot.get("session") or "")[:512]
        # The provider may revise the scheduled end without starting a new session.
        identity = " | ".join(session.split(" | ")[:4])
        status = str(snapshot.get("status") or "Waiting for timing data")[:200]
        elapsed = snapshot.get("elapsed")
        if recording.session and session and identity != recording.session:
            stop_recording(recording, now, "Saved when the timing provider changed sessions.")
            return
        recording.checked_at = now
        recording.status = status
        if not session or not (snapshot.get("cars") or snapshot.get("messages") or elapsed is not None):
            recording.save(update_fields=["checked_at", "status"])
            return
        first = recording.first_frame_at or now
        offset = max(0, int((now - first).total_seconds()))
        last = recording.frames.order_by("-offset").values_list("offset", flat=True).first()
        if last is not None and offset - last < FRAME_SECONDS:
            recording.save(update_fields=["checked_at", "status"])
            return
        base = recording.frames.filter(keyframe=True).order_by("-offset").values("id", "offset").first()
        keyframe = not base or offset - base["offset"] >= KEYFRAME_SECONDS
        TimingFrame.objects.create(recording=recording, offset=offset, keyframe=keyframe,
                                   payload=pack(snapshot, None if keyframe else load_keyframe(base["id"])))
        recording.first_frame_at = first
        recording.session = identity
        recording.save(update_fields=["first_frame_at", "session", "checked_at", "status"])


def capture_active_recordings(report):
    for recording in TimingRecording.objects.filter(stopped_at=None).select_related("workspace"):
        try:
            capture(recording.pk, workspace_snapshot(recording.workspace))
        except (ValueError, OverflowError) as error:
            report(f"Recording {recording.pk}: {type(error).__name__} while encoding timing data")


def create_playback(recording, user):
    original = recording.workspace
    try:
        car_number = int(recording.sections.get("portimao-team-number-v1", original.car_number))
    except (ValueError, TypeError):
        car_number = original.car_number
    with transaction.atomic():
        space = Workspace.objects.create(name=f"{recording.name[:91]} · Replay", source=Workspace.Source.RECORDING,
                                         car_number=car_number, theme=original.theme)
        TimingPlayback.objects.create(workspace=space, recording=recording)
        for member in Membership.objects.filter(workspace=original).select_related("user").prefetch_related("roles"):
            Membership.join(space, member.user, member.role_values, driver_name=member.driver_name)
        # An admin may replay a car without being on it.
        Membership.join(space, user, [role.role for role in Profile.ensure(user).roles.all() if role.can_create])
        Section.objects.bulk_create([
            Section(workspace=space, key=key, value=value, updated_by=user)
            for key, value in recording.sections.items()
        ])
    return space


def playback_offset(playback, last, now=None):
    now = now or timezone.now()
    age = (now - playback.playing_since).total_seconds() if playback.playing_since else 0
    return min(last, max(0, playback.offset + int(age * playback.speed)))


def recorded_snapshot(playback):
    frames = playback.recording.frames
    last = frames.order_by("-offset").values_list("offset", flat=True).first() or 0
    offset = playback_offset(playback, last)
    frame = frames.filter(offset__lte=offset).order_by("-offset").first()
    if frame is None:
        return {"session": None, "status": "No recorded timing", "running": False, "elapsed": None,
                "cars": [], "messages": [], "neutralizations": []}
    base_id = frames.filter(offset__lte=frame.offset, keyframe=True).order_by("-offset").values_list("id", flat=True).first()
    data = unpack(frame.payload, load_keyframe(base_id) if not frame.keyframe else None)
    if data.get("elapsed") is not None and data.get("running"):
        data["elapsed"] += data.get("clockAge") or 0
    # Return the recorded state at each sample. Rewinding never projects time past a frame.
    data.update(status=f"Recorded replay · {offset // 60:02d}:{offset % 60:02d} · {data.get('status', '')}",
                running=False, clockAge=0, playbackRate=0,
                playback={"offset": offset, "duration": last, "playing": bool(playback.playing_since) and offset < last})
    return data
