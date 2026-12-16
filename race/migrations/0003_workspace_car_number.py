from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('race', '0002_alter_workspace_source'),
    ]

    operations = [
        migrations.AddField(
            model_name='workspace',
            name='car_number',
            field=models.PositiveIntegerField(default=248),
        ),
    ]
