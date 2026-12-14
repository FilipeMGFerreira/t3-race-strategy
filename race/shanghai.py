"""One shared connection to the public provider replay per web process."""
from threading import Lock, Thread
from time import monotonic

from .teamstream import REPLAY_HOST, REPLAY_KEY, TimingSession, connect

PORT = 12921
_session = TimingSession()
_lock = Lock()
_worker = None
_snapshot = None
_snapshot_time = float("-inf")


def shanghai_snapshot():
    global _worker, _snapshot, _snapshot_time
    with _lock:
        if _worker is None:
            _worker = Thread(
                target=connect, args=(_session, REPLAY_HOST, PORT, REPLAY_KEY, True),
                name="shanghai-public-replay", daemon=True,
            )
            _worker.start()
        now = monotonic()
        if _snapshot is None or now - _snapshot_time >= 1:
            result = _session.snapshot()
            if not result.get("name"):
                result["name"] = "Shanghai · GetRaceResults public demo"
            _snapshot = result
            _snapshot_time = now
        return _snapshot
