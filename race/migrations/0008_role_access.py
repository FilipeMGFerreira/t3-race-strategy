from django.db import migrations, models


DEFAULTS = {
    "admin": {
        "can_edit": True, "can_manage": True, "can_create": True,
        "can_view_desk": True, "can_view_pit": True, "can_driver_area": False, "can_admin": True,
    },
    "engineer": {
        "can_edit": True, "can_manage": True, "can_create": True,
        "can_view_desk": True, "can_view_pit": True, "can_driver_area": False, "can_admin": False,
    },
    "driver": {
        "can_edit": False, "can_manage": False, "can_create": False,
        "can_view_desk": True, "can_view_pit": False, "can_driver_area": True, "can_admin": False,
    },
    "guest": {
        "can_edit": False, "can_manage": False, "can_create": False,
        "can_view_desk": True, "can_view_pit": True, "can_driver_area": False, "can_admin": False,
    },
}


def seed_role_access(apps, schema_editor):
    RoleAccess = apps.get_model("race", "RoleAccess")
    for role, values in DEFAULTS.items():
        RoleAccess.objects.update_or_create(role=role, defaults=values)


class Migration(migrations.Migration):

    dependencies = [
        ("race", "0007_profile_permissions"),
    ]

    operations = [
        migrations.CreateModel(
            name="RoleAccess",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("role", models.CharField(choices=[("admin", "Admin"), ("engineer", "Engineer"), ("driver", "Driver"), ("guest", "Guest (viewer)")], max_length=10, unique=True)),
                ("can_edit", models.BooleanField(default=False)),
                ("can_manage", models.BooleanField(default=False)),
                ("can_create", models.BooleanField(default=False)),
                ("can_view_desk", models.BooleanField(default=True)),
                ("can_view_pit", models.BooleanField(default=True)),
                ("can_driver_area", models.BooleanField(default=False)),
                ("can_admin", models.BooleanField(default=False)),
            ],
        ),
        migrations.RunPython(seed_role_access, migrations.RunPython.noop),
        migrations.RemoveField(model_name="profile", name="can_edit"),
        migrations.RemoveField(model_name="profile", name="can_manage"),
        migrations.RemoveField(model_name="profile", name="can_create"),
        migrations.RemoveField(model_name="profile", name="can_view_desk"),
        migrations.RemoveField(model_name="profile", name="can_view_pit"),
        migrations.RemoveField(model_name="profile", name="can_driver_area"),
        migrations.RemoveField(model_name="profile", name="can_admin"),
    ]
