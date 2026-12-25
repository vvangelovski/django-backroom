"""
Takes the picture of a map for the documentation, with ``tox -e screenshots``. Its
streets are made up, so that no tile server is asked for them.
"""

from io import StringIO

from django.conf import settings
from django.contrib.gis.geos import MultiPolygon, Polygon
from django.core.management import call_command
from django.test import override_settings

from tests.e2e.camera import CameraTestCase

TILE = """
<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256">
<rect width="256" height="256" fill="#eceee6"/>
<path d="M20 26H110V80H20zM176 150H236V214H176z" fill="#d6e4cb"/>
<path d="M0 104H256M144 0V256M0 0L256 256" stroke="#fff" stroke-width="9"/>
<path d="M0 44H144M60 104V256M144 60H256M206 0V104" stroke="#fff" stroke-width="4"/>
<path d="M0 190C80 190 48 222 128 222S176 190 256 190" stroke="#b3d1e3" stroke-width="15" fill="none"/>
</svg>
"""


class MadeUpStreets:
    def setUp(self):
        own = {**settings.BACKROOM, "MAP": {"attribution": "Made-up streets"}}
        changed = override_settings(BACKROOM=own)
        changed.enable()
        self.addCleanup(changed.disable)
        super().setUp()

    def prepare(self, context):
        context.route(
            "https://tile.openstreetmap.org/**",
            lambda route: route.fulfill(body=TILE, content_type="image/svg+xml"),
        )


class MapScreenshot(MadeUpStreets, CameraTestCase):
    def test_map(self):
        from deliveries.models import DeliveryArea

        call_command("seed_deliveries", stdout=StringIO())
        corners = [
            (9.962, 53.548),
            (9.975, 53.566),
            (9.999, 53.571),
            (10.022, 53.560),
            (10.016, 53.546),
            (9.988, 53.552),
        ]
        shape = MultiPolygon(Polygon([*corners, corners[0]]), srid=4326)
        shape.transform(3857)
        area = DeliveryArea.objects.get(name="City")
        DeliveryArea.objects.filter(pk=area.pk).update(area=shape)
        self.page.goto(f"/admin/deliveries/deliveryarea/{area.pk}/change/")
        self.page.locator("path.br-shape").first.click()
        self.expect(self.page.locator(".br-corner")).to_have_count(6)
        self.page.wait_for_timeout(500)
        self.shoot(
            "map",
            self.page.get_by_role("application").first,
            self.page.get_by_role("button", name="Remove"),
        )
