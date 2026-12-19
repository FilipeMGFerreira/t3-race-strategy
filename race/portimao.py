"""One authenticated TeamStream connection to the official event per process."""
import os
from threading import Lock, Thread
from time import monotonic

from .teamstream import TimingSession, connect

VIEWER = "https://livetiming.getraceresults.com/autodromodoalgarve#screen-results"
_lock = Lock()
_session = TimingSession()
_thread = None
_snapshot = None
_snapshot_at = float("-inf")


def portimao_snapshot():
    global _thread, _snapshot, _snapshot_at
    host = os.environ.get("PORTIMAO_TEAMSTREAM_HOST", "").strip()
    key = os.environ.get("PORTIMAO_TEAMSTREAM_KEY", "").strip()
    try:
        port = int(os.environ.get("PORTIMAO_TEAMSTREAM_PORT", ""))
    except ValueError:
        port = 0

    if not host or not key or not 1 <= port <= 65535:
        return {
            "status": "Portimão TeamStream credentials required · official viewer available",
            "name": "Portimão official live timing",
            "elapsed": None, "running": False, "cars": [], "messages": [], "neutralizations": [],
        }

    with _lock:
        if _thread is None:
            _thread = Thread(target=connect, args=(_session, host, port, key),
                             name="portimao-live-timing", daemon=True)
            _thread.start()
        now = monotonic()
        if _snapshot is None or now - _snapshot_at >= 1:
            _snapshot = _session.snapshot()
            _snapshot_at = now
        return _snapshot
