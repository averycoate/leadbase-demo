from django.apps import AppConfig


class AppConfig(AppConfig):
    name = 'app'

    def ready(self):
        from . import (
            launch_checks,  # noqa: F401  (`check --deploy` warns about blanks left in the legal pages)
            security,  # noqa: F401  (remembers logins for "Where you're logged in")
        )
