"""Saving the sample data without a change leaves it as it is."""

import tempfile
from io import StringIO

from django.core.management import call_command
from django.test import TestCase, override_settings
from tickets.models import User

from tests.round_trips import NOT_TRIED, RoundTripMixin


class HelpDeskRoundTrips(RoundTripMixin, TestCase):
    forgives_microseconds = True

    def test_unchanged(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        with override_settings(MEDIA_ROOT=folder.name, DEBUG=True):
            call_command("seed_helpdesk", verbosity=0, stdout=StringIO())
            self.client.force_login(User.objects.get(username="admin"))
            self.assertGreater(len(self.assert_all_untouched(django=NOT_TRIED)), 3)
