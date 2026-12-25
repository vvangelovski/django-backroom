import gzip
from datetime import timedelta
from io import StringIO
from pathlib import Path
from unittest import mock

from chain import alarms, exports
from chain.models import (
    Alarm,
    Customer,
    Duty,
    Goods,
    Note,
    Place,
    Reading,
    Report,
    Sensor,
    Trip,
    Truck,
    User,
)
from chain.simulation import Simulation
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from backroom.models import Progress
from tests_examples import ExampleTestCase


class NowThread:
    """Does the work right away, in the transaction of the test."""

    def __init__(self, target, args, daemon):
        self.start = lambda: target(*args)


class ColdChainTestCase(ExampleTestCase):
    seed = "seed_coldchain"
    options = {"every": 15}

    def setUp(self):
        self.freezer = Place.objects.get(name="Freezer 2")
        self.alarm = Alarm.objects.get(place=self.freezer)
        self.now = timezone.now()

    def button(self, obj, name, **data):
        return self.client.post(
            self.url(type(obj), "action", "object", name, obj.pk), data, follow=True
        )

    def work(self):
        """Run what an action starts once its transaction ends."""
        self.enterContext(mock.patch("chain.admin.Thread", NowThread))
        self.enterContext(mock.patch.object(connection, "close"))
        return self.captureOnCommitCallbacks(execute=True)


class RoleTests(ColdChainTestCase):
    def test_each_account_opens_what_it_may_see(self):
        opened = {
            name: self.open_everything(name)
            for name in ("operator", "technician", "quality", "admin", "customer")
        }
        self.assertEqual(opened["customer"], ["Goods", "Report"])
        self.assertNotIn("Report", opened["technician"])
        self.assertIn("Report", opened["quality"])
        self.assertIn("Reading", opened["technician"])

    def test_customers_find_only_their_own(self):
        self.log_in("customer")
        others = Goods.objects.get(batch="PR-2087")
        page = self.client.get(self.url(Goods))
        self.assertContains(page, "FLU-2611")
        for text in ("PR-2087", "Blue Bay", "Orchard"):
            self.assertNotContains(page, text)
        page = self.client.get(self.url(Goods), {"q": "PR-2087"})
        self.assertContains(page, "0 goods")
        report = others.reports.get()
        for address in (
            self.url(Goods, "change", others.pk),
            self.url(Goods, "history", others.pk),
            self.url(Report, "change", report.pk),
            self.url(Report, "print", report.pk),
            self.url(Alarm, "change", self.alarm.pk),
            self.url(Place, "now", self.freezer.pk),
            self.url(Truck, "map"),
        ):
            response = self.client.get(address)
            # Django leads from an object that isn't there to the home page.
            self.assertIn(response.status_code, (302, 403, 404), address)
        photo = Note.objects.exclude(photo="").first().photo
        self.assertEqual(self.client.get(photo.url).status_code, 404)
        self.log_in("operator")
        self.assertEqual(self.client.get(photo.url).status_code, 200)

    def test_customers_get_no_drafts(self):
        draft = Report.objects.get(goods__batch="FLU-2611")
        self.log_in("customer")
        self.assertNotContains(self.client.get(self.url(Report)), "FLU-2611")
        address = self.url(Report, "print", draft.pk)
        self.assertEqual(self.client.get(address).status_code, 404)

    def test_the_home_page_of_each(self):
        self.log_in("operator")
        page = self.client.get(reverse("admin:index"))
        self.assertContains(page, "Rooms and trucks")
        self.assertContains(page, "Goran Iliev (asked)")
        self.log_in("customer")
        page = self.client.get(reverse("admin:index"))
        self.assertContains(page, "Insulin pens")
        self.assertNotContains(page, "Frozen prawns")
        self.assertNotContains(page, "On call now")


class PlaceTests(ColdChainTestCase):
    def test_a_site_counts_the_alarms_of_its_rooms(self):
        self.log_in("operator")
        rows = self.client.get(self.url(Place)).context["cl"].queryset
        counts = {place.name: place.open_alarms for place in rows}
        self.assertEqual(counts["Thessaloniki"], 1)
        self.assertEqual(counts["Belgrade"], 0)

    def test_what_can_be_inside_what(self):
        self.log_in("admin")
        room = Place.objects.get(name="Cold room 1")
        truck = Place.objects.get(name="Truck 1")
        for node, target, where in (
            (room, truck, "last-child"),
            (truck, room, "right"),
            (Place.objects.get(name="Skopje"), room, "last-child"),
        ):
            with self.assertRaisesMessage(Exception, "A "):
                Place.objects.move(node, target, where)
        address = self.url(Place, "change", room.pk)
        response = self.save(address, treebeard_ref_node=truck.pk)
        self.assertContains(response, "has to be inside a site", status_code=422)
        response = self.save(address, range=None)
        self.assertContains(response, "Say how warm it may be", status_code=422)

    def test_a_room_with_readings_stays(self):
        self.log_in("admin")
        for name in ("Freezer 2", "Thessaloniki"):
            place = Place.objects.get(name=name)
            address = self.url(Place, "delete", place.pk)
            self.assertEqual(self.client.get(address).status_code, 403)

    def test_the_map(self):
        self.log_in("operator")
        address = self.url(Truck, "map")
        self.assertContains(self.client.get(address), "<html")
        piece = self.client.get(address, headers={"Turbo-Frame": "trucks"})
        self.assertNotContains(piece, "<html")
        self.assertContains(piece, 'data-lat="41.6"')
        self.assertContains(piece, "Skopje to Thessaloniki")


class AlarmTests(ColdChainTestCase):
    def test_from_taking_to_closing(self):
        self.log_in("technician")
        self.button(self.alarm, "take")
        self.alarm.refresh_from_db()
        self.assertEqual(self.alarm.status, "taken")
        self.assertIsNone(self.alarm.passes_on)
        done = {"cause": "cooling", "measures": "Replaced the fuse."}
        response = self.button(self.alarm, "close", **done)
        self.assertContains(response, "still going on", status_code=422)
        Alarm.objects.filter(pk=self.alarm.pk).update(ended=self.now)
        response = self.button(self.alarm, "close", cause="cooling", measures="")
        self.assertContains(response, "required", status_code=422)
        self.button(self.alarm, "close", **done)
        self.alarm.refresh_from_db()
        self.assertEqual(self.alarm.status, "closed")
        self.assertIn("Replaced the fuse.", self.alarm.notes.last().text)
        # Only operators may open it again.
        self.button(self.alarm, "reopen")
        self.alarm.refresh_from_db()
        self.assertEqual(self.alarm.status, "closed")
        self.log_in("operator")
        self.button(self.alarm, "reopen")
        self.alarm.refresh_from_db()
        self.assertEqual((self.alarm.status, self.alarm.person), ("taken", self.user))

    def test_a_faulty_sensor_goes_out_of_use(self):
        self.log_in("operator")
        self.button(self.alarm, "take")
        self.button(self.alarm, "close", cause="sensor", measures="It’s broken.")
        self.assertFalse(Sensor.objects.get(pk=self.alarm.sensor_id).is_on)

    def test_handing_over(self):
        self.log_in("technician")
        colleague = User.objects.get(username="colleague")
        customer = User.objects.get(username="customer")
        response = self.button(self.alarm, "hand_over", person=customer.pk, text="Hi")
        self.assertContains(response, "Select a valid choice", status_code=422)
        self.button(self.alarm, "hand_over", person=colleague.pk, text="Bring a fuse.")
        self.alarm.refresh_from_db()
        self.assertEqual((self.alarm.person, self.alarm.status), (colleague, "new"))
        self.assertEqual(self.alarm.notes.last().text, "Bring a fuse.")

    def test_technicians_leave_the_alarms_of_others_alone(self):
        self.log_in("operator")
        self.button(self.alarm, "take")
        self.log_in("technician")
        address = self.url(Alarm, "change", self.alarm.pk)
        self.assertEqual(self.client.post(address, {}).status_code, 403)
        self.button(self.alarm, "hand_over", person=self.user.pk, text="Mine!")
        self.alarm.refresh_from_db()
        self.assertEqual(self.alarm.person.username, "operator")

    def test_a_note(self):
        self.log_in("technician")
        address = self.url(Alarm, "change", self.alarm.pk)
        self.assertEqual(self.save(address, **{"notes-1-text": ""}).status_code, 302)
        count = self.alarm.notes.count()
        self.save(address, **{f"notes-{count}-text": "On my way."})
        note = self.alarm.notes.last()
        self.assertEqual((note.text, note.author), ("On my way.", self.user))

    def test_nobody_answers(self):
        before = self.alarm.person
        alarms.watch(self.alarm.passes_on + timedelta(seconds=1))
        self.alarm.refresh_from_db()
        self.assertNotEqual(self.alarm.person, before)
        self.assertEqual(self.alarm.step, 2)
        self.assertIn(f"No answer from {before}", self.alarm.notes.last().text)
        for _step in range(3):
            if self.alarm.passes_on:
                alarms.watch(self.alarm.passes_on + timedelta(seconds=1))
                self.alarm.refresh_from_db()
        self.assertEqual(self.alarm.notes.last().text, "There’s nobody else to ask.")

    def test_from_readings_to_an_alarm(self):
        room = Place.objects.get(name="Cold room 1")
        sensors = room.sensors.select_related("place__range")
        found = room.alarms.unsolved()
        alarms.record(dict.fromkeys(sensors, 9), self.now)
        alarms.watch(self.now)
        self.assertFalse(found)
        later = self.now + timedelta(minutes=4)
        alarms.record(dict.fromkeys(sensors, 10), later)
        alarms.watch(later)
        # One, although both sensors say so.
        alarm = found.get()
        self.assertEqual((alarm.kind, alarm.worst), ("warm", 10))
        alarms.record(dict.fromkeys(sensors, 5), later)
        alarms.watch(later)
        alarm.refresh_from_db()
        self.assertEqual(alarm.ended, later)

    def test_a_sensor_that_says_nothing(self):
        Alarm.objects.all().delete()
        alarms.watch(self.now + timedelta(minutes=20))
        kinds = set(Alarm.objects.values_list("kind", flat=True))
        self.assertEqual(kinds, {"silent"})

    def test_two_people_for_one_duty(self):
        self.log_in("operator")
        duty = Duty.objects.first()
        address = self.url(Duty, "add")
        response = self.save(
            address,
            person=duty.person_id,
            step=duty.step,
            starts_0=f"{duty.starts:%Y-%m-%d}",
            starts_1="12:00",
            ends_0=f"{duty.starts:%Y-%m-%d}",
            ends_1="13:00",
        )
        self.assertContains(response, "is already asked", status_code=422)


class GoodsTests(ColdChainTestCase):
    def test_moving(self):
        self.log_in("operator")
        goods = Goods.objects.get(batch="MMR-0418")
        response = self.button(goods, "move", place=self.freezer.pk)
        self.assertContains(response, "these need 2 to 8 °C", status_code=422)
        room = Place.objects.get(name="Cold room 1")
        self.button(goods, "move", place=room.pk)
        goods = Goods.objects.get(pk=goods.pk)
        self.assertEqual(goods.here.place, room)
        self.assertEqual(goods.stays.filter(left=None).count(), 1)
        self.button(goods, "deliver")
        self.assertIsNone(Goods.objects.get(pk=goods.pk).here)

    def test_in_two_places_at_once(self):
        self.log_in("operator")
        goods = Goods.objects.get(batch="FLU-2611")
        address = self.url(Goods, "change", goods.pk)
        response = self.save(
            address, **{"stays-0-left_0": None, "stays-0-left_1": None}
        )
        self.assertContains(response, "They can’t be in Truck 2", status_code=422)

    def test_reports_for_several(self):
        self.log_in("quality")
        empty = Goods.objects.create(
            customer=Customer.objects.first(),
            product="Something new",
            batch="NEW-1",
            boxes=1,
            range=Goods.objects.first().range,
        )
        chosen = [empty.pk, *Goods.objects.values_list("pk", flat=True)[:2]]
        count = Report.objects.count()
        with self.work():
            self.client.post(
                self.url(Goods),
                {"action": "write_reports", "_selected_action": chosen},
            )
        self.assertEqual(Report.objects.count(), count + 2)
        self.assertIn("1 never arrived", Progress.objects.get().message)


class ReportTests(ColdChainTestCase):
    def setUp(self):
        super().setUp()
        self.log_in("quality")
        self.report = Report.objects.get(goods__batch="FLU-2611")

    def test_signing(self):
        address = self.url(Report, "change", self.report.pk)
        response = self.button(self.report, "sign")
        self.assertEqual(
            self.messages(response), ["Choose a result and save it first."]
        )
        response = self.save(address, verdict="kept")
        self.assertContains(response, "outside their range for", status_code=422)
        self.save(address, verdict="usable", remarks="It was short.")
        self.button(self.report, "sign")
        self.report.refresh_from_db()
        self.assertEqual(self.report.signed_by, self.user)
        self.assertTrue(self.report.is_untouched)
        self.assertEqual(self.client.post(address, {}).status_code, 403)
        delete = self.url(Report, "delete", self.report.pk)
        self.assertEqual(self.client.post(delete, {"post": "yes"}).status_code, 403)

    def test_a_signature_holds(self):
        signed = Report.objects.exclude(signed=None)
        report = signed.first()
        self.assertTrue(report.is_untouched)
        for change in (
            report.save,
            report.delete,
            signed.delete,
            lambda: signed.update(remarks="All fine"),
        ):
            with self.assertRaises(ValidationError):
                change()
        # By someone who can get at the database itself.
        with connection.cursor() as cursor:
            cursor.execute("UPDATE chain_report SET remarks = 'All fine'")
        report.refresh_from_db()
        self.assertFalse(report.is_untouched)
        page = self.client.get(self.url(Report, "print", report.pk))
        self.assertContains(page, "Something was changed")

    def test_what_was_measured(self):
        found = Report.objects.get(goods__batch="TET-1192").contents
        self.assertGreater(found["minutes_outside"], 30)
        self.assertGreater(found["highest"], 8)
        self.assertEqual(
            [p["place"] for p in found["places"]], ["Cold room 2", "Truck 2"]
        )
        self.assertEqual(found["alarms"][0]["cause"], "Door left open")

    def test_a_new_one(self):
        goods = Goods.objects.get(batch="CH-88")
        response = self.save(self.url(Report, "add"), goods=goods.pk)
        report = goods.reports.get()
        self.assertRedirects(response, self.url(Report, "change", report.pk))
        self.assertEqual(report.contents["customer"], "Orchard & Co")


class ReadingTests(ColdChainTestCase):
    def test_nobody_changes_them(self):
        self.log_in("admin")
        reading = Reading.objects.first()
        for page in ("change", "delete"):
            address = self.url(Reading, page, reading.pk)
            self.assertEqual(self.client.post(address, {}).status_code, 403)

    def test_the_list_doesnt_count_them(self):
        self.log_in("operator")
        with self.assertNumQueries(6) as queries:
            self.client.get(self.url(Reading))
        self.assertNotIn("COUNT(", "".join(q["sql"] for q in queries.captured_queries))

    def test_a_filter_finds_what_is_inside_a_site(self):
        self.log_in("operator")
        site = Place.objects.get(name="Belgrade")
        rows = self.client.get(self.url(Reading), {"sensor__place__id__exact": site.pk})
        names = {reading.sensor.place.name for reading in rows.context["cl"].queryset}
        self.assertEqual(names, {"Cold room 5", "Cold room 6", "Truck 4"})

    def test_export(self):
        self.log_in("operator")
        outside = Reading.objects.filter(is_outside=True)
        folder = Path(settings.MEDIA_ROOT) / "exports"
        self.enterContext(mock.patch.object(exports, "FOLDER", folder))
        with self.work():
            self.client.post(
                self.url(Reading) + "?is_outside__exact=1",
                {
                    "action": "export",
                    "select_across": 1,
                    "_selected_action": outside.first().pk,
                },
            )
        job = Progress.objects.get()
        self.assertEqual(job.state, Progress.DONE)
        response = self.client.get(job.url)
        lines = gzip.decompress(response.getvalue()).decode().splitlines()
        self.assertEqual(len(lines), outside.count() + 1)
        self.log_in("technician")
        self.assertEqual(self.client.get(job.url).status_code, 404)


class SimulationTests(ColdChainTestCase):
    def test_it_goes_on(self):
        out = StringIO()
        count = Reading.objects.count()
        truck = Truck.objects.get(name="Truck 1")
        call_command("simulate", steps=2, trouble="cold room 5", stdout=out)
        self.assertIn("The cooling of Cold room 5 has broken down.", out.getvalue())
        self.assertGreater(Reading.objects.count(), count)
        self.assertNotEqual(Truck.objects.get(pk=truck.pk).latitude, truck.latitude)

    def test_trouble_ends_in_an_alarm(self):
        simulation = Simulation(seed=1)
        room = Place.objects.get(name="Cold room 5")
        simulation.break_down(room, minutes=30)
        for minute in range(12):
            simulation.step(60, self.now + timedelta(minutes=minute))
        self.assertIn("warm", room.alarms.unsolved().values_list("kind", flat=True))

    def test_trucks_arrive_and_come_back(self):
        simulation = Simulation(speed=20, seed=1)
        truck = Truck.objects.get(name="Truck 3")
        for minute in range(0, 40):
            simulation.now = self.now + timedelta(minutes=minute)
            simulation.drive(60)
        trips = Trip.objects.filter(truck=truck)
        self.assertGreater(trips.count(), 1)
        self.assertIsNotNone(trips.last().arrived)
