from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from race.models import Profile


class Command(BaseCommand):
    help = "Give an existing account the admin role."

    def add_arguments(self, parser):
        parser.add_argument("username")

    def handle(self, username, **options):
        User = get_user_model()
        try:
            user = User.objects.get(username=username)
        except User.DoesNotExist:
            raise CommandError(f"No account is named {username}.") from None
        Profile.ensure(user, Profile.Role.ADMIN)
        self.stdout.write(f"{user.get_username()} is an admin.")
