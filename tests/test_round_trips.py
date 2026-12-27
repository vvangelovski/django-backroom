"""
Saving the shop's sample data without a change leaves it as it is. All the kinds of fields
are in tests_roundtrips.
"""

import tempfile
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings

from .round_trips import RoundTripMixin


class ShopRoundTrips(RoundTripMixin, TestCase):
    forgives_microseconds = True

    def test_unchanged(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        with override_settings(MEDIA_ROOT=folder.name, DEBUG=True):
            call_command("seed_shop", verbosity=0, stdout=StringIO())
            user = get_user_model().objects.create_superuser("root", password="pw")
            self.client.force_login(user)
            self.assertGreater(len(self.assert_all_untouched()), 5)
