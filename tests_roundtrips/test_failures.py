"""
A save that fails leaves nothing behind. These commit for real, unlike ``effect_of()``, which
takes back what it looks at and would hide that Backroom didn't.
"""

import functools
import gc
import tempfile
import threading
from pathlib import Path
from unittest import mock, skipIf, skipUnless

import django
from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection, transaction
from django.test import TransactionTestCase, override_settings
from records import models

from tests.round_trips import (
    Refused,
    RoundTripMixin,
    differences,
    filled_in,
    tables,
    with_changes,
)
from tests_roundtrips.base import RecordMixin, make_places


class Broken(Exception):
    """Raised by a test, so that nothing else can pass for it."""


def in_both_admins(test):
    """Runs a test in Backroom, and then the same in Django's admin."""

    @functools.wraps(test)
    def run(self):
        for site in (self.backroom, self.django):
            with self.subTest(site=site):
                self.committed.clear()
                test(self, site)

    return run


class FailureTestCase(RecordMixin, RoundTripMixin, TransactionTestCase):
    def setUp(self):
        user = get_user_model().objects.create_superuser("root", password="pw")
        self.client.force_login(user)
        self.places = make_places()
        self.committed = []

    def stored(self):
        """Everything in the database, with the change history."""
        log = LogEntry.objects.order_by("pk")
        return {**tables(), "admin.LogEntry": {e.pk: {"e": str(e)} for e in log}}

    def hooked(self, model, hook, before=None, after=None):
        """A project's own hook that does something before or after what Django's does."""
        cls = type(admin.site._registry[model])
        original = getattr(cls, hook)

        def hooked(*args, **kwargs):
            transaction.on_commit(lambda: self.committed.append(hook))
            if before:
                before()
            result = original(*args, **kwargs)
            if after:
                after()
            return result

        return mock.patch.object(cls, hook, hooked)

    def assert_nothing_left(self, model, hook, url, values, check=None, **options):
        """
        Sends a form whose save fails after a hook has done its work. ``check`` looks at
        what's written by then.
        """
        before, reached = self.stored(), []

        def fail():
            if check:
                check()
            reached.append(hook)
            raise Broken(hook)

        with self.hooked(model, hook, after=fail), self.assertRaises(Broken):
            self.send(url, values, **options)
        self.assertEqual(reached, [hook])
        self.assertEqual(differences(before, self.stored()), {})
        self.assertEqual(self.committed, [])

    def make_parent(self):
        parent = models.Parent.objects.create(name="One")
        for index in range(2):
            line = parent.lines.create(name=f"line {index}", place=self.places[index])
            line.places.set(self.places[:2])
        return parent


class ParentTests(FailureTestCase):
    """A parent with a row that's changed, one that's new and one that's deleted."""

    def edits(self, site, parent):
        values = self.open_form(self.address(site, parent))
        return with_changes(
            values,
            {
                "name": "New",
                "lines-0-name": "new line",
                "lines-0-places": [self.places[2].pk],
                "lines-1-DELETE": "on",
                "lines-2-name": "added",
            },
        )

    def assert_edited(self, parent):
        self.assertEqual(models.Parent.objects.get(pk=parent.pk).name, "New")
        lines = models.Line.objects.filter(parent=parent).order_by("pk")
        self.assertEqual([line.name for line in lines], ["new line", "added"])
        self.assertEqual(list(lines[0].places.all()), [self.places[2]])

    @in_both_admins
    def test_failure_after_related_rows(self, site):
        parent = self.make_parent()
        url, values = self.address(site, parent), self.edits(site, parent)
        self.assert_nothing_left(
            models.Parent,
            "save_related",
            url,
            values,
            check=lambda: self.assert_edited(parent),
        )

    @in_both_admins
    def test_the_same_without_a_failure(self, site):
        parent = self.make_parent()
        url, values = self.address(site, parent), self.edits(site, parent)
        entries = LogEntry.objects.count()
        with self.hooked(models.Parent, "save_related"):
            self.send(url, values)
        self.assert_edited(parent)
        self.assertEqual(LogEntry.objects.count(), entries + 1)
        self.assertEqual(self.committed, ["save_related"])

    @in_both_admins
    def test_change_that_fails_at_each_step(self, site):
        parent = self.make_parent()
        url, values = self.address(site, parent), self.edits(site, parent)
        for hook in ["save_model", "save_related", "log_change", "response_change"]:
            with self.subTest(hook=hook):
                self.assert_nothing_left(models.Parent, hook, url, values)
        # Sending the same form again still saves all of it.
        self.send(url, values)
        self.assert_edited(parent)

    @in_both_admins
    def test_new_object_that_fails_at_each_step(self, site):
        url = self.address(site, models.Parent(), "add")
        values = with_changes(
            self.open_form(url), {"name": f"New {site}", "lines-0-name": "line"}
        )
        for hook in ["save_model", "save_related", "log_addition", "response_add"]:
            with self.subTest(hook=hook):
                self.assert_nothing_left(models.Parent, hook, url, values)
        self.send(url, values)
        parent = models.Parent.objects.get(name=f"New {site}")
        self.assertEqual([line.name for line in parent.lines.all()], ["line"])

    @in_both_admins
    def test_copy_that_fails_at_each_step(self, site):
        parent = self.make_parent()
        url = self.address(site, parent)
        values = self.open_form(url)
        for hook in ["save_model", "save_related", "log_addition", "response_add"]:
            with self.subTest(hook=hook):
                self.assert_nothing_left(
                    models.Parent, hook, url, values, button="_saveasnew"
                )

    @in_both_admins
    def test_failure_at_the_commit(self, site):
        """Databases look at some rules only then, when everything seemed fine."""
        parent = self.make_parent()
        url, values = self.address(site, parent), self.edits(site, parent)
        before = self.stored()

        def point_to_nowhere():
            models.Line.objects.filter(parent=parent).update(place_id=99999)

        hooked = self.hooked(models.Parent, "save_related", after=point_to_nowhere)
        with hooked, self.assertRaises(IntegrityError):
            self.send(url, values)
        self.assertEqual(differences(before, self.stored()), {})
        self.assertEqual(self.committed, [])

    @in_both_admins
    def test_mistake_in_the_third_inline(self, site):
        parent = self.make_parent()
        url = self.address(site, parent)
        edits = {
            "name": "New",
            "lines-0-name": "new line",
            "keyed-0-name": "new key",
            "ordered-0-name": "third",
            "ordered-0-position": "first",
        }
        values, before = with_changes(self.open_form(url), edits), self.stored()
        with self.assertRaises(Refused) as caught:
            self.send(url, values)
        self.assertIn("ordered-0-position", str(caught.exception.response.content))
        self.assertEqual(differences(before, self.stored()), {})
        returned = filled_in(caught.exception.response)
        for name, typed in edits.items():
            if name != "ordered-0-position":  # A box for numbers can't show it.
                self.assertEqual(returned[name], [typed])
        self.send(url, with_changes(returned, {"ordered-0-position": "7"}))
        parent.refresh_from_db()
        self.assertEqual(parent.name, "New")
        names = parent.lines.order_by("pk").values_list("name", flat=True)
        self.assertEqual(list(names), ["new line", "line 1"])
        self.assertEqual([row.name for row in parent.keyed.all()], ["new key"])
        rows = parent.ordered.values_list("name", "position")
        self.assertEqual(list(rows), [("third", 7)])

    @in_both_admins
    def test_permission_that_was_taken_away(self, site):
        parent = self.make_parent()
        user = get_user_model().objects.create_user(site, password="pw", is_staff=True)
        self.client.force_login(user)
        everything = Permission.objects.filter(content_type__app_label="records")
        for left in (["view_parent"], []):
            with self.subTest(left=left):
                user.user_permissions.set(everything)
                url, values = self.address(site, parent), self.edits(site, parent)
                user.user_permissions.set(
                    everything.exclude(codename="change_parent").exclude(
                        codename="" if left else "view_parent"
                    )
                )
                before = self.stored()
                with self.assertRaises(Refused) as caught:
                    self.send(url, values)
                self.assertEqual(caught.exception.response.status_code, 403)
                self.assertEqual(differences(before, self.stored()), {})
        # It was only the permission.
        user.user_permissions.set(everything)
        self.send(url, values)
        self.assert_edited(parent)

    @in_both_admins
    def test_object_deleted_by_someone_else(self, site):
        parent = self.make_parent()
        url, values = self.address(site, parent), self.edits(site, parent)
        parent.delete()
        before = self.stored()
        response = self.send(url, values)
        self.assertEqual(response["Location"], site)
        self.assertContains(self.client.get(site), "Perhaps it was deleted?")
        self.assertEqual(differences(before, self.stored()), {})

    @skipUnless(connection.vendor == "postgresql", "SQLite lets one write at a time.")
    @in_both_admins
    def test_object_deleted_during_the_save(self, site):
        """
        Django's ``save()`` adds a row again that's gone by then, in both admins. It takes a
        lock on the row to prevent that, and neither has one.
        """
        parent = self.make_parent()
        url = self.address(site, parent)
        values = with_changes(self.open_form(url), {"name": "New"})

        def delete():
            try:
                models.Parent.objects.get(pk=parent.pk).delete()
            finally:
                connection.close()

        def delete_elsewhere():
            other = threading.Thread(target=delete)
            other.start()
            other.join()
            self.assertFalse(models.Parent.objects.filter(pk=parent.pk).exists())

        with self.hooked(models.Parent, "save_model", before=delete_elsewhere):
            self.send(url, values)
        parent.refresh_from_db()
        self.assertEqual(parent.name, "New")
        self.assertEqual(parent.lines.count(), 0)

    @in_both_admins
    def test_sending_a_saved_form_again(self, site):
        """
        As after an answer that got lost. A form has no mark that tells it was saved, so a new
        row is there twice. That's why the page says to look before saving again.
        """
        parent = self.make_parent()
        url = self.address(site, parent)
        edits = {"name": "New", "lines-0-name": "new line", "lines-2-name": "added"}
        values = with_changes(self.open_form(url), edits)
        self.send(url, values)
        self.send(url, values)
        parent.refresh_from_db()
        self.assertEqual(parent.name, "New")
        names = parent.lines.order_by("pk").values_list("name", flat=True)
        self.assertEqual(list(names), ["new line", "line 1", "added", "added"])


class OtherFormTests(FailureTestCase):
    @in_both_admins
    def test_relations_to_many(self, site):
        obj = models.Relation.objects.create(name="One")
        obj.many.set(self.places[:2])
        url = self.address(site, obj)
        changes = {"name": "New", "many": [self.places[2].pk]}
        values = with_changes(self.open_form(url), changes)

        def check():
            self.assertEqual(list(obj.many.all()), [self.places[2]])

        self.assert_nothing_left(models.Relation, "save_related", url, values, check)
        self.send(url, values)
        check()

    @in_both_admins
    def test_second_row_of_a_list(self, site):
        if site == self.django and django.VERSION < (4, 2):
            return  # It kept the first row until then. Backroom never does.
        models.Listed.objects.all().delete()
        rows = [models.Listed.objects.create(name=f"row {n}") for n in range(2)]
        url = self.address(site, rows[0], "changelist")
        changes = {"form-0-text": "a", "form-1-text": "b"}
        values = with_changes(self.open_form(url), changes)
        before, saved = self.stored(), []

        def fail_at_the_second():
            saved.append(models.Listed.objects.exclude(text="").count())
            if len(saved) == 2:
                raise Broken

        hooked = self.hooked(models.Listed, "save_model", after=fail_at_the_second)
        with hooked, self.assertRaises(Broken):
            self.send(url, values, "_save")
        self.assertEqual(saved, [1, 2])
        self.assertEqual(differences(before, self.stored()), {})
        self.assertEqual(self.committed, [])
        self.send(url, values, "_save")
        texts = models.Listed.objects.order_by("pk").values_list("text", flat=True)
        self.assertEqual(list(texts), ["a", "b"])


class FileTests(FailureTestCase):
    """The database can take back a save, but not a file that's in the storage by then."""

    def setUp(self):
        super().setUp()
        self.use_own_media()

    def replace_file(self, site):
        obj = models.Attachment(name="One")
        obj.file.save("old.txt", ContentFile(b"old"))
        url = self.address(site, obj)
        values = with_changes(self.open_form(url), {"name": "New"})
        return obj, url, values

    def files(self, obj):
        folder = Path(obj.file.path).parent
        return sorted(path.read_bytes() for path in folder.iterdir())

    @in_both_admins
    def test_storage_that_fails(self, site):
        obj, url, values = self.replace_file(site)
        before, files = self.stored(), self.files(obj)
        new = {"file": SimpleUploadedFile("new.txt", b"new")}
        full = mock.patch.object(FileSystemStorage, "_save", side_effect=Broken)
        with full, self.assertRaises(Broken):
            self.send(url, values, files=new)
        self.assertEqual(differences(before, self.stored()), {})
        self.assertEqual(self.files(obj), files)

    @in_both_admins
    def test_failure_after_the_file_is_stored(self, site):
        obj, url, values = self.replace_file(site)
        files = self.files(obj)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        # Every upload goes through a file, as a large one does.
        with override_settings(
            FILE_UPLOAD_TEMP_DIR=folder.name, FILE_UPLOAD_MAX_MEMORY_SIZE=0
        ):
            new = {"file": SimpleUploadedFile("new.txt", b"new")}
            self.assert_nothing_left(
                models.Attachment, "save_model", url, values, files=new
            )
        gc.collect()
        self.assertEqual(list(Path(folder.name).iterdir()), [])
        obj.refresh_from_db()
        self.assertEqual(obj.file.read(), b"old")
        obj.file.close()
        # Nothing points to the new one. Django leaves it to the project to tidy up.
        self.assertEqual(self.files(obj), sorted([*files, b"new"]))


class MessageTests(FailureTestCase):
    @skipIf(django.VERSION < (3, 0), "Its test client can't look at an error page.")
    @in_both_admins
    def test_message_after_a_failed_commit(self, site):
        """
        Django's hooks leave their message before the commit, and it's shown on the next page,
        in both admins. The answer itself is an error, and nothing is stored.
        """
        obj = models.Relation.objects.create(name="One")
        url = self.address(site, obj)
        values = with_changes(self.open_form(url), {"name": "New"})
        before = self.stored()
        self.client.raise_request_exception = False

        def point_to_nowhere():
            models.Relation.objects.update(plain_id=99999)

        hooked = self.hooked(models.Relation, "save_related", after=point_to_nowhere)
        with hooked, self.assertLogs("django"), self.assertRaises(Refused) as caught:
            self.send(url, values)
        self.assertEqual(caught.exception.response.status_code, 500)
        self.assertEqual(differences(before, self.stored()), {})
        self.assertContains(self.client.get(site), "changed successfully")
