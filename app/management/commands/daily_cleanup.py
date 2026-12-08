"""Daily housekeeping: deletions, unconfirmed accounts, search popularity."""

from django.core.management.base import BaseCommand

from app.popularity import run_daily
from app.settings_views import delete_due_accounts
from app.verify import delete_unconfirmed


class Command(BaseCommand):
    help = "Delete accounts past their grace period or never confirmed, and refresh search popularity."

    def handle(self, *args, **options):
        deleted = delete_due_accounts()
        run_daily()
        unconfirmed = delete_unconfirmed()
        self.stdout.write(f"Deleted {deleted} account(s) and {unconfirmed} never-confirmed account(s).")
