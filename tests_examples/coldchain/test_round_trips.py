"""Saving the sample data without a change leaves it as it is."""

from tests.round_trips import NOT_TRIED, RoundTripMixin
from tests_examples import ExampleTestCase


class ColdChainRoundTrips(RoundTripMixin, ExampleTestCase):
    seed = "seed_coldchain"
    forgives_microseconds = True
    # 100,000 rows, which no form shows.
    ignored_tables = ["chain.Reading"]

    def test_unchanged(self):
        self.log_in("admin")
        # The duty of someone who has left can't be saved.
        tried = self.assert_all_untouched(django=NOT_TRIED, leave_out={"chain.Duty"})
        self.assertGreater(len(tried), 3)
