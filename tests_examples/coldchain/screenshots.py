"""Takes the pictures of the cold chain, with ``tox -e screenshots``."""

import math
from datetime import datetime, timedelta
from unittest import mock

from chain.models import Alarm, Place, Report
from chain.simulation import ROADS, Simulation
from django.conf import settings
from django.test import override_settings
from zoneinfo import ZoneInfo

from backroom import live
from tests.e2e.camera import CameraTestCase, ExampleCamera
from tests.e2e.film import Film, FilmTestCase

# The coast from west to east, a good deal simpler than it is.
SEA = [(38.5, 23.2), (39.4, 22.95), (39.9, 22.7), (40.35, 22.6), (40.52, 22.75)]
SEA += [(40.62, 22.93), (40.5, 22.87), (40.3, 23.0), (40.2, 23.35), (39.95, 23.4)]
SEA += [(40.0, 23.75), (40.25, 23.8), (40.15, 24.3), (40.4, 23.85), (40.7, 23.75)]
SEA += [(40.95, 24.4), (40.85, 32), (38.5, 32)]


def tile(route):
    """Land, sea and the roads that the trucks take, so that no tile server is asked."""
    zoom, x, y = (
        int(part) for part in route.request.url.removesuffix(".png").split("/")[-3:]
    )

    def path(line):
        points = []
        for latitude, longitude in line:
            up = math.asinh(math.tan(math.radians(latitude)))
            across = ((longitude + 180) / 360 * 2**zoom - x) * 256
            down = ((1 - up / math.pi) / 2 * 2**zoom - y) * 256
            points.append(f"{across:.1f},{down:.1f}")
        return "M" + "L".join(points)

    roads = "".join(path(road) for road in ROADS)
    route.fulfill(
        body=f"""<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256">
        <rect width="256" height="256" fill="#eef0e8"/>
        <path d="{path(SEA)}Z" fill="#c3dbe8"/>
        <path d="{roads}" stroke="#d8b98a" stroke-width="7" fill="none"/>
        <path d="{roads}" stroke="#fff" stroke-width="4" fill="none"/></svg>""",
        content_type="image/svg+xml",
    )


class ColdChainCamera(ExampleCamera):
    """On a day whose time only passes when the test says so."""

    seed = "seed_coldchain"
    is_live = True

    def setUp(self):
        self.now = datetime(2026, 12, 18, 14, 20, tzinfo=ZoneInfo(settings.TIME_ZONE))
        own = {**settings.BACKROOM, "HOME_REFRESH": 1}
        for patch in (
            mock.patch("django.utils.timezone.now", lambda: self.now),
            mock.patch.object(live, "POLL", 1),
            override_settings(BACKROOM=own),
        ):
            patch.__enter__()
            self.addCleanup(patch.__exit__, None, None, None)
        self.lock = self.answer_one_at_a_time()
        super().setUp()
        self.simulation = Simulation(speed=20, seed=5)
        # Nothing happens by chance.
        self.simulation.happens = lambda seconds, hours: False

    def prepare(self, context):
        context.route("https://tile.openstreetmap.org/**", tile)

    def tearDown(self):
        self.page.goto("about:blank")
        self.page.wait_for_timeout(500)
        super().tearDown()

    def pass_time(self, seconds, steps=1):
        for _step in range(steps):
            self.now += timedelta(seconds=seconds)
            with self.lock:
                self.simulation.step(seconds, self.now)


class ColdChainScreenshots(ColdChainCamera, CameraTestCase):
    def test_report(self):
        page = self.page
        page.set_viewport_size({"width": 1120, "height": 900})
        self.enter("quality")
        report = Report.objects.exclude(signed=None).first()
        page.goto(f"/admin/chain/report/{report.pk}/change/")
        self.shoot("coldchain-report")


class ColdChainAnimations(ColdChainCamera, FilmTestCase):
    def test_control_room(self):
        page = self.page
        page.set_viewport_size({"width": 1240, "height": 920})
        self.pass_time(30, 2)
        self.enter("operator")
        film = Film(self.part(page, page.locator("main h1"), 890))
        film.wait(1500)
        room = Place.objects.get(name="Cold room 1")
        self.simulation.now = self.now
        self.simulation.break_down(room, minutes=60)
        tile = page.locator(".chain-tile", has_text="Cold room 1").locator("strong")
        for _step in range(6):
            before = tile.inner_text()
            self.pass_time(45, 2)
            self.expect(tile).not_to_have_text(before, timeout=20000)
            film.wait(300)
            # What changed lights up. That's over before the next change.
            page.wait_for_timeout(2500)
            film.wait(700)
        film.keep_still()
        film.wait(2500)
        film.save("coldchain-moving")

    def test_map(self):
        page = self.page
        page.set_viewport_size({"width": 960, "height": 820})
        self.pass_time(30, 2)
        self.enter("operator")
        page.goto("/admin/chain/truck/map/")
        page.wait_for_timeout(1000)
        page.add_style_tag(
            content=".leaflet-container { background: #eef0e8 }"
            ".leaflet-tile { mix-blend-mode: normal !important }"
        )
        page.locator(".leaflet-control-attribution").evaluate(
            "e => { e.textContent = 'A made-up map' }"
        )
        film = Film(self.part(page, page.locator("main h1"), 806))
        film.wait(1000)
        truck = Place.objects.get(name="Truck 1")
        self.simulation.now = self.now
        self.simulation.break_down(truck, minutes=60)
        rows = page.locator("#trucks")
        for _step in range(14):
            self.pass_time(40)
            # The page asks every four seconds.
            rows.evaluate("e => e.src ? e.reload() : (e.src = location.href)")
            page.wait_for_timeout(500)
            film.wait(330)
        film.wait(2000)
        film.save("coldchain-map-moving")

    def test_alarm(self):
        page = self.page
        room = Place.objects.get(name="Cold room 1")
        self.simulation.now = self.now
        self.simulation.break_down(room, minutes=9)
        self.pass_time(45, 12)
        alarm = Alarm.objects.get(place=room, ended=None)
        page.set_viewport_size({"width": 390, "height": 760})
        self.enter("technician")
        page.goto(f"/admin/chain/alarm/{alarm.pk}/change/")
        page.wait_for_timeout(1000)
        film = Film((page, {"x": 0, "y": 0, "width": 390, "height": 760}))
        film.wait(1500)
        film.click(page.get_by_role("button", name="Take", exact=True))
        self.expect(page.get_by_text("is yours")).to_be_visible()
        page.wait_for_timeout(1000)
        film.wait(1800)
        film.keep_still()
        film.pointers[0] = None
        page.mouse.move(200, 400)
        for _step in range(11):
            page.mouse.wheel(0, 70)
            page.wait_for_timeout(60)
            film.wait(60)
        film.wait(2500)
        film.save("coldchain-alarm-moving")
