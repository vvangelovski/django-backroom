"""The hours that clocks skip and repeat, in the zone of the server."""

import datetime
from unittest import mock

from django.test import override_settings
from django.utils import timezone
from records import models

from tests_roundtrips.base import RecordTestCase, utc

SKOPJE, UTC = "Europe/Skopje", "UTC"
MARCH, OCTOBER = "2025-03-30", "2025-10-26"
REFUSED = None
# What's typed, and the moment that's stored for it in each zone.
CASES = [
    (MARCH, "01:59:59", utc(2025, 3, 30, 0, 59, 59), utc(2025, 3, 30, 1, 59, 59)),
    (MARCH, "02:00:00", REFUSED, utc(2025, 3, 30, 2)),
    (MARCH, "02:30:00", REFUSED, utc(2025, 3, 30, 2, 30)),
    (MARCH, "03:00:00", utc(2025, 3, 30, 1), utc(2025, 3, 30, 3)),
    (OCTOBER, "01:59:59", utc(2025, 10, 25, 23, 59, 59), utc(2025, 10, 26, 1, 59, 59)),
    (OCTOBER, "02:00:00", REFUSED, utc(2025, 10, 26, 2)),
    (OCTOBER, "02:30:00", REFUSED, utc(2025, 10, 26, 2, 30)),
    (OCTOBER, "03:00:00", utc(2025, 10, 26, 2), utc(2025, 10, 26, 3)),
    ("2024-02-29", "00:00:00", utc(2024, 2, 28, 23), utc(2024, 2, 29)),
]


class ZoneTests(RecordTestCase):
    def make(self, **values):
        values = {
            "at": utc(2025, 1, 15, 12),
            "day": datetime.date(2024, 2, 29),
            **values,
        }
        return models.Moment.objects.create(name="One", **values)

    def test_the_installed_zones(self):
        """The cases below only mean something if these clocks change when they should."""
        with override_settings(TIME_ZONE=SKOPJE):
            zone = timezone.get_current_timezone()
            for moment, hours in [
                (utc(2025, 3, 30, 0, 59, 59), 1),
                (utc(2025, 3, 30, 1), 2),
                (utc(2025, 10, 26, 0, 59, 59), 2),
                (utc(2025, 10, 26, 1), 1),
            ]:
                offset = moment.astimezone(zone).utcoffset()
                self.assertEqual(offset, datetime.timedelta(hours=hours), moment)

    def test_typed_times(self):
        """As in Django's admin: exactly this moment, or a mistake and nothing stored."""
        for number, zone in [(0, SKOPJE), (1, UTC)]:
            for day, time, *moments in CASES:
                moment, typed = moments[number], {"at_0": day, "at_1": time}
                case = self.subTest(zone=zone, typed=typed)
                with case, override_settings(TIME_ZONE=zone):
                    obj = self.make()
                    if moment is REFUSED:
                        self.assert_refused(obj, typed)
                        continue
                    self.assert_saves(obj, typed, {"at": moment})
                    # And back again: the box shows what was typed.
                    obj = self.make(at=moment)
                    shown = self.open_form(self.address(self.backroom, obj))
                    self.assertEqual(shown["at_0"] + shown["at_1"], [day, time])
                    self.assert_untouched(obj)

    def test_a_refused_time_is_shown_with_its_mistake(self):
        obj = self.make()
        url = self.address(self.backroom, obj)
        values = {**self.open_form(url), "at_0": MARCH, "at_1": "02:30:00"}
        response = self.client.post(url, values)
        self.assertEqual(response.status_code, 422)
        page = response.content.decode()
        self.assertIn("2025-03-30 02:30:00 couldn", page)

    def test_another_field_leaves_the_day_alone(self):
        """In a zone whose midnight is another day in UTC, and at an hour when it is."""
        obj = self.make()
        for zone in ["Pacific/Kiritimati", "Pacific/Pago_Pago", SKOPJE, UTC]:
            for hour in [0, 12, 23]:
                now = mock.Mock(return_value=utc(2025, 3, 30, hour, 30))
                case = self.subTest(zone=zone, hour=hour)
                clock = mock.patch.object(timezone, "now", now)
                with case, clock, override_settings(TIME_ZONE=zone):
                    self.assert_saves(obj, {"name": "Two"}, {"name": "Two"})

    def test_a_day_that_only_leap_years_have(self):
        obj = self.make(day=None)
        for typed, day in [
            ("2024-02-29", (2024, 2, 29)),
            ("2000-02-29", (2000, 2, 29)),
        ]:
            self.assert_saves(obj, {"day": typed}, {"day": datetime.date(*day)})
        for typed in ["2025-02-29", "1900-02-29", "2025-02-30", "2025-13-01", "soon"]:
            with self.subTest(typed=typed):
                self.assert_refused(obj, {"day": typed})
