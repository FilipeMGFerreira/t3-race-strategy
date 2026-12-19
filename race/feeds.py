"""Timing snapshots shared by the web views and the notification worker."""
from django.utils import timezone

from .models import Workspace
from .replay import PortimaoReplay
from .shanghai import shanghai_snapshot
from .portimao import portimao_snapshot

REPLAY = PortimaoReplay()


def replay_snapshot(space):
    age = max(0, (timezone.now()-space.started_at).total_seconds())
    snapshot = REPLAY.snapshot(age=age)
    snapshot["session"] = f"{space.pk}:{space.started_at.isoformat()}:{snapshot['session']}"
    return snapshot


def workspace_snapshot(space):
    """The current snapshot, or None when the source has no server-side timing."""
    if space.source == Workspace.Source.SHANGHAI:
        return shanghai_snapshot()
    if space.source == Workspace.Source.PORTIMAO:
        return portimao_snapshot()
    if space.source == Workspace.Source.REPLAY:
        return replay_snapshot(space)
    return None
