import uuid
from types import SimpleNamespace

from django.conf import settings
from django.db import models
from django.utils import timezone


class Workspace(models.Model):
    class Source(models.TextChoices):
        SAMPLE = "sample", "Sample static data"
        REPLAY = "simulation", "Portimão C1 practice replay (30×)"
        SHANGHAI = "shanghai", "GetRaceResults Shanghai demo"
        PORTIMAO = "portimao", "Portimão official live timing"
        RECORDING = "recording", "Recorded session replay"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100)
    source = models.CharField(max_length=16, choices=Source.choices)
    class Theme(models.TextChoices):
        BLUE = "blue", "Blue"
        RED = "red", "Red"
        GREEN = "green", "Green"
        YELLOW = "yellow", "Yellow"

    car_number = models.PositiveIntegerField(default=248)
    theme = models.CharField(max_length=8, choices=Theme.choices, default=Theme.BLUE)
    started_at = models.DateTimeField(default=timezone.now)


class RoleHolder(models.Model):
    """Something that carries one or more roles. What it allows is everything any of them allows."""

    roles = models.ManyToManyField("race.RoleAccess")

    class Meta:
        abstract = True

    def held(self):
        """The roles in the order of the Role list."""
        order = Profile.Role.values
        return sorted(self.roles.all(), key=lambda access: order.index(access.role))

    @property
    def role_values(self):
        return {access.role for access in self.roles.all()}

    @property
    def role_labels(self):
        return [access.get_role_display() for access in self.held()]


class Profile(RoleHolder):
    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        ENGINEER = "engineer", "Engineer"
        DRIVER = "driver", "Driver"
        GUEST = "guest", "Guest (viewer)"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    display_name = models.CharField(max_length=80, blank=True)
    avatar = models.FileField(upload_to="avatars/", blank=True)

    def permissions(self):
        """What the account may do before any one car is considered."""
        return RoleAccess.combined(self.roles.all())

    def set_roles(self, roles):
        """Replace the account's roles. On its cars it keeps only tasks it still has a role for."""
        roles = set(roles)
        self.roles.set(RoleAccess.for_roles(roles))
        for member in Membership.objects.filter(user=self.user_id):
            # With none left, the person stays on the car with the new roles. Driving needs a roster name,
            # so it is taken only when there is nothing else.
            member.set_roles(member.role_values & roles or roles - {self.Role.DRIVER} or roles)

    @classmethod
    def ensure(cls, user, *roles, **extra):
        """The user's profile. Any roles given replace the ones it had. A new one starts as a guest."""
        profile, created = cls.objects.get_or_create(user=user)
        if roles or created:
            profile.set_roles(roles or [cls.Role.GUEST])
        if extra:
            for key, value in extra.items():
                setattr(profile, key, value)
            profile.save()
        return profile


class RoleAccess(models.Model):
    PERMISSION_FIELDS = (
        "can_edit", "can_manage", "can_create", "can_view_desk",
        "can_view_pit", "can_driver_area", "can_admin",
    )

    DEFAULTS = {
        Profile.Role.ADMIN: {
            "can_edit": True, "can_manage": True, "can_create": True,
            "can_view_desk": True, "can_view_pit": True, "can_driver_area": False, "can_admin": True,
        },
        Profile.Role.ENGINEER: {
            "can_edit": True, "can_manage": True, "can_create": True,
            "can_view_desk": True, "can_view_pit": True, "can_driver_area": False, "can_admin": False,
        },
        Profile.Role.DRIVER: {
            "can_edit": False, "can_manage": False, "can_create": False,
            "can_view_desk": True, "can_view_pit": False, "can_driver_area": True, "can_admin": False,
        },
        Profile.Role.GUEST: {
            "can_edit": False, "can_manage": False, "can_create": False,
            "can_view_desk": True, "can_view_pit": True, "can_driver_area": False, "can_admin": False,
        },
    }

    role = models.CharField(max_length=10, choices=Profile.Role.choices, unique=True)
    can_edit = models.BooleanField(default=False)
    can_manage = models.BooleanField(default=False)
    can_create = models.BooleanField(default=False)
    can_view_desk = models.BooleanField(default=True)
    can_view_pit = models.BooleanField(default=True)
    can_driver_area = models.BooleanField(default=False)
    can_admin = models.BooleanField(default=False)

    def permission_values(self):
        return {field: getattr(self, field) for field in self.PERMISSION_FIELDS}

    def apply_defaults(self):
        for field, value in self.DEFAULTS.get(self.role, self.DEFAULTS[Profile.Role.GUEST]).items():
            setattr(self, field, value)

    @classmethod
    def for_role(cls, role):
        access, created = cls.objects.get_or_create(role=role)
        if created:
            access.apply_defaults()
            access.save(update_fields=list(cls.PERMISSION_FIELDS))
        return access

    @classmethod
    def for_roles(cls, roles):
        return [cls.for_role(role) for role in roles]

    @classmethod
    def ensure_all(cls):
        cls.for_roles(Profile.Role.values)

    @classmethod
    def combined(cls, held):
        """The permissions of several roles together: each one is on if any role has it."""
        held = list(held)
        return SimpleNamespace(**{
            field: any(getattr(access, field) for access in held) for field in cls.PERMISSION_FIELDS
        })


class Membership(RoleHolder):
    """One person on one car. The roles are their tasks there, always among the account's own roles."""

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    driver_name = models.CharField(max_length=80, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["workspace", "user"], name="one_workspace_membership")]

    def set_roles(self, roles):
        self.roles.set(RoleAccess.for_roles(roles))
        if self.driver_name and Profile.Role.DRIVER not in roles:
            self.driver_name = ""
            self.save(update_fields=["driver_name"])

    @classmethod
    def join(cls, workspace, user, roles=None, driver_name=""):
        """Add tasks on a car, on top of any the person has there. The default is all their account's roles."""
        member, _ = cls.objects.get_or_create(workspace=workspace, user=user)
        member.roles.add(*RoleAccess.for_roles(Profile.ensure(user).role_values if roles is None else roles))
        if driver_name:
            member.driver_name = driver_name
            member.save(update_fields=["driver_name"])
        return member


class Invitation(RoleHolder):
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE)
    digest = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    claimed_at = models.DateTimeField(null=True)


class Section(models.Model):
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE)
    key = models.CharField(max_length=64)
    value = models.TextField()
    revision = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["workspace", "key"], name="one_workspace_section")]


class SignInWindow(models.Model):
    key = models.CharField(max_length=64, primary_key=True)
    started_at = models.DateTimeField(default=timezone.now)
    attempts = models.PositiveIntegerField(default=0)


class TelegramChannel(models.Model):
    """The Telegram channel that receives one workspace's Race Control messages."""

    class Scope(models.TextChoices):
        OURS = "ours", "Our car and general messages"
        ALL = "all", "All cars"

    class Language(models.TextChoices):
        ENGLISH = "en", "English"
        PORTUGUESE = "pt", "Português"

    workspace = models.OneToOneField(Workspace, on_delete=models.CASCADE, related_name="telegram")
    chat_id = models.CharField(max_length=64)
    invite_url = models.URLField(max_length=200)
    scope = models.CharField(max_length=8, choices=Scope.choices, default=Scope.OURS)
    language = models.CharField(max_length=2, choices=Language.choices, default=Language.ENGLISH)
    enabled = models.BooleanField(default=True)
    # Blank until the worker has marked the messages already on screen as seen.
    baseline_session = models.CharField(max_length=64, blank=True)
    last_error = models.CharField(max_length=300, blank=True)
    # People who already used the button, so it no longer blinks for them.
    opened_by = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name="+")

    def nudges(self, user):
        return not self.opened_by.filter(pk=user.pk).exists()

    @property
    def subscribe_url(self):
        """The invite link, once Telegram accepted the latest message for this chat. Otherwise blank."""
        settled = (TelegramDelivery.Status.SENT, TelegramDelivery.Status.FAILED)
        latest = self.deliveries.filter(chat_id=self.chat_id, status__in=settled).order_by("-id").first()
        return self.invite_url if latest and latest.status == TelegramDelivery.Status.SENT else ""


class TelegramBot(models.Model):
    """The bot the worker runs as. One row."""

    username = models.CharField(max_length=64)
    # Encrypted with SECRET_KEY, and blank when the worker gets its token from the environment.
    sealed_token = models.TextField(blank=True)


class TelegramFoundChannel(models.Model):
    """A Telegram channel where the bot can post, reported by Telegram when someone adds the bot."""

    chat_id = models.CharField(max_length=64, unique=True)
    title = models.CharField(max_length=255)
    username = models.CharField(max_length=64, blank=True)
    added_by = models.CharField(max_length=160, blank=True)

    @property
    def value(self):
        return f"@{self.username}" if self.username else self.chat_id


class TelegramDelivery(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Waiting"
        SENT = "sent", "Sent"
        SKIPPED = "skipped", "Not sent"
        FAILED = "failed", "Failed"

    channel = models.ForeignKey(TelegramChannel, on_delete=models.CASCADE, related_name="deliveries")
    chat_id = models.CharField(max_length=64)
    event_key = models.CharField(max_length=64)
    text_hash = models.CharField(max_length=64)
    text = models.TextField()
    button_url = models.URLField(max_length=300, blank=True)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    sent_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["chat_id", "event_key", "text_hash"], name="one_telegram_delivery")]
        indexes = [models.Index(fields=["status", "id"], name="telegram_queue")]


class Acknowledgement(models.Model):
    """One driver asked to confirm one team message. The time is empty until they do."""

    delivery = models.ForeignKey(TelegramDelivery, on_delete=models.CASCADE, related_name="acknowledgements")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    acknowledged_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["delivery", "user"], name="one_acknowledgement")]


class TimingRecording(models.Model):
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE)
    name = models.CharField(max_length=100)
    started_at = models.DateTimeField(default=timezone.now)
    stopped_at = models.DateTimeField(null=True)
    first_frame_at = models.DateTimeField(null=True)
    checked_at = models.DateTimeField(null=True)
    worker_at = models.DateTimeField(null=True)
    status = models.CharField(max_length=200, blank=True)
    session = models.CharField(max_length=512, blank=True)
    sections = models.JSONField(default=dict)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["workspace"], condition=models.Q(stopped_at__isnull=True),
                                    name="one_active_timing_recording"),
        ]


class TimingFrame(models.Model):
    recording = models.ForeignKey(TimingRecording, on_delete=models.CASCADE, related_name="frames")
    offset = models.PositiveIntegerField()
    keyframe = models.BooleanField(default=False)
    payload = models.BinaryField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["recording", "offset"], name="one_frame_per_recording_offset"),
        ]


class TimingPlayback(models.Model):
    workspace = models.OneToOneField(Workspace, on_delete=models.CASCADE, related_name="playback")
    recording = models.ForeignKey(TimingRecording, on_delete=models.PROTECT)
    offset = models.PositiveIntegerField(default=0)
    speed = models.PositiveSmallIntegerField(default=1)
    playing_since = models.DateTimeField(null=True)


class LiveTimingCar(models.Model):
    """The laps and stops of one car in one heat, as seen on the public timing page."""
    event = models.CharField(max_length=100)
    heat = models.CharField(max_length=200)
    start = models.BigIntegerField()
    number = models.PositiveIntegerField()
    state = models.JSONField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["event", "heat", "start", "number"], name="one_live_car_per_heat"),
        ]
