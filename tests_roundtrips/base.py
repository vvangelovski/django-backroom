import datetime
import tempfile

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from records import models

from tests.round_trips import RoundTripMixin


def utc(*args):
    return datetime.datetime(*args, tzinfo=datetime.timezone.utc)


def make_places():
    """Keys with and without a thousands separator, and codes that need quoting."""
    kinds = [(1, "a", True), (2, "b 2", True), (1234, "c&d", True), (12345, "é", False)]
    return [
        models.Place.objects.create(pk=key, name=f"Place {key}", code=code, is_open=yes)
        for key, code, yes in kinds
    ]


def make_coded():
    """Keys that Django has to write in another way in an address."""
    return [
        models.Coded.objects.create(key=key, name=key)
        for key in ["a/b", "c d", "q\"'", "_5F"]
    ]


class RecordMixin:
    # What saving changes on purpose: a time stamp, and a save() that counts.
    touched_by_saving = {"records.Moment": {"modified"}, "records.Own": {"saved"}}

    def use_own_media(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        changed = override_settings(MEDIA_ROOT=folder.name)
        changed.enable()
        self.addCleanup(changed.disable)


class RecordTestCase(RecordMixin, RoundTripMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_superuser("root", password="pw")

    def setUp(self):
        self.client.force_login(self.user)

    def each(self, check, model, values, **fixed):
        """Check an object for each value of each field, one after the other."""
        for field, options in values.items():
            for value in options:
                with self.subTest(model=model.__name__, field=field, value=value):
                    check(
                        model.objects.create(**{"name": "One", **fixed, field: value})
                    )

    def in_few(self, model, values):
        """The same values in as few objects as they fit in, for tests that repeat."""
        return [
            model.objects.create(
                name="One", **{f: v[row] for f, v in values.items() if row < len(v)}
            )
            for row in range(max(map(len, values.values())))
        ]
