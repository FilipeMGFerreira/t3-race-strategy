import uuid
from django.conf import settings
from django.db import models
from django.utils import timezone


class Workspace(models.Model):
    class Source(models.TextChoices):
        SAMPLE = "sample", "Sample static data"
        REPLAY = "simulation", "Portimão C1 practice replay (30×)"
        SHANGHAI = "shanghai", "GetRaceResults Shanghai demo"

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


class Profile(models.Model):
    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        ENGINEER = "engineer", "Engineer"
        DRIVER = "driver", "Driver"
        GUEST = "guest", "Guest (viewer)"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.GUEST)
    display_name = models.CharField(max_length=80, blank=True)
    avatar = models.FileField(upload_to="avatars/", blank=True)

    def permissions(self):
        return RoleAccess.for_role(self.role)

    @classmethod
    def ensure(cls, user, role=None, **extra):
        profile, created = cls.objects.get_or_create(
            user=user, defaults={"role": role or cls.Role.GUEST},
        )
        if role is not None:
            profile.role = role
        for key, value in extra.items():
            setattr(profile, key, value)
        if created or role is not None or extra:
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
    def ensure_all(cls):
        for role in Profile.Role.values:
            cls.for_role(role)


class Membership(models.Model):
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    driver_name = models.CharField(max_length=80, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["workspace", "user"], name="one_workspace_membership")]


class Invitation(models.Model):
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE)
    digest = models.CharField(max_length=64, unique=True)
    role = models.CharField(max_length=10, choices=Profile.Role.choices)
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
