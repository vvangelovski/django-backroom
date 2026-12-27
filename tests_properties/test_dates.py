"""Dates keep their year, month and day, however long ago they are."""

import calendar
import datetime

from hypothesis import example, given
from hypothesis import strategies as st
from records import models

from tests_properties.base import LANGUAGES, PropertyTestCase, examples

LEAP_YEARS = [year for year in range(1, 10000) if calendar.isleap(year)]
DAYS = st.one_of(
    st.dates(),
    st.dates(max_value=datetime.date(99, 12, 31)),
    # The last day of a century, and the first of the next one.
    st.builds(
        lambda century, end: (
            datetime.date(century * 100, 12, 31)
            if end
            else datetime.date(century * 100 + 1, 1, 1)
        ),
        st.integers(1, 99),
        st.booleans(),
    ),
    # The years that end in 00.
    st.builds(
        datetime.date,
        st.integers(1, 99).map(lambda century: century * 100),
        st.sampled_from([2, 12]),
        st.integers(1, 28),
    ),
    st.sampled_from(LEAP_YEARS).map(lambda year: datetime.date(year, 2, 29)),
)


def kept_and_changed(language):
    def test(self, old, new):
        with self.example(models.Moment, language):
            obj = self.store(models.Moment, day=old)
            self.assert_kept(obj)
            # A box for dates sends them like this in every language.
            typed = new.isoformat() if new else ""
            changed = {} if old == new else {"day": new}
            self.assert_saves(obj, {"day": typed}, changed)

    return test


class DateProperties(PropertyTestCase):
    """A test for each language, since Django's own box follows it."""


for language, called in LANGUAGES.items():
    test = kept_and_changed(language)
    test.__name__ = f"test_kept_and_changed_{called.lower()}"
    test.__qualname__ = f"DateProperties.{test.__name__}"
    test = example(old=datetime.date(26, 2, 1), new=datetime.date(2026, 2, 1))(test)
    test = example(old=datetime.date(2000, 2, 29), new=None)(test)
    test = example(old=None, new=datetime.date(1, 1, 1))(test)
    test = given(old=st.none() | DAYS, new=st.none() | DAYS)(test)
    setattr(DateProperties, test.__name__, examples(test))
