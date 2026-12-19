from django.db import migrations, models

STRONGEST_FIRST = ("admin", "engineer", "driver", "guest")


def copy_roles(apps, schema_editor):
    """Each account keeps its role, and does on each of its cars what that role let it do."""
    Profile, Membership, Invitation, RoleAccess = (
        apps.get_model("race", name) for name in ("Profile", "Membership", "Invitation", "RoleAccess"))
    access = {row.role: row for row in RoleAccess.objects.all()}
    roles = dict(Profile.objects.values_list("user_id", "role"))
    for holder in (*Profile.objects.all(), *Invitation.objects.all()):
        holder.roles.add(access[holder.role])
    for member in Membership.objects.all():
        member.roles.add(access[roles.get(member.user_id, "guest")])


def keep_strongest(apps, schema_editor):
    for name in ("Profile", "Invitation"):
        for holder in apps.get_model("race", name).objects.prefetch_related("roles"):
            held = {access.role for access in holder.roles.all()}
            holder.role = next((role for role in STRONGEST_FIRST if role in held), "guest")
            holder.save(update_fields=["role"])


class Migration(migrations.Migration):
    dependencies = [("race", "0012_telegram_bot_token")]

    operations = [
        # A default, so that going back from 0014 can restore the column.
        migrations.AlterField("invitation", "role", models.CharField(
            choices=[("admin", "Admin"), ("engineer", "Engineer"), ("driver", "Driver"), ("guest", "Guest (viewer)")],
            default="guest", max_length=10)),
        migrations.AddField("profile", "roles", models.ManyToManyField(to="race.roleaccess")),
        migrations.AddField("membership", "roles", models.ManyToManyField(to="race.roleaccess")),
        migrations.AddField("invitation", "roles", models.ManyToManyField(to="race.roleaccess")),
        migrations.RunPython(copy_roles, keep_strongest),
    ]
