from django.db import migrations, models


ROLE_DEFAULTS = {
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


def apply_role_permission_defaults(apps, schema_editor):
    Profile = apps.get_model("race", "Profile")
    for profile in Profile.objects.all():
        defaults = ROLE_DEFAULTS.get(profile.role, ROLE_DEFAULTS["guest"])
        for field, value in defaults.items():
            setattr(profile, field, value)
        profile.save(update_fields=list(defaults))


class Migration(migrations.Migration):

    dependencies = [
        ("race", "0006_workspace_theme"),
    ]

    operations = [
        migrations.AddField(model_name="profile", name="can_edit", field=models.BooleanField(default=False)),
        migrations.AddField(model_name="profile", name="can_manage", field=models.BooleanField(default=False)),
        migrations.AddField(model_name="profile", name="can_create", field=models.BooleanField(default=False)),
        migrations.AddField(model_name="profile", name="can_view_desk", field=models.BooleanField(default=True)),
        migrations.AddField(model_name="profile", name="can_view_pit", field=models.BooleanField(default=True)),
        migrations.AddField(model_name="profile", name="can_driver_area", field=models.BooleanField(default=False)),
        migrations.AddField(model_name="profile", name="can_admin", field=models.BooleanField(default=False)),
        migrations.RunPython(apply_role_permission_defaults, migrations.RunPython.noop),
    ]
