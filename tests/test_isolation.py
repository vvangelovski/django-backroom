"""Guards for the project's main promise: Django's admin internals stay isolated."""

import re
from pathlib import Path

from django import forms
from django.apps import apps
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

import backroom
from backroom.apps import BackroomConfig
from backroom.compat import third_party_media

PACKAGE = Path(backroom.__file__).parent


class IsolationTests(SimpleTestCase):
    def test_only_compat_imports_django_admin(self):
        # The agent skill's script opens Django's admin to compare. Backroom never runs it.
        allowed = ["compat.py", "compare_admins.py"]
        offenders = [
            path.name
            for path in PACKAGE.rglob("*.py")
            if path.name not in allowed and "django.contrib.admin" in path.read_text()
        ]
        self.assertEqual(offenders, [])

    def test_templates_do_not_use_django_admin(self):
        pattern = re.compile(
            r"""{%\s*(extends|include|static)\s+["']admin/|{%\s*load[^%]*\badmin_"""
        )
        offenders = [
            path.name
            for path in PACKAGE.rglob("*.html")
            if pattern.search(path.read_text())
        ]
        self.assertEqual(offenders, [])

    def test_no_jquery(self):
        offenders = [
            path.name
            for path in PACKAGE.rglob("*.js")
            if "jquery" in path.read_text().lower()
        ]
        self.assertEqual(offenders, [])

    def test_project_assets_are_kept(self):
        media = third_party_media(
            forms.Media(
                css={"all": ["admin/css/base.css", "shop/form.css"]},
                js=[
                    "admin/js/core.js",
                    "admin/js/inlines.min.js",
                    "shop/form.js",
                    "https://cdn.example/a.js",
                    "admin/tool/tool.js",
                ],
            )
        )
        html, needs_load = media
        self.assertTrue(needs_load)
        for left_out in ["base.css", "core.js", "inlines"]:
            self.assertNotIn(left_out, html)
        for kept in [
            "shop/form.css",
            "shop/form.js",
            "https://cdn.example/a.js",
            "admin/tool/tool.js",  # The project's own, in Django's folder.
        ]:
            self.assertIn(kept, html)


class InstallTests(TestCase):
    def test_our_configuration_is_used(self):
        self.assertIsInstance(apps.get_app_config("backroom"), BackroomConfig)

    def test_no_migration_is_missing(self):
        call_command(
            "makemigrations", "backroom", check=True, dry_run=True, verbosity=0
        )
