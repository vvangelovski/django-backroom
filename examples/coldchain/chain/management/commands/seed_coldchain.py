from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from chain import alarms, reports
from chain.models import (
    Alarm,
    Customer,
    Duty,
    Goods,
    Note,
    Place,
    Range,
    Reading,
    Report,
    Sensor,
    Stay,
    Trip,
    User,
)
from chain.roles import make_groups
from chain.simulation import past

PASSWORD = "example"
PHOTOS = Path(__file__).parents[2] / "photos"

# Name, lowest, highest, and minutes until an alarm.
RANGES = [
    ("Vaccines", 2, 8, 3),
    ("Fresh food", 0, 4, 5),
    ("Frozen", -25, -15, 5),
]
SITES = {
    "Skopje": (41.98, 21.47),
    "Thessaloniki": (40.67, 22.90),
    "Belgrade": (44.80, 20.42),
}
# Where it is, what's kept there, and for a truck its number plate.
ROOMS = [
    ("Skopje", "Main hall", "Cold room 1", "Vaccines"),
    ("Skopje", "Main hall", "Cold room 2", "Vaccines"),
    ("Skopje", "Main hall", "Freezer 1", "Frozen"),
    ("Skopje", "Packing hall", "Cold room 3", "Fresh food"),
    ("Thessaloniki", "Harbour hall", "Cold room 4", "Fresh food"),
    ("Thessaloniki", "Harbour hall", "Freezer 2", "Frozen"),
    ("Belgrade", "Depot", "Cold room 5", "Vaccines"),
    ("Belgrade", "Depot", "Cold room 6", "Fresh food"),
]
TRUCKS = [
    ("Skopje", "Truck 1", "Vaccines", "SK 4821 AB", (41.60, 21.93), "Thessaloniki"),
    ("Skopje", "Truck 2", "Vaccines", "SK 1170 CD", (43.10, 21.94), "Belgrade"),
    ("Thessaloniki", "Truck 3", "Fresh food", "NKB 3046", (41.14, 22.50), "Skopje"),
    ("Belgrade", "Truck 4", "Frozen", "BG 902 KL", None, "Skopje"),
]
CUSTOMERS = [
    ("Vardar Pharma", "Pavel Dimov", "+389 2 555 0140"),
    ("Blue Bay Seafood", "Hana Petrou", "+30 231 555 0163"),
    ("Orchard & Co", "Jon Marsh", "+381 11 555 0127"),
]
# User name, first and last name, phone, group and customer.
PEOPLE = [
    ("admin", "Ada", "Kovač", "+389 70 555 010", None, None),
    ("operator", "Mira", "Novak", "+389 70 555 011", "Operators", None),
    ("nightshift", "Stefan", "Reiter", "+389 70 555 012", "Operators", None),
    ("technician", "Goran", "Iliev", "+389 70 555 013", "Technicians", None),
    ("colleague", "Elif", "Kaya", "+389 70 555 014", "Technicians", None),
    ("quality", "Ines", "Moreau", "+389 70 555 015", "Quality", None),
    ("customer", "Pavel", "Dimov", "+389 2 555 0140", "Customers", "Vardar Pharma"),
    ("seafood", "Hana", "Petrou", "+30 231 555 0163", "Customers", "Blue Bay Seafood"),
]
DRIVERS = [
    ("driver1", "Luka", "Horvat", "+389 70 555 021"),
    ("driver2", "Nada", "Simić", "+389 70 555 022"),
    ("driver3", "Yannis", "Laskaris", "+30 694 555 0123"),
    ("driver4", "Vera", "Popović", "+381 60 555 0124"),
]
# Customer, product, batch, boxes, range, and since how many hours they've been where. The
# last place is where they are, unless there's None after it.
GOODS = [
    ("Vardar Pharma", "Flu vaccine", "FLU-2611", 480, "Vaccines",
     [(300, "Cold room 5"), (210, "Truck 2"), (204, "Cold room 1")]),
    ("Vardar Pharma", "Measles vaccine", "MMR-0418", 220, "Vaccines", [(160, "Cold room 2")]),
    ("Vardar Pharma", "Insulin pens", "INS-7730", 900, "Vaccines",
     [(120, "Cold room 1"), (3, "Truck 1")]),
    ("Vardar Pharma", "Tetanus vaccine", "TET-1192", 150, "Vaccines",
     [(290, "Cold room 2"), (100, "Truck 2"), (94, None)]),
    ("Blue Bay Seafood", "Sea bass fillets", "SB-552", 64, "Fresh food",
     [(60, "Cold room 4"), (2, "Truck 3")]),
    ("Blue Bay Seafood", "Frozen prawns", "PR-2087", 310, "Frozen", [(280, "Freezer 2")]),
    ("Orchard & Co", "Raspberries", "RB-19", 120, "Fresh food", [(30, "Cold room 3")]),
    ("Orchard & Co", "Frozen cherries", "CH-88", 400, "Frozen", [(250, "Freezer 1")]),
    ("Orchard & Co", "Goat cheese", "GC-204", 75, "Fresh food", [(90, "Cold room 6")]),
]  # fmt: skip
# When something went wrong: the place, how many hours ago, for how long, and by how much. The
# rest is how it was solved.
SPELLS = [
    ("Cold room 2", 190, 1.6, 6.5, "door", "technician", "door.jpg",
     "The door didn’t close because of ice on the seal.",
     "Scraped the ice off and set the door so that it closes by itself."),
    ("Truck 2", 206, 0.9, 5.0, "loading", "colleague", None,
     "Unloading took longer because the ramp was taken.",
     "Kept the doors shut until the ramp was free."),
    ("Freezer 1", 74, 2.5, 14.0, "cooling", "technician", "fan.jpg",
     "The fan stands still. It’s full of ice.",
     "Thawed the fan and replaced its fuse. Watched it for an hour."),
    ("Cold room 6", 40, 1.2, 5.5, "power", "colleague", None,
     "No power in the whole depot.",
     "The power came back by itself. The goods stayed below 8 °C."),
]  # fmt: skip


class Command(BaseCommand):
    help = "Fill the cold chain with sample data, and an account for each role."

    def add_arguments(self, parser):
        parser.add_argument(
            "--days", type=int, default=14, help="How many days of readings to make."
        )
        parser.add_argument(
            "--every", type=int, default=5, help="Minutes between two readings."
        )

    @transaction.atomic
    def handle(self, *, days, every, **options):
        if not settings.DEBUG:
            raise CommandError("Everyone knows the password of these accounts.")
        if User.objects.exists():
            raise CommandError("The cold chain already has data.")
        self.every = timedelta(minutes=every)
        self.now = timezone.now().replace(second=0, microsecond=0)
        self.make_people()
        self.make_places()
        self.make_trouble()
        self.make_readings(days, self.every)
        self.make_alarms()
        self.make_goods()
        self.make_reports()
        count = f"{Reading.objects.count():,}"
        self.stdout.write(self.style.SUCCESS(f"Ready, with {count} readings."))
        self.stdout.write(f"The password is “{PASSWORD}” for each:")
        for name, *_rest, group, _customer in PEOPLE:
            self.stdout.write(f"  {name:<11} {group or 'Administrator'}")
        self.stdout.write("In another window, run “simulate” to bring it to life.")

    def ago(self, hours):
        return self.now - timedelta(hours=hours)

    def make_people(self):
        for name, contact, phone in CUSTOMERS:
            Customer.objects.create(name=name, contact=contact, phone=phone)
        groups = make_groups()
        self.people = {}
        for name, first, last, phone, group, customer in PEOPLE:
            person = User(
                username=name,
                first_name=first,
                last_name=last,
                phone=phone,
                is_staff=True,
                is_superuser=group is None,
            )
            if customer:
                person.customer = Customer.objects.get(name=customer)
            person.set_password(PASSWORD)
            person.save()
            if group:
                person.groups.add(groups[group])
            self.people[name] = person
        # They drive, and don't use the admin.
        self.drivers = [
            User.objects.create(
                username=name, first_name=first, last_name=last, phone=phone
            )
            for name, first, last, phone in DRIVERS
        ]
        morning = timezone.localtime(self.now).replace(hour=8, minute=0)
        if morning > self.now:
            morning -= timedelta(days=1)
        for day in range(-14, 8):
            starts = morning + timedelta(days=day)
            first = ("technician", "colleague")[day % 2]
            for step, name in enumerate((first, "nightshift", "quality"), 1):
                Duty.objects.create(
                    person=self.people[name],
                    step=step,
                    starts=starts,
                    ends=starts + timedelta(days=1),
                )

    def make_places(self):
        self.ranges = {
            name: Range.objects.create(
                name=name, lowest=lowest, highest=highest, patience=patience
            )
            for name, lowest, highest, patience in RANGES
        }
        add_root, add_child = Place.objects.add_root, Place.objects.add_child
        self.places = {}
        for name, (latitude, longitude) in SITES.items():
            site = Place(name=name, kind="site", latitude=latitude, longitude=longitude)
            self.places[name] = add_root(instance=site)
        for site, building, name, limits in ROOMS:
            if building not in self.places:
                self.places[building] = add_child(
                    self.places[site], instance=Place(name=building, kind="building")
                )
            room = Place(name=name, kind="room", range=self.ranges[limits])
            self.places[name] = add_child(self.places[building], instance=room)
        for (site, name, limits, plate, where, goal), driver in zip(
            TRUCKS, self.drivers
        ):
            latitude, longitude = where or SITES[site]
            truck = Place(
                name=name,
                kind="truck",
                range=self.ranges[limits],
                plate=plate,
                driver=driver,
                latitude=latitude,
                longitude=longitude,
            )
            self.places[name] = add_child(self.places[site], instance=truck)
            Trip.objects.create(
                truck=self.places[name],
                origin=self.places[site],
                destination=self.places[goal],
                departed=self.ago(3 if where else 0),
            )
        today = timezone.localdate()
        number = 1000
        for place in self.places.values():
            if not place.is_cooled:
                continue
            for spot in ("By the door", "At the back"):
                number += 17
                Sensor.objects.create(
                    place=place,
                    name=spot,
                    serial=f"FL-{number}",
                    # One of them is overdue.
                    calibrated=today - timedelta(days=(number * 7) % 390),
                )

    def make_trouble(self):
        self.spells = {}
        for name, hours, lasted, degrees, *_story in SPELLS:
            start = self.ago(hours)
            spell = (start, start + timedelta(hours=lasted), degrees)
            self.spells.setdefault(name, []).append(spell)
        # This one is still going on, and at its warmest about now.
        start = self.ago(0.5)
        self.spells["Freezer 2"] = [(start, start + timedelta(hours=1), 9)]

    def make_readings(self, days, every):
        since = self.now - timedelta(days=days)
        for sensor in Sensor.objects.select_related("place__range"):
            spells = self.spells.get(sensor.place.name, ())
            batch, outside_since = [], None
            for reading in past(sensor, since, self.now, every, spells):
                if not reading.is_outside:
                    outside_since = None
                elif outside_since is None:
                    outside_since = reading.at
                batch.append(reading)
                if len(batch) == 5000:
                    Reading.objects.bulk_create(batch)
                    batch = []
            Reading.objects.bulk_create(batch)
            sensor.value, sensor.seen = reading.value, reading.at
            sensor.outside_since = outside_since
            sensor.save()

    def make_alarms(self):
        for name, hours, lasted, _degrees, cause, who, photo, found, done in SPELLS:
            place, person = self.places[name], self.people[who]
            outside = Reading.objects.filter(
                sensor__place=place,
                is_outside=True,
                at__range=(self.ago(hours), self.ago(hours - lasted)),
            )
            readings = list(outside.order_by("at").select_related("sensor"))
            if not readings:
                # With only a few days of readings, there are none from back then.
                continue
            started, ended = readings[0].at, readings[-1].at + self.every
            sensor, sensor.value = readings[0].sensor, readings[0].value
            asked = started + timedelta(minutes=place.range.patience)
            alarms.start(place, sensor, Alarm.Kind.WARM, asked, started)
            alarm = Alarm.objects.get(place=place, started=started)
            alarm.worst = max(reading.value for reading in readings)
            self.say(alarm, person, asked + timedelta(minutes=4), "Taken.")
            self.say(alarm, person, asked + timedelta(minutes=12), found, photo)
            alarms.say(alarm, "Back to normal.", ended)
            closed = ended + timedelta(minutes=10)
            alarm.status, alarm.person = Alarm.Status.CLOSED, person
            alarm.passes_on, alarm.ended, alarm.closed = None, ended, closed
            alarm.cause, alarm.measures = cause, done
            alarm.save()
            label = alarm.get_cause_display()
            self.say(alarm, person, closed, f"Closed. {label}: {done}")
        # Two that are open: one that nobody has taken yet, and one that's being looked at.
        freezer = self.places["Freezer 2"].sensors.order_by("-value").first()
        since = freezer.outside_since or self.ago(0.2)
        alarms.start(freezer.place, freezer, Alarm.Kind.WARM, self.ago(0.1), since)
        room = self.places["Cold room 3"]
        alarms.start(room, None, Alarm.Kind.DOOR, self.ago(0.7))
        alarm = Alarm.objects.get(place=room)
        alarm.status, alarm.passes_on = Alarm.Status.TAKEN, None
        alarm.person = self.people["technician"]
        alarm.ended = self.ago(0.3)
        alarm.save()
        self.say(alarm, alarm.person, self.ago(0.6), "Taken.")
        alarms.say(alarm, "Back to normal.", alarm.ended)

    def say(self, alarm, person, when, text, photo=None):
        note = Note(alarm=alarm, author=person, created=when, text=text)
        if photo:
            note.photo = ContentFile((PHOTOS / photo).read_bytes(), name=photo)
        note.save()

    def make_goods(self):
        for customer, product, batch, boxes, limits, route in GOODS:
            goods = Goods.objects.create(
                customer=Customer.objects.get(name=customer),
                product=product,
                batch=batch,
                boxes=boxes,
                range=self.ranges[limits],
            )
            for (hours, place), after in zip(route, [*route[1:], None]):
                if place:
                    Stay.objects.create(
                        goods=goods,
                        place=self.places[place],
                        arrived=self.ago(hours),
                        left=self.ago(after[0]) if after else None,
                    )

    def make_reports(self):
        quality = self.people["quality"]
        for batch, verdict, remarks in (
            (
                "TET-1192",
                Report.Verdict.USABLE,
                "The room was a few degrees too warm for about an hour. The manufacturer "
                "allows up to 25 °C for a day, so the vaccine is fit for use.",
            ),
            (
                "PR-2087",
                Report.Verdict.KEPT,
                "Until this morning, before today’s alarm.",
            ),
        ):
            goods = Goods.objects.get(batch=batch)
            until = self.ago(8) if goods.here else None
            report = reports.draft(goods, until=until)
            report.verdict, report.remarks = verdict, remarks
            report.sign(quality)
        # One is left to do.
        reports.draft(Goods.objects.get(batch="FLU-2611"))
