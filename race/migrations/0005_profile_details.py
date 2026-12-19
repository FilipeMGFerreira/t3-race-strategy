from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("race", "0004_account_roles"),
    ]

    operations = [
        migrations.AddField(
            model_name="profile",
            name="display_name",
            field=models.CharField(blank=True, max_length=80),
        ),
        migrations.AddField(
            model_name="profile",
            name="avatar",
            field=models.FileField(blank=True, upload_to="avatars/"),
        ),
    ]
