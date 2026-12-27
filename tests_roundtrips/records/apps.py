from django.apps import AppConfig
from django.db.models.signals import pre_migrate


def add_extensions(using, **kwargs):
    from django.db import connections

    connection = connections[using]
    if connection.vendor == "postgresql":
        from django.contrib.postgres import signals

        with connection.cursor() as cursor:
            cursor.execute("CREATE EXTENSION IF NOT EXISTS hstore")
        # What Django's HStoreExtension does in a migration. This app has none.
        signals.get_hstore_oids.cache_clear()
        signals.register_type_handlers(connection)


class RecordsConfig(AppConfig):
    name = "records"
    default = True

    def ready(self):
        pre_migrate.connect(add_extensions, sender=self)
