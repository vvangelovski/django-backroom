from django.apps import AppConfig
from django.core import checks

from .conf import (
    check_engines,
    check_model_admins,
    check_settings,
    check_templates,
)


class BackroomConfig(AppConfig):
    name = "backroom"
    label = "backroom"
    verbose_name = "Backroom"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        # Needs the models, so it can't be imported any sooner.
        from . import hints

        checks.register(check_settings)
        checks.register(check_engines, "admin")
        checks.register(check_model_admins, "admin")
        checks.register(check_templates, "admin")
        checks.register(hints.check_stream)
        hints.connect()
