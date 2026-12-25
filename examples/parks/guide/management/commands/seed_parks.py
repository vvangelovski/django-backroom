from datetime import timedelta
from io import BytesIO

from django.conf import settings
from django.contrib.auth.models import Group, Permission, User
from django.contrib.gis.geos import LineString, MultiPolygon, Point, Polygon
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageDraw

from guide.models import Hut, Notice, Photo, Place, Trail

# Invented places. The numbers are where the park lies, as longitude and latitude.
PARKS = {
    "Highlands": {
        "Skarn Peaks": (8.4, 61.5, ["Eagle Valley", "Glacier Lake"]),
        "Birch Moor": (9.6, 62.2, ["Upper Moor", "Lower Moor"]),
    },
    "Coast": {"Saltwind Islands": (7.0, 62.9, ["Outer Islands", "Lighthouse Point"])},
}
ROLES = {
    "ranger": {
        "place": "view",
        "trail": "view add change",
        "hut": "view change",
        "photo": "view add change delete",
        "notice": "view add change delete",
    },
    "editor": {
        **dict.fromkeys(
            ("place", "trail", "hut", "photo", "notice"), "view add change delete"
        ),
        "user": "view",  # To choose the rangers of a place.
    },
}


# What's drawn, the colour of the hills, the height of the peak and the point that has to stay
# visible. The last one has no alternative text, so that there's something left to do.
PHOTOS = [
    ("from the south", "#6f8f7f", 180, "Two hills under a clear sky.", "29% 35%"),
    ("in autumn", "#b07a45", 60, "A steep brown peak beside a green one.", "29% 15%"),
    ("in winter", "#e8eef2", 260, "", ""),
]


def drawing(colour, peak):
    """A picture of mountains, so that there's no photo to download."""
    image = Image.new("RGB", (900, 600), "#cfe3ee")
    draw = ImageDraw.Draw(image)
    draw.polygon([(0, 600), (260, peak), (520, 600)], fill=colour)
    draw.polygon([(300, 600), (640, 260), (900, 600)], fill="#5c7a6b")
    data = BytesIO()
    image.save(data, "JPEG", quality=80)
    return ContentFile(data.getvalue(), "mountains.jpg")


class Command(BaseCommand):
    help = "Fill the parks example. Makes the accounts admin, ranger and editor."

    @transaction.atomic
    def handle(self, **options):
        if not settings.DEBUG:
            raise CommandError(
                "The accounts have a known password, so this needs DEBUG."
            )
        if Place.objects.exists():
            raise CommandError("There are places already.")
        users = {"admin": User.objects.create_superuser("admin", password="example")}
        for role, models in ROLES.items():
            group = Group.objects.create(name=role.title())
            group.permissions.set(
                Permission.objects.filter(
                    content_type__app_label__in=["guide", "auth"],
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

        for region_name, parks in PARKS.items():
            region = Place.add_root(name=region_name, kind="region", is_public=True)
            for name, (x, y, areas) in parks.items():
                park = Place.objects.get(pk=region.pk).add_child(
                    name=name,
                    kind="park",
                    is_public=True,
                    summary=f"{name}, for a day or a week.",
                    description=f"<h2>Getting there</h2><p>Buses to {name} run all year.</p>",
                    boundary=MultiPolygon(
                        Polygon.from_bbox((x - 0.3, y - 0.15, x + 0.3, y + 0.15)),
                        srid=4326,
                    ),
                )
                for position, (when, colour, peak, alt_text, focus) in enumerate(
                    PHOTOS
                ):
                    Photo.objects.create(
                        subject=park,
                        picture=drawing(colour, peak),
                        caption=f"{name} {when}",
                        alt_text=alt_text,
                        credit="Park office",
                        focus=focus,
                        position=position,
                    )
                for number, area_name in enumerate(areas):
                    self.fill_area(park, area_name, x - 0.12 + 0.24 * number, y)
        skarn = Place.objects.get(name="Skarn Peaks")
        skarn.rangers.add(users["ranger"])
        today = timezone.localdate()
        Notice.objects.create(
            place=skarn,
            level="warning",
            title="Snow above 1,200 metres",
            text="Bring crampons.",
            first_day=today - timedelta(days=3),
        )
        Notice.objects.create(
            place=Place.objects.get(name="Outer Islands"),
            title="No ferry on Sunday",
            first_day=today,
            last_day=today + timedelta(days=5),
        )
        self.stdout.write(
            f"Added {Place.objects.count()} places. "
            f"Log in as {' or '.join(users)}, password: example."
        )

    def fill_area(self, park, name, x, y):
        area = Place.objects.get(pk=park.pk).add_child(
            name=name, kind="area", is_public=True
        )
        Trail.objects.create(
            place=area,
            name=f"{name} round",
            grade="medium",
            hours="3.5",
            path=LineString(
                (x, y), (x + 0.03, y + 0.02), (x + 0.06, y), (x, y), srid=4326
            ),
            description=f"<p>A round through {name}.</p>",
        )
        Hut.objects.create(
            place=area,
            name=f"{name} hut",
            kind="self",
            beds=12,
            location=Point(x + 0.03, y + 0.02, srid=4326),
        )
