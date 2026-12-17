from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def forwards(apps, schema_editor):
    User = apps.get_model("auth", "User")
    Profile = apps.get_model("race", "Profile")
    Membership = apps.get_model("race", "Membership")
    Invitation = apps.get_model("race", "Invitation")
    for user in User.objects.all():
        roles = set(Membership.objects.filter(user=user).values_list("role", flat=True))
        # Former owners and editors become admins so they keep full app control after deploy.
        role = "admin" if roles & {"owner", "editor"} else "guest"
        Profile.objects.create(user_id=user.pk, role=role)
    Invitation.objects.filter(role__in=["owner", "editor"]).update(role="admin")
    Invitation.objects.filter(role="viewer").update(role="guest")


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("race", "0003_workspace_car_number"),
    ]

    operations = [
        migrations.CreateModel(
            name="Profile",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("role", models.CharField(choices=[("admin", "Admin"), ("engineer", "Engineer"), ("driver", "Driver"), ("guest", "Guest")], default="guest", max_length=10)),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.AddField(
            model_name="membership",
            name="driver_name",
            field=models.CharField(blank=True, max_length=80),
        ),
        migrations.RunPython(forwards, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="membership",
            name="role",
        ),
        migrations.AlterField(
            model_name="invitation",
            name="role",
            field=models.CharField(choices=[("admin", "Admin"), ("engineer", "Engineer"), ("driver", "Driver"), ("guest", "Guest")], max_length=10),
        ),
    ]
