"""One connection to the official event per process: TeamStream with a key, or else the public page."""
import os
from threading import Lock, Thread
from time import monotonic

from .livehistory import LiveHistory
from .publictiming import HOST, PublicSession, follow
from .teamstream import TimingSession, connect

EVENT = "autodromodoalgarve"
VIEWER = f"https://{HOST}/{EVENT}#screen-results"
_lock = Lock()
_session = None
_thread = None
_snapshot = None
_snapshot_at = float("-inf")


def portimao_snapshot():
    global _session, _thread, _snapshot, _snapshot_at
    host = os.environ.get("PORTIMAO_TEAMSTREAM_HOST", "").strip()
    key = os.environ.get("PORTIMAO_TEAMSTREAM_KEY", "").strip()
    try:
        port = int(os.environ.get("PORTIMAO_TEAMSTREAM_PORT", ""))
    except ValueError:
        port = 0

    with _lock:
        if _thread is None:
            if host and key and 1 <= port <= 65535:
                _session, target, args = TimingSession(), connect, (host, port, key)
            else:
                _session, target, args = PublicSession("Portimão"), follow, (EVENT, LiveHistory(EVENT).sync)
            _thread = Thread(target=target, args=(_session, *args), name="portimao-live-timing", daemon=True)
            _thread.start()
        now = monotonic()
        if _snapshot is None or now - _snapshot_at >= 1:
            _snapshot = _session.snapshot()
            _snapshot_at = now
        return _snapshot
