import os
import time

from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from race.settings import BASE
from race.telegram import Notifier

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


class Command(BaseCommand):
    help = "Publish Race Control messages to each workspace's Telegram channel."

    def handle(self, **options):
        token = bot_token()
        if not token:
            raise CommandError("Set TELEGRAM_BOT_TOKEN to the token from @BotFather, or add it to the .env file.")
        # A lost database connection also loses the lock, so it ends the process and the host restarts it.
        wait_for_turn(self.stdout.write)
        self.stdout.write("Publishing Race Control messages to Telegram.")
        notifier = Notifier(token, report=self.stdout.write)
        try:
            while True:
                notifier.tick()
                time.sleep(1)
        except KeyboardInterrupt:
            self.stdout.write("Stopped.")
