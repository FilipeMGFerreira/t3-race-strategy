from django.db import migrations, models


def set_existing_workspaces_to_blue(apps, schema_editor):
    Workspace = apps.get_model("race", "Workspace")
    Workspace.objects.exclude(theme__in=["blue", "red", "green", "yellow"]).update(theme="blue")


class Migration(migrations.Migration):

    dependencies = [
        ("race", "0005_profile_details"),
    ]

    operations = [
        migrations.AddField(
            model_name="workspace",
            name="theme",
            field=models.CharField(
                choices=[("blue", "Blue"), ("red", "Red"), ("green", "Green"), ("yellow", "Yellow")],
                default="blue",
                db_default="blue",
                max_length=8,
            ),
        ),
        migrations.RunPython(set_existing_workspaces_to_blue, migrations.RunPython.noop),
    ]
