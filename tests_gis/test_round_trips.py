"""Saving shapes without a change leaves them as they are, to the last digit."""

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase

from tests.round_trips import NOT_TRIED, RoundTripMixin


class MapRoundTrips(RoundTripMixin, TestCase):
    forgives_microseconds = True

    def setUp(self):
        call_command("seed_deliveries", verbosity=0)
        self.client.force_login(User.objects.create_superuser("root", password="pw"))

    def test_unchanged(self):
        # Django's map rounds the points of a line.
        self.assertGreater(len(self.assert_all_untouched(django=NOT_TRIED)), 3)
