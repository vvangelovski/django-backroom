"""
Round trips with values that Hypothesis makes up. The hand-picked ones, which also run
without Hypothesis, are in tests_roundtrips.
"""

import contextlib
import os

from django.conf import settings as project
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.test import override_settings
from django.utils import translation
from hypothesis import settings
from hypothesis.extra.django import TestCase

from tests.round_trips import DIFFERENT, SAME, Refused, RoundTripMixin, filled_in
from tests_roundtrips.base import RecordMixin

EXAMPLES = os.environ.get("PROPERTY_EXAMPLES")

# Without PROPERTY_EXAMPLES, every run tries the same values. With it, each run makes up
# new ones, and tries what failed the last time first.
examples = settings(
    max_examples=int(EXAMPLES or 20),
    derandomize=EXAMPLES is None,
    # An example opens and saves several forms, and compares all tables. How long that
    # takes depends on the computer, and isn't what's tested here.
    deadline=None,
)

LANGUAGES = {"en": "English", "de": "German", "nl": "Dutch"}


class PropertyTestCase(RecordMixin, RoundTripMixin, TestCase):
    """Each example has a transaction of its own, and so needs its own sign-in."""

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_superuser("root", password="pw")

    @contextlib.contextmanager
    def example(self, model, language="en", grouped=False):
        """Nothing is left of the example before, and nothing stays of this one."""
        self.assertEqual(model.objects.count(), 0)
        self.assertEqual(Session.objects.count(), 0)
        self.assertEqual(translation.get_language(), project.LANGUAGE_CODE)
        self.assertFalse(project.USE_THOUSAND_SEPARATOR)
        changed = override_settings(
            LANGUAGE_CODE=language, USE_THOUSAND_SEPARATOR=grouped
        )
        with changed, translation.override(language):
            self.client.force_login(self.user)
            yield

    def store(self, model, **values):
        """An object as the database has it, which is to be what was asked for."""
        obj = model.objects.get(pk=model.objects.create(name="One", **values).pk)
        self.assertEqual({name: getattr(obj, name) for name in values}, values)
        return obj

    def assert_kept(self, obj, django=SAME):
        """Neither saving it as it is nor a new name changes anything else."""
        self.assert_untouched(obj, django=django)
        self.assert_saves(obj, {"name": "Two"}, {"name": "Two"}, django=django)

    def assert_corrected(self, obj, field, wrong, typed, stored):
        """
        A wrong value is refused with a mistake at its box, and nothing is stored. Sending
        the page that came back, with only that box corrected, stores the right one.
        """
        refused = []

        def send_wrong():
            try:
                self.save(obj, {field: wrong})
            except Refused as error:
                refused.append(error.response)

        self.assertEqual(self.effect_of(send_wrong), {})
        self.assertEqual(len(refused), 1, f"{wrong!r} was saved")
        self.assertEqual(list(refused[0].context["form"].errors), [field])
        page = filled_in(refused[0])
        self.assertEqual(page[field], [wrong])
        url = self.address(self.backroom, obj)
        found = self.effect_of(lambda: self.send(url, {**page, field: [typed]}))
        key = f"{obj._meta.concrete_model._meta.label} {obj.pk} {field}"
        old = getattr(obj, field)
        self.assertEqual(self.new_values(found), {} if old == stored else {key: stored})


def differs_if(different):
    return DIFFERENT if different else SAME
