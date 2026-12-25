from django.apps import AppConfig
from django.core.checks import register


class BackroomConfig(AppConfig):
    name = "backroom"
    label = "backroom"
    verbose_name = "Backroom"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        # These need the models, so they can't be imported any sooner.
        from . import checks, hints

        register(checks.check_settings)
        register(checks.check_engines, "admin")
        register(checks.check_model_admins, "admin")
        register(checks.check_templates, "admin")
        register(hints.check_stream)
        hints.connect()
