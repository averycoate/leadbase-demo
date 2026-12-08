"""Delete every account and user data, keep property data, make one owner."""

import getpass

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from app.models import Property, SearchSighting
from app.settings_views import delete_user_data

PHRASE = "DELETE EVERYTHING"


class Command(BaseCommand):
    help = "Delete all accounts and saved data (keeps property data) and create a new owner account."

    def add_arguments(self, parser):
        parser.add_argument("--owner", required=True, help="Username for the new owner account")
        parser.add_argument("--email", default="", help="Email for the new owner account")
        parser.add_argument("--password", default="", help="Password (asked for if left out)")
        parser.add_argument("--yes", action="store_true", help="Don't ask for confirmation")
        parser.add_argument(
            "--live", action="store_true", help="Allow running on the live site (debug off). Think twice."
        )

    def handle(self, *args, **options):
        if not settings.DEBUG and not options["live"]:
            raise CommandError(
                "This looks like the live site (debug is off), so nothing was deleted. "
                "If you really mean to wipe the live site, add --live."
            )

        users = User.objects.count()
        self.stdout.write(f"This deletes all {users} account(s) and everything they saved. Property data is kept.")
        if not options["yes"] and input(f"Type {PHRASE} to continue: ").strip() != PHRASE:
            raise CommandError("Stopped. Nothing was deleted.")
        password = options["password"]
        if not password:
            password = getpass.getpass("Password for the new owner: ")
            if password != getpass.getpass("Type it again: "):
                raise CommandError("The passwords didn't match. Nothing was deleted.")
        if len(password) < 8:
            raise CommandError("Use a password of at least 8 characters. Nothing was deleted.")
        with transaction.atomic():
            for user in list(User.objects.all()):
                delete_user_data(user)
            Property.objects.filter(private_to__isnull=False).delete()
            Property.objects.update(popularity="", popularity_under_on=None)
            SearchSighting.objects.all().delete()
            owner = User.objects.create_user(options["owner"], email=options["email"], password=password)
            owner.is_staff = owner.is_superuser = True
            owner.save(update_fields=["is_staff", "is_superuser"])
        self.stdout.write(
            self.style.SUCCESS(
                f"Done. Deleted {users} account(s). New owner: {owner.username} (/admin/ access). Log in at /login/."
            )
        )
