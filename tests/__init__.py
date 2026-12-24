from unittest import skipIf

import django
from django.db import connection

from . import older  # noqa: F401


def since(*version):
    """For a test of something that Django itself has since this version."""
    name = ".".join(map(str, version))
    return skipIf(version > django.VERSION, f"New in Django {name}")


def logged(label):
    """How the change log names a field: by its label, since Django 3.0."""
    return label if django.VERSION >= (3, 0) else label.lower()


def records_who(test):
    """For a test of who has a form open. SQLite needs a setting for it. See live.md."""
    is_off = django.VERSION < (5, 1) and connection.vendor == "sqlite"
    return skipIf(is_off, "SQLite can't be set to IMMEDIATE before Django 5.1")(test)
