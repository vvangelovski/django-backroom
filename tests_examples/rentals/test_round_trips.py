"""Saving the sample data without a change leaves it as it is."""

from tests.round_trips import NOT_TRIED, RoundTripMixin
from tests_examples import ExampleTestCase


class RentalsRoundTrips(RoundTripMixin, ExampleTestCase):
    seed = "seed_rentals"
    forgives_microseconds = True

    def test_unchanged(self):
        self.log_in("admin")
        tried = self.assert_all_untouched(django=NOT_TRIED)
        self.assertGreater(len(tried), 3)
