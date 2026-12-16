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
    car_number = models.PositiveIntegerField(default=248)
    started_at = models.DateTimeField(default=timezone.now)


class Membership(models.Model):
    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        EDITOR = "editor", "Editor"
        VIEWER = "viewer", "Viewer"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    role = models.CharField(max_length=10, choices=Role.choices)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["workspace", "user"], name="one_workspace_membership")]


class Invitation(models.Model):
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE)
    digest = models.CharField(max_length=64, unique=True)
    role = models.CharField(max_length=10, choices=Membership.Role.choices)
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
