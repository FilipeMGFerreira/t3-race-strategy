"""Publish new Race Control messages to each workspace's Telegram channel."""
import base64
import hashlib
import json
import re
import urllib.error
import urllib.request
from datetime import timedelta
from time import monotonic

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.crypto import get_random_string

from .feeds import workspace_snapshot
from .raceclock import in_race_time
from . import portuguese
from .models import (
    Acknowledgement, TelegramBot, TelegramChannel, TelegramDelivery, TelegramFoundChannel, Workspace,
)

FRESH = timedelta(minutes=10)
SETTLE_SECONDS = 15
DISCOVER_SECONDS = 3
DISCOVER_RETRY_SECONDS = 30
TEXT_LIMIT = 4000
WORDS = {
    "en": {
        "ours": "🚨 OUR CAR", "updated": "UPDATED", "race_control": "Race Control", "before": "Before the start",
        "test": "✅ Test message", "connected": "{} is connected to this channel.",
        "team": "💬 TEAM MESSAGE", "ask": "✋ Drivers: acknowledge in your driver area.",
        "ask_one": "✋ {}: acknowledge in your driver area.",
        "ask_some": "✋ {}: acknowledge in your driver area.",
        "for_all": "👥 For all drivers.", "for_one": "👤 For {}.", "reminder": "🔔 REMINDER",
        "button": "Acknowledge in the app",
    },
    "pt": {
        "ours": "🚨 O NOSSO CARRO", "updated": "ATUALIZADO", "race_control": "Direção de Corrida",
        "before": "Antes da partida", "test": "✅ Mensagem de teste", "connected": "{} está ligado a este canal.",
        "team": "💬 MENSAGEM DA EQUIPA", "ask": "✋ Pilotos: confirmem na vossa área de piloto.",
        "ask_one": "✋ {}: confirma na tua área de piloto.",
        "ask_some": "✋ {}: confirmem na vossa área de piloto.",
        "for_all": "👥 Para todos os pilotos.", "for_one": "👤 Para {}.", "reminder": "🔔 LEMBRETE",
        "button": "Confirmar na app",
    },
}
Status = TelegramDelivery.Status


class TelegramError(Exception):
    def __init__(self, detail, retry_after=None, permanent=False):
        super().__init__(detail)
        self.retry_after = retry_after
        self.permanent = permanent


def send_message(token, chat_id, text, button_url="", button_text=WORDS["en"]["button"]):
    message = {"chat_id": chat_id, "text": text, "link_preview_options": {"is_disabled": True}}
    if button_url:
        message["reply_markup"] = {"inline_keyboard": [[{"text": button_text, "url": button_url}]]}
    call(token, "sendMessage", message)


def call(token, method, payload, timeout=10):
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/{method}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read()).get("result")
    except urllib.error.HTTPError as error:
        try:
            body = json.loads(error.read())
        except (ValueError, OSError):
            body = {}
        detail = f"Telegram {error.code}: {body.get('description') or error.reason}"
        retry_after = (body.get("parameters") or {}).get("retry_after")
        # 400 and 403 are about this chat or message. 401 and 404 mean a bad bot token, which can be fixed.
        raise TelegramError(detail, retry_after, permanent=error.code in (400, 403)) from None
    except (OSError, ValueError) as error:
        # The request URL holds the token, so only the error type is reported.
        raise TelegramError(f"Could not reach Telegram ({type(error).__name__})") from None


def token_box():
    key = hashlib.sha256(b"telegram-bot-token:" + settings.SECRET_KEY.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def saved_token():
    """The token an admin saved in the app. Blank when there is none, or SECRET_KEY has changed since."""
    sealed = TelegramBot.objects.filter(pk=1).values_list("sealed_token", flat=True).first()
    try:
        return token_box().decrypt(sealed.encode()).decode() if sealed else ""
    except InvalidToken:
        return ""


def save_token(token):
    """Check the token with Telegram, then keep it encrypted. Raises TelegramError when it is not accepted."""
    username = call(token, "getMe", {}, timeout=8)["username"]
    with transaction.atomic():
        if not TelegramBot.objects.filter(pk=1, username=username).exists():
            TelegramFoundChannel.objects.all().delete()  # These are the channels of the previous bot.
        TelegramBot.objects.update_or_create(pk=1, defaults={
            "username": username, "sealed_token": token_box().encrypt(token.encode()).decode()})


def digest(*parts):
    return hashlib.sha256("\x1f".join(map(str, parts)).encode()).hexdigest()


def session_key(space, snapshot):
    session = snapshot.get("session")
    if session and space.source == Workspace.Source.SHANGHAI:
        return session.rsplit(" | ", 1)[0]  # The planned end can move during a race.
    return session or ""


def message_cars(message):
    cars = message.get("cars")
    if cars is None:
        cars = [] if message.get("car") is None else [message["car"]]
    return cars


def race_clock(seconds, words):
    if seconds is None:
        return words["before"]
    hours, rest = divmod(int(seconds), 3600)
    return f"{hours:02}:{rest//60:02}:{rest%60:02}"


def compose(space, message, updated=False, language="en"):
    words = WORDS[language]
    ours = space.car_number in message_cars(message)
    kind = message.get("type") or words["race_control"]
    body = message["text"]
    if language == "pt":
        kind = portuguese.message_type(kind)
        translated = portuguese.translate(body)
        if translated:
            body = f"{translated}\n(Original: {body.strip()})"
    title = f"{words['ours']} #{space.car_number}" if ours else f"📢 {kind}"
    if updated:
        title += f" · {words['updated']}"
    text = f"{title}\n{body}\n\n{space.name} · {race_clock(message.get('time'), words)}"
    return text[:TEXT_LIMIT]


def is_stale(snapshot, message):
    # The race clock stands still under a red flag, so age follows the feed's clock.
    elapsed, at = snapshot.get("feedElapsed", snapshot.get("elapsed")), message.get("feedTime", message.get("time"))
    if elapsed is None or at is None:
        return False
    return (elapsed - at) / (snapshot.get("playbackRate") or 1) > FRESH.total_seconds()


def collect(channel, snapshot):
    """Queue this channel's unseen messages. Every one gets a row, so it is handled once."""
    space = channel.workspace
    session = session_key(space, snapshot)
    if not session:
        return
    baseline = not channel.baseline_session
    wanted = []
    for message in snapshot.get("messages", []):
        cars = message_cars(message)
        if channel.scope == TelegramChannel.Scope.OURS and cars and space.car_number not in cars:
            continue
        identity = message.get("key") or message.get("ref") or f"{message.get('time')}:{message['text']}"
        wanted.append((digest(session, identity), digest(message["text"]), message))
    seen = {}
    for key, text in TelegramDelivery.objects.filter(
        chat_id=channel.chat_id, event_key__in=[key for key, _text, _message in wanted],
    ).values_list("event_key", "text_hash"):
        seen.setdefault(key, set()).add(text)
    rows = []
    for key, text_hash, message in wanted:
        if text_hash in seen.get(key, ()):
            continue
        updated = key in seen
        skip = baseline or (not updated and is_stale(snapshot, message))
        rows.append(TelegramDelivery(
            channel=channel, chat_id=channel.chat_id, event_key=key, text_hash=text_hash,
            text=compose(space, message, updated, channel.language), status=Status.SKIPPED if skip else Status.PENDING,
        ))
    TelegramDelivery.objects.bulk_create(rows, ignore_conflicts=True)
    if baseline:
        # Skip this write if the channel was reconfigured meanwhile; the next pass starts over.
        TelegramChannel.objects.filter(pk=channel.pk, chat_id=channel.chat_id).update(baseline_session=digest(session))


def queue_test(channel):
    words = WORDS[channel.language]
    key = digest("test", get_random_string(24))
    return TelegramDelivery.objects.create(
        channel=channel, chat_id=channel.chat_id, event_key=key, text_hash=key,
        text=f"{words['test']}\n{words['connected'].format(channel.workspace.name)}",
    )


def latest_test(channel):
    titles = [Q(text__startswith=words["test"]) for words in WORDS.values()]
    return channel.deliveries.filter(titles[0] | titles[1]).order_by("-id").first()


def team_text(delivery):
    """A team message as the app shows it: without its Telegram title or the request to acknowledge."""
    text = delivery.text.partition("\n")[2]
    # The request is the line before the signature. It names the driver when only one was asked.
    body, _, signature = text.rpartition("\n\n")
    message, _, request = body.rpartition("\n\n")
    for words in WORDS.values():
        one = re.escape(words["ask_one"]).replace(re.escape("{}"), ".+")
        if request == words["ask"] or re.fullmatch(one, request):
            return f"{message}\n\n{signature}"
    return text


def queue_team_message(channel, text, author, nonce, drivers=(), driver_url="", only="", ask=True):
    """Queue a team message. With `ask`, each driver given must acknowledge it in the driver area.

    With `only`, the name of the one driver it is for, the channel message names that driver.
    """
    key = digest("team", channel.workspace_id, nonce)
    words = WORDS[channel.language]
    one, everyone = ("ask_one", "ask") if ask else ("for_one", "for_all")
    line = words[one].format(" ".join(only.split())) if only else words[everyone]
    request = f"\n\n{line}" if drivers else ""
    body = f"{words['team']}\n{text}{request}\n\n{channel.workspace.name} · {author}"
    # Telegram refuses a button that points to a local address.
    button = driver_url if ask and drivers and driver_url.startswith("https://") else ""
    with transaction.atomic():
        row, created = TelegramDelivery.objects.get_or_create(
            chat_id=channel.chat_id, event_key=key, text_hash=key,
            defaults={"channel": channel, "text": body[:TEXT_LIMIT], "button_url": button},
        )
        if created and ask:
            Acknowledgement.objects.bulk_create(Acknowledgement(delivery=row, user=user) for user in drivers)
    return row


def reminders(delivery):
    """The reminders queued for one team message, oldest first."""
    return TelegramDelivery.objects.filter(
        channel_id=delivery.channel_id, event_key__startswith=f"reminder:{delivery.pk}:").order_by("id")


def queue_reminder(channel, delivery, names, number):
    """Send a team message again, naming the drivers who have not acknowledged it.

    `number` is how many reminders the sender had seen, so a double click sends only one.
    """
    if number != reminders(delivery).count():
        return
    words = WORDS[channel.language]
    message, _, signature = team_text(delivery).rpartition("\n\n")
    ask = words["ask_one" if len(names) == 1 else "ask_some"].format(", ".join(" ".join(name.split()) for name in names))
    key = f"reminder:{delivery.pk}:{number}"
    TelegramDelivery.objects.get_or_create(
        chat_id=channel.chat_id, event_key=key, text_hash=key,
        defaults={"channel": channel, "button_url": delivery.button_url,
                  "text": f"{words['reminder']}\n{message}\n\n{ask}\n\n{signature}"[:TEXT_LIMIT]},
    )


def deliver(token, send=send_message):
    """Send at most one message per chat, oldest first, so order holds and limits are respected."""
    now = timezone.now()
    pending = TelegramDelivery.objects.filter(status=Status.PENDING)
    pending.filter(created_at__lt=now - FRESH).update(status=Status.SKIPPED)
    handled = set()
    for row in pending.select_related("channel").order_by("id"):
        if row.chat_id in handled:
            continue
        handled.add(row.chat_id)
        if row.next_attempt_at > now:
            continue
        row.attempts += 1
        error_text = ""
        try:
            send(token, row.chat_id, row.text, row.button_url, WORDS[row.channel.language]["button"])
        except TelegramError as error:
            error_text = str(error)[:300]
            if error.permanent:
                row.status = Status.FAILED
            else:
                wait = error.retry_after or min(60, 2 ** min(row.attempts, 6))
                row.next_attempt_at = timezone.now() + timedelta(seconds=wait)
        else:
            row.status = Status.SENT
            row.sent_at = timezone.now()
        row.save(update_fields=["status", "attempts", "next_attempt_at", "sent_at"])
        TelegramChannel.objects.filter(pk=row.channel_id).exclude(last_error=error_text).update(last_error=error_text)


def note_membership(change):
    """Remember a channel while the bot can post in it, and forget it when that ends."""
    chat = change.get("chat") or {}
    if chat.get("type") != "channel":
        return
    member = change.get("new_chat_member") or {}
    if member.get("status") != "administrator" or not member.get("can_post_messages"):
        TelegramFoundChannel.objects.filter(chat_id=str(chat["id"])).delete()
        return
    person = change.get("from") or {}
    name = " ".join(filter(None, (person.get("first_name"), person.get("last_name"))))
    TelegramFoundChannel.objects.update_or_create(chat_id=str(chat["id"]), defaults={
        "title": (chat.get("title") or "Untitled channel")[:255],
        "username": (chat.get("username") or "")[:64], "added_by": name[:160],
    })


class Notifier:
    def __init__(self, token, send=send_message, clock=monotonic, api=call, report=lambda text: None):
        self.token = token
        self.send = send
        self.clock = clock
        self.first_seen = {}
        self.api = api
        self.report = report
        self.username = ""
        self.offset = 0
        self.discover_at = 0
        self.problem = ""
        self.listed = set()

    def settled(self, space, snapshot):
        """A new TeamStream connection replays its history, whose messages look recent until it catches up."""
        if space.source != Workspace.Source.SHANGHAI:
            return True
        now = self.clock()
        return now - self.first_seen.setdefault(session_key(space, snapshot), now) >= SETTLE_SECONDS

    def tick(self):
        for channel in TelegramChannel.objects.filter(enabled=True).select_related("workspace"):
            snapshot = in_race_time(workspace_snapshot(channel.workspace), channel.workspace)
            if snapshot and session_key(channel.workspace, snapshot) and self.settled(channel.workspace, snapshot):
                collect(channel, snapshot)
        deliver(self.token, self.send)
        self.discover()

    def discover(self):
        """Ask Telegram which channels the bot was added to. Telegram keeps each notice for 24 hours."""
        if self.clock() < self.discover_at:
            return
        problem = ""
        try:
            if not self.username:
                self.username = self.api(self.token, "getMe", {}, timeout=5)["username"]
                TelegramBot.objects.update_or_create(pk=1, defaults={"username": self.username})
            for update in self.api(self.token, "getUpdates", {
                "offset": self.offset, "timeout": 0, "allowed_updates": ["my_chat_member"],
            }, timeout=5):
                if update.get("my_chat_member"):
                    note_membership(update["my_chat_member"])
                # The next request confirms this one, so a notice is never lost if the worker stops here.
                self.offset = update["update_id"] + 1
            self.list_connected()
        except TelegramError as error:
            problem = f"Could not look for new channels. {error}"
        if problem and problem != self.problem:
            self.report(problem)
        self.problem = problem
        self.discover_at = self.clock() + (DISCOVER_RETRY_SECONDS if problem else DISCOVER_SECONDS)

    def list_connected(self):
        """Also list channels connected by link, so they can be chosen again after a disconnect."""
        for channel in TelegramChannel.objects.exclude(chat_id__in=self.listed):
            if not channel.subscribe_url:
                continue
            try:
                chat = self.api(self.token, "getChat", {"chat_id": channel.chat_id}, timeout=5)
            except TelegramError as error:
                if not error.permanent:
                    raise
            else:
                if chat.get("type") == "channel":
                    TelegramFoundChannel.objects.get_or_create(chat_id=str(chat["id"]), defaults={
                        "title": (chat.get("title") or "Untitled channel")[:255],
                        "username": (chat.get("username") or "")[:64],
                    })
            self.listed.add(channel.chat_id)
