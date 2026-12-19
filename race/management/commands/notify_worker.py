import os
import time
from threading import Event, Thread

from django.core.management.base import BaseCommand
from django.db import OperationalError, close_old_connections, connection
from django.db.migrations.executor import MigrationExecutor

from race.settings import BASE
from race.recordings import capture_active_recordings
from race.telegram import Notifier, saved_token

LOCK_ID = 7_248_001
TOKEN_NAME = "TELEGRAM_BOT_TOKEN"


def bot_token(path=BASE / ".env"):
    """The token from the environment, or from the local .env file that Git ignores."""
    token = os.environ.get(TOKEN_NAME, "").strip()
    if token or not path.is_file():
        return token
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        name, _equals, value = line.partition("=")
        if name.strip() == TOKEN_NAME:
            return value.strip().strip("\"'")
    return ""


def wait_for_turn(write):
    """Only one worker may publish. A new deploy waits here until the old one stops."""
    if connection.vendor != "postgresql":
        return
    announced = False
    while True:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_lock(%s)", [LOCK_ID])
            if cursor.fetchone()[0]:
                return
        if not announced:
            write("Another notify_worker is running. Waiting for it to stop.")
            announced = True
        time.sleep(3)


def migrations_pending():
    executor = MigrationExecutor(connection)
    return bool(executor.migration_plan(executor.loader.graph.leaf_nodes()))


def wait_for_migrations(write):
    """The web service updates the database in the same deploy, and may finish after this starts."""
    if not migrations_pending():
        return
    write("Waiting for the database migrations.")
    while migrations_pending():
        time.sleep(3)


def record_timing(stop, report):
    while not stop.is_set():
        close_old_connections()
        try:
            capture_active_recordings(report)
        except OperationalError:
            report("Recording worker lost its database connection. Retrying.")
        except Exception as error:  # This thread must outlive any single problem.
            report(f"Recording worker: {type(error).__name__}: {error}. Retrying.")
        finally:
            close_old_connections()
        stop.wait(5)


class Command(BaseCommand):
    help = "Capture timing recordings and publish Race Control messages to Telegram."

    def handle(self, **options):
        wait_for_migrations(self.stdout.write)
        # A lost database connection also loses the lock, so it ends the process and the host restarts it.
        wait_for_turn(self.stdout.write)
        fallback, token, notifier = bot_token(), None, None
        stop = Event()
        recorder = Thread(target=record_timing, args=(stop, self.stderr.write), daemon=True, name="timing-recorder")
        recorder.start()
        self.stdout.write("Timing recording worker is polling for active recordings.")
        try:
            while True:
                # An admin can save, change or remove the token at any time.
                current = saved_token() or fallback
                if current != token:
                    token = current
                    notifier = Notifier(token, report=self.stdout.write) if token else None
                    self.stdout.write("Publishing Race Control messages to Telegram." if token else
                                      "Waiting for a bot token. Save it in the app under Admin, Telegram.")
                if notifier:
                    notifier.tick()
                time.sleep(1 if notifier else 5)
        except KeyboardInterrupt:
            self.stdout.write("Stopped.")
        finally:
            stop.set()
            recorder.join(timeout=5)
