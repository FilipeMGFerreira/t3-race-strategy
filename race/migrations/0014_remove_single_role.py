from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("race", "0013_several_roles")]

    operations = [
        migrations.RemoveField("profile", "role"),
        migrations.RemoveField("invitation", "role"),
    ]
