import random
from datetime import time, timedelta
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import Group, Permission, User
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from homes.models import Amenity, Booking, Cleaning, Guest, Home, Owner, Season

HOMES = [
    ("Lighthouse Cottage", "house", 4, 120),
    ("Harbour Loft", "flat", 2, 85),
    ("Pine Cabin", "cabin", 3, 70),
    ("Dune House", "house", 8, 210),
    ("Fisherman’s Flat", "flat", 4, 95),
    ("Boathouse", "cabin", 2, 110),
]
GUESTS = [
    "Mara Lindholm",
    "Tomás Reis",
    "Ada Okafor",
    "Jonas Weber",
    "Priya Nair",
    "Luca Moretti",
    "Ines Duarte",
    "Owen Hughes",
]
ROLES = {
    "bookings": {
        "booking": "view add change",
        "guest": "view add change",
        "home": "view",
        "cleaning": "view add change delete",
    },
    "homes": {
        "home": "view add change delete",
        "season": "view add change delete",
        "owner": "view add change",
        "amenity": "view add",
        "booking": "view",
    },
    "cleaner": {"cleaning": "view change"},
}


SAMPLES = Path(__file__).parents[2] / "samples"


def sample(name):
    return ContentFile((SAMPLES / name).read_bytes(), name)


class Command(BaseCommand):
    help = "Fill the rentals example. Makes the accounts admin, bookings, homes and cleaner."

    @transaction.atomic
    def handle(self, **options):
        if not settings.DEBUG:
            raise CommandError(
                "The accounts have a known password, so this needs DEBUG."
            )
        if Home.objects.exists():
            raise CommandError("There are homes already.")
        pick = random.Random(1)
        today = timezone.localdate()
        users = {"admin": User.objects.create_superuser("admin", password="example")}
        for role, models in ROLES.items():
            group = Group.objects.create(name=role.title())
            group.permissions.set(
                Permission.objects.filter(
                    content_type__app_label="homes",
                    codename__in=[
                        f"{verb}_{model}"
                        for model, verbs in models.items()
                        for verb in verbs.split()
                    ],
                )
            )
            users[role] = User.objects.create_user(
                role, password="example", is_staff=True
            )
            users[role].groups.add(group)

        owners = [
            Owner.objects.create(name=name, email=f"{slugify(name)}@example.com")
            for name in ("Rita Campos", "Seaview Trust")
        ]
        amenities = [
            Amenity.objects.create(name=name)
            for name in (
                "Dishwasher",
                "Fireplace",
                "Garden",
                "Parking",
                "Sauna",
                "Wi-Fi",
            )
        ]
        homes = []
        for number, (name, kind, sleeps, price) in enumerate(HOMES):
            home = Home.objects.create(
                name=name,
                slug=slugify(name),
                kind=kind,
                owner=owners[number % 2],
                address=f"{number + 3} Shore Road\nSandhaven",
                sleeps=sleeps,
                size=28 + sleeps * 14.5,
                description=f"<p>{name} is a short walk from the beach.</p>",
                nightly_price=price,
                lock_settings={"code": 4700 + number},
                pets_allowed=number % 2 == 0,
                pet_fee=25 if number % 2 == 0 else None,
                listed_from=today - timedelta(days=400),
                check_in=time(15 + number % 2),
                picture=sample(f"{slugify(name)}.jpg"),
                contract=sample("rental-contract.pdf"),
            )
            home.amenities.set(pick.sample(amenities, 3))
            Season.objects.create(
                home=home,
                name="Summer",
                first=today.replace(month=6, day=1),
                last=today.replace(month=8, day=31),
                nightly_price=price * 3 // 2,
            )
            homes.append(home)

        guests = [
            Guest.objects.create(name=name, email=f"{slugify(name)}@example.com")
            for name in GUESTS
        ]
        for home in homes:
            day = today - timedelta(days=60 + pick.randrange(5))
            while day < today + timedelta(days=60):
                nights = pick.randrange(2, 8)
                booking = Booking(
                    home=home,
                    guest=pick.choice(guests),
                    arrival=day,
                    departure=day + timedelta(days=nights),
                    people=pick.randint(1, home.sleeps),
                    status="confirmed"
                    if day < today
                    else pick.choice(
                        ["requested", "confirmed", "confirmed", "cancelled"]
                    ),
                    booked=timezone.now() - timedelta(days=90),
                )
                booking.price = booking.usual_price()
                booking.paid = booking.price if day < today else 0
                booking.full_clean()
                booking.save()
                day = booking.departure + timedelta(days=pick.randrange(0, 5))
        # Saving a booking plans the cleaning after it.
        Cleaning.objects.update(cleaner=users["cleaner"])
        Cleaning.objects.filter(day__lt=today).update(is_done=True)
        last = Cleaning.objects.filter(is_done=True).latest("day")
        last.remarks = "The lamp by the sofa is broken. I swept up the glass."
        last.picture = sample("broken-lamp.jpg")
        last.save()
        self.stdout.write(
            f"Added {len(homes)} homes. Log in as {', '.join(users)}, password: example."
        )
