from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.utils import timezone
from homes.models import Booking, Cleaning, Guest, Home, Season

from tests_examples import ExampleTestCase


class RentalsTests(ExampleTestCase):
    seed = "seed_rentals"

    def setUp(self):
        self.today = timezone.localdate()
        self.home = Home.objects.get(name="Lighthouse Cottage")
        self.home.seasons.all().delete()
        # Later than the sample data goes.
        self.arrival = self.today + timedelta(days=200)

    def book(self, nights=3, **values):
        booking = Booking(
            home=self.home,
            guest=Guest.objects.first(),
            arrival=self.arrival,
            departure=self.arrival + timedelta(days=nights),
            **values,
        )
        booking.price = booking.usual_price()
        booking.save()
        return booking

    def test_each_account_opens_what_it_may_see(self):
        self.assertEqual(self.open_everything("cleaner"), ["Cleaning"])
        self.assertIn("Booking", self.open_everything("bookings"))
        self.assertIn("Home", self.open_everything("homes"))
        self.assertIn("User", self.open_everything("admin"))

    def test_the_sample_pictures(self):
        self.log_in("homes")
        page = self.client.get(self.url(Home))
        self.assertContains(page, '<img src="/media/homes/', count=6)

    def test_each_night_has_the_price_of_its_season(self):
        Season.objects.create(
            home=self.home,
            name="Fair",
            first=self.arrival + timedelta(days=1),
            last=self.arrival + timedelta(days=1),
            nightly_price=300,
        )
        self.assertEqual(self.book().price, 120 + 300 + 120)
        self.assertEqual(
            Booking(
                home=self.home,
                arrival=self.arrival,
                departure=self.arrival + timedelta(days=1),
                with_pet=True,
            ).usual_price(),
            145,
        )

    def test_a_home_is_not_let_twice(self):
        first = self.book()
        self.log_in("bookings")
        data = {
            "home": self.home.pk,
            "guest": first.guest_id,
            "arrival": first.arrival + timedelta(days=2),
            "departure": first.arrival + timedelta(days=6),
            "people": 2,
            "status": "requested",
            "booked_0": "2026-12-01",
            "booked_1": "12:00",
        }
        response = self.client.post(self.url(Booking, "add"), data)
        self.assertContains(response, "The home is taken then", status_code=422)
        # The day someone leaves is free for the next.
        data["arrival"] = first.departure
        self.client.post(self.url(Booking, "add"), data)
        self.assertEqual(Booking.objects.latest("pk").price, 3 * 120)

    def test_a_changed_stay_has_a_new_price(self):
        booking = self.book()
        self.log_in("bookings")
        address = self.url(Booking, "change", booking.pk)
        later = str(booking.departure + timedelta(days=1))
        self.save(address, departure=later)
        booking.refresh_from_db()
        self.assertEqual(booking.price, 4 * 120)

    def test_the_cleaning_follows_the_booking(self):
        booking = self.book()
        cleaning = booking.cleaning
        self.assertEqual(cleaning.day, booking.departure)
        self.assertEqual(cleaning.cleaner.username, "cleaner")
        self.log_in("bookings")
        later = booking.departure + timedelta(days=1)
        address = self.url(Booking, "change", booking.pk)
        self.save(address, departure=str(later))
        cleaning.refresh_from_db()
        self.assertEqual(cleaning.day, later)
        # A day that someone chose stays, unless they'd still be there.
        chosen = later + timedelta(days=1)
        Cleaning.objects.filter(pk=cleaning.pk).update(day=chosen)
        booking.refresh_from_db()
        booking.save()
        cleaning.refresh_from_db()
        self.assertEqual(cleaning.day, chosen)
        self.press(booking, "cancel")
        self.assertFalse(Cleaning.objects.filter(pk=cleaning.pk).exists())
        # What's been done stays on the record.
        done = self.book()
        Cleaning.objects.filter(booking=done).update(is_done=True)
        self.press(done, "cancel")
        self.assertTrue(Cleaning.objects.filter(booking=done).exists())

    def test_the_price_is_explained(self):
        booking = self.book(with_pet=True)
        self.log_in("bookings")
        page = self.client.get(self.url(Booking, "change", booking.pk))
        self.assertContains(page, "3 × 120.00 + 25.00 for the pet = 385.00")

    def test_several_at_once(self):
        booking = self.book()
        self.log_in("bookings")
        ticked = {"action": "confirm_all", "_selected_action": booking.pk}
        self.client.post(self.url(Booking), ticked)
        booking.refresh_from_db()
        self.assertEqual(booking.status, "confirmed")
        Cleaning.objects.filter(booking=booking).update(cleaner=None)
        cleaner = User.objects.get(username="cleaner")
        cleaning = booking.cleaning
        for name, message in [
            (f"give_to_{cleaner.pk}", "1 given to cleaner."),
            ("finish_all", "0 marked as done."),
        ]:
            ticked = {"action": name, "_selected_action": cleaning.pk}
            page = self.client.post(self.url(Cleaning), ticked, follow=True)
            self.assertContains(page, message)

    def test_the_door_code_only_on_the_day(self):
        self.log_in("cleaner")
        Cleaning.objects.filter(home=self.home).delete()
        cleaning = Cleaning.objects.create(
            home=self.home, day=self.today, cleaner=self.user
        )
        address = self.url(Cleaning, "change", cleaning.pk)
        code = str(self.home.lock_settings["code"])
        self.assertContains(self.client.get(address), code)
        Cleaning.objects.update(day=self.arrival)
        self.assertNotContains(self.client.get(address), code)

    def test_an_agreed_price_stays(self):
        booking = self.book()
        Booking.objects.filter(pk=booking.pk).update(price=300)
        self.log_in("bookings")
        address = self.url(Booking, "change", booking.pk)
        later = str(booking.departure + timedelta(days=1))
        response = self.client.post(
            address, self.form_data(address, departure=later), follow=True
        )
        booking.refresh_from_db()
        self.assertEqual(booking.price, Decimal(300))
        self.assertIn("someone agreed on", self.messages(response)[0])

    def test_half_past_one_is_no_cleaning_time(self):
        self.log_in("homes")
        address = self.url(Home, "change", self.home.pk)
        response = self.save(address, cleaning_time="1:30")
        self.assertContains(response, "Write 1:30:00", status_code=422)
        self.assertEqual(self.save(address, cleaning_time="1:30:00").status_code, 302)

    def test_seasons_must_not_overlap(self):
        self.log_in("homes")
        address = self.url(Home, "change", self.home.pk)
        rows = {"seasons-TOTAL_FORMS": 2}
        for number, name in enumerate(["Spring", "Summer"]):
            rows |= {
                f"seasons-{number}-name": name,
                f"seasons-{number}-first": "2027-04-01",
                f"seasons-{number}-last": "2027-06-01",
                f"seasons-{number}-nightly_price": "150",
            }
        response = self.save(address, **rows)
        self.assertContains(response, "Spring and Summer overlap.", status_code=422)

    def test_a_cleaner_reports_on_their_own_work_only(self):
        self.log_in("cleaner")
        mine = Cleaning.objects.create(
            home=self.home, day=self.today, cleaner=self.user
        )
        later = Cleaning.objects.create(
            home=self.home, day=self.arrival, cleaner=self.user
        )
        self.press(mine, "finish")
        self.press(later, "finish")
        mine.refresh_from_db()
        later.refresh_from_db()
        self.assertTrue(mine.is_done)
        self.assertFalse(later.is_done)
        self.press(mine, "reopen")
        address = self.url(Cleaning, "change", mine.pk)
        self.client.post(
            address, {"remarks": "The tap drips.", "day": "2027-01-01", "is_done": "on"}
        )
        mine.refresh_from_db()
        self.assertEqual(
            (mine.remarks, mine.day, mine.is_done),
            ("The tap drips.", self.today, False),
        )
        Cleaning.objects.filter(pk=mine.pk).update(cleaner=1)
        self.assertNotEqual(self.client.get(address).status_code, 200)
