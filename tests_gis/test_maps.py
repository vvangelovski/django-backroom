"""Maps on GeoDjango fields. Run with ``tox -e gis``."""

import json
import re
from io import BytesIO, StringIO
from math import cos, pi, sin
from time import process_time
from unittest import mock

from deliveries.admin import DepotAdmin
from deliveries.models import DeliveryArea, Depot, Route
from django.contrib.auth.models import Permission, User
from django.contrib.gis import forms
from django.contrib.gis.geos import LineString, Point
from django.core.management import call_command
from django.test import TestCase
from PIL import Image

from backroom.maps import MapInput
from tests.e2e.browser import BrowserTestCase


class MapTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_deliveries", stdout=StringIO())
        cls.user = User.objects.create_superuser("root", password="pw")
        cls.depot = Depot.objects.get()
        cls.url = f"/admin/deliveries/depot/{cls.depot.pk}/change/"

    def setUp(self):
        self.client.force_login(self.user)

    def widget(self, url, name):
        return self.client.get(url).context["form"].fields[name].widget

    def test_replaces_both_of_djangos_maps(self):
        for page in ("depot", "deliveryarea", "route"):
            response = self.client.get(f"/admin/deliveries/{page}/add/")
            self.assertContains(response, 'data-controller="br-map"')
            self.assertNotContains(response, "cdn.jsdelivr.net")
            self.assertNotContains(response, "OLMapWidget")

    def test_shows_what_is_stored_as_geojson_in_degrees(self):
        response = self.client.get(self.url)
        self.assertContains(response, "9.9675, 53.5415")
        area = DeliveryArea.objects.get(name="City")
        self.assertEqual(area.area.srid, 3857)
        shown = MapInput().format_value(area.area)
        longitude, latitude = json.loads(shown)["coordinates"][0][0][0]
        self.assertAlmostEqual(longitude, 9.96)
        self.assertAlmostEqual(latitude, 53.545)

    def test_saves_geojson_and_wkt(self):
        for text in (
            '{"type": "Point", "coordinates": [10.5, 53.25]}',
            "POINT (10.5 53.25)",
            "53.25, 10.5",
            "53.25 10.5",
        ):
            Depot.objects.update(location=Point(0, 0, srid=4326))
            self.client.post(self.url, {"name": "Quayside", "location": text})
            self.depot.refresh_from_db()
            self.assertEqual(self.depot.location.coords, (10.5, 53.25))

    def test_a_huge_text_takes_no_time(self):
        before = process_time()
        for text in (" " * 200_000 + "x", "1" + " " * 200_000 + "x", "1" * 200_000):
            self.assertIsNone(MapInput().deserialize(text))
        self.assertLess(process_time() - before, 1)

    def test_converts_to_the_coordinates_of_the_field(self):
        area = DeliveryArea.objects.get(name="City")
        before = area.area.clone()
        url = f"/admin/deliveries/deliveryarea/{area.pk}/change/"
        shown = self.client.get(url).context["form"]["area"]
        text = shown.field.widget.format_value(shown.value())
        self.client.post(url, {"name": "City", "depot": area.depot_id, "area": text})
        area.refresh_from_db()
        self.assertEqual(area.area.srid, 3857)
        # Not by the tiniest bit, or areas that touch no longer would.
        self.assertTrue(area.area.equals_exact(before, 0))
        self.assertIn(
            "No fields changed", self.client.get(url.replace("change", "history")).text
        )

    def test_text_that_is_not_a_shape_is_an_error_and_is_kept(self):
        for text in ("over there", '{"type": "Point"}', "{", "LINESTRING (0 0, 1 1)"):
            response = self.client.post(self.url, {"name": "Q", "location": text})
            self.assertEqual(response.status_code, 422, text)
            self.assertContains(response, "couldn’t be read", status_code=422)
        self.assertContains(response, "LINESTRING (0 0, 1 1)", status_code=422)

    def test_a_shape_with_too_few_corners_is_an_error(self):
        depot = Depot.objects.get()
        for text in ("POLYGON ((9 53, 9 53, 9 53, 9 53))", "LINESTRING (9 53, 9 53)"):
            page, name = (
                ("deliveryarea", "area") if text[0] == "P" else ("route", "path")
            )
            data = {"name": "Q", "depot": depot.pk, name: text}
            if page == "route":
                data |= {"stops-TOTAL_FORMS": 0, "stops-INITIAL_FORMS": 0}
            response = self.client.post(f"/admin/deliveries/{page}/add/", data)
            self.assertContains(response, "it has too few corners", status_code=422)

    def test_shapes_that_make_no_sense(self):
        """Rules of the example's own, as the guide shows them."""
        depot = Depot.objects.get()
        address = "/admin/deliveries/deliveryarea/add/"
        for text, message in [
            ("POLYGON ((9 53, 10 54, 10 53, 9 54, 9 53))", "crosses itself"),
            ("POLYGON ((53 9, 54 9, 54 10, 53 9))", "longitude swapped"),
        ]:
            data = {"name": "Q", "depot": depot.pk, "area": text}
            response = self.client.post(address, data)
            self.assertContains(response, message, status_code=422)

    def test_a_depot_links_to_what_it_serves(self):
        page = self.client.get(self.url)
        self.assertContains(page, ">City and south</a>")
        self.assertContains(page, ">Morning round</a>")

    def test_heights_are_left_out(self):
        text = '{"type": "Point", "coordinates": [10.5, 53.25, 12]}'
        self.client.post(self.url, {"name": "Quayside", "location": text})
        self.depot.refresh_from_db()
        self.assertEqual(self.depot.location.coords, (10.5, 53.25))

    def test_an_empty_map_says_so(self):
        response = self.client.post(self.url, {"name": "Quayside", "location": ""})
        self.assertContains(response, "nothing on the map yet", status_code=422)

    def test_a_conflict_names_no_coordinates(self):
        opened = self.client.get(self.url).context["opened"]
        Depot.objects.update(location=Point(8, 53, srid=4326))
        data = {"_opened": opened, "name": "Quayside", "location": "53.5, 9.9"}
        response = self.client.post(self.url, data)
        self.assertContains(response, "another shape", status_code=422)
        self.assertNotContains(response, "POINT (", status_code=422)

    def test_one_area_where_several_fit(self):
        area = DeliveryArea.objects.get(name="City")
        url = f"/admin/deliveries/deliveryarea/{area.pk}/change/"
        text = "POLYGON ((9 53, 10 53, 10 54, 9 53))"
        data = {"name": "City", "depot": area.depot_id, "area": text}
        self.assertEqual(self.client.post(url, data).status_code, 302)
        area.refresh_from_db()
        self.assertEqual(area.area.geom_type, "MultiPolygon")
        # Coordinates would only fill the history.
        page = self.client.get(url.replace("change", "history"))
        self.assertContains(page, "Changed Area")
        self.assertNotContains(page, "POLYGON")

    def test_people_who_can_only_look_get_a_map(self):
        viewer = User.objects.create_user("viewer", password="pw", is_staff=True)
        viewer.user_permissions.add(Permission.objects.get(codename="view_depot"))
        self.client.force_login(viewer)
        response = self.client.get(self.url)
        self.assertContains(response, 'data-br-map-locked-value="true"')
        self.assertNotContains(response, 'name="location"')

    def test_keeps_a_map_of_your_own_and_your_starting_point(self):
        class OwnMap(forms.OSMWidget):
            pass

        def show(widget, **kwargs):
            self.enterContext(
                mock.patch.multiple(
                    DepotAdmin, gis_widget=widget, gis_widget_kwargs=kwargs
                )
            )
            return self.widget("/admin/deliveries/depot/add/", "location")

        self.assertIs(type(show(OwnMap)), OwnMap)
        attrs = {"default_lat": 41.99, "default_lon": 21.43, "default_zoom": 9}
        widget = show(forms.OSMWidget, attrs=attrs)
        self.assertEqual((widget.center, widget.zoom), ([41.99, 21.43], 9))


class BrowserTests(BrowserTestCase):
    def setUp(self):
        call_command("seed_deliveries", stdout=StringIO())
        super().setUp()

    def prepare(self, context):
        tile = BytesIO()
        Image.new("RGB", (256, 256), "#dfe8e4").save(tile, "PNG")
        self.referrers = set()

        def answer(route):
            self.referrers.add(route.request.headers.get("referer"))
            route.fulfill(body=tile.getvalue(), content_type="image/png")

        context.route("https://tile.openstreetmap.org/**", answer)

    @property
    def map(self):
        return self.page.get_by_role("application").first

    def save(self):
        self.page.get_by_role("button", name="Save", exact=True).click()
        self.expect(self.page.get_by_text("successfully")).to_be_visible()

    def click_map(self, x, y):
        self.map.click(position={"x": x, "y": y})

    def test_place_and_move_a_point(self):
        self.page.goto("/admin/deliveries/depot/add/")
        self.page.get_by_label("Name").fill("Airport")
        self.click_map(200, 100)
        latitude = self.page.get_by_label("Latitude")
        self.expect(latitude).not_to_have_value("")
        first = latitude.input_value()
        # A stray click, or Enter, leaves it where it is.
        self.click_map(300, 60)
        self.map.focus()
        self.page.keyboard.press("ArrowUp")
        self.page.wait_for_timeout(400)
        self.page.keyboard.press("Enter")
        self.expect(latitude).to_have_value(first)
        self.expect(self.page.get_by_text("Drag the pin")).to_be_visible()
        pin = self.map.locator(".br-pin")
        pin.focus()
        self.page.keyboard.press("ArrowUp")
        self.expect(latitude).not_to_have_value(first)
        first = latitude.input_value()
        pin.drag_to(self.map, target_position={"x": 300, "y": 60})
        self.expect(latitude).not_to_have_value(first)
        latitude.fill("53,63")
        self.page.get_by_label("Longitude").fill("10.006")
        self.save()
        self.assertEqual(
            Depot.objects.get(name="Airport").location.coords, (10.006, 53.63)
        )
        # Tile servers want to know the site, which mustn't include the page.
        self.assertEqual(self.referrers, {f"{self.live_server_url}/"})

    def test_half_a_position_is_refused(self):
        self.page.goto("/admin/deliveries/depot/add/")
        self.page.get_by_label("Name").fill("Airport")
        self.expect(self.map).to_be_visible()
        self.page.get_by_label("Latitude").fill("53.6")
        self.page.get_by_role("button", name="Save", exact=True).click()
        self.expect(self.page.get_by_text("Enter a latitude")).to_be_visible()
        self.expect(self.page.get_by_label("Longitude")).to_be_focused()

    def test_draw_and_change_a_line(self):
        self.page.goto("/admin/deliveries/route/add/")
        self.page.get_by_label("Name").fill("Evening round")
        self.page.get_by_label("Depot", exact=True).select_option("Quayside")
        self.page.get_by_role("button", name="Draw a line").click()
        finish = self.page.get_by_role("button", name="Finish")
        self.click_map(100, 100)
        self.expect(finish).to_be_disabled()
        self.click_map(200, 150)
        self.click_map(300, 100)
        finish.click()
        corners = self.map.locator(".br-corner")
        self.expect(corners).to_have_count(3)
        # Pull a corner out of the middle of the first part, then remove one.
        self.map.locator(".br-between").first.drag_to(
            self.map, target_position={"x": 150, "y": 60}
        )
        self.expect(corners).to_have_count(4)
        corners.last.focus()
        self.page.keyboard.press("Delete")
        self.expect(corners).to_have_count(3)
        self.save()
        self.assertEqual(len(Route.objects.get(name="Evening round").path), 3)

    def test_undo_and_go_on_with_a_line(self):
        self.page.goto("/admin/deliveries/route/add/")
        self.page.get_by_label("Name").fill("Evening round")
        self.page.get_by_label("Depot", exact=True).select_option("Quayside")
        undo = self.page.get_by_role("button", name="Undo")
        self.page.get_by_role("button", name="Draw a line").click()
        corners = self.map.locator(".br-corner")
        for x in (100, 200, 300):
            self.click_map(x, 100)
        undo.click()
        self.map.press("Backspace")
        self.click_map(200, 150)
        finish = self.page.get_by_role("button", name="Finish")
        finish.click()
        self.expect(corners).to_have_count(2)
        self.page.get_by_role("button", name="Continue the line").click()
        self.click_map(300, 150)
        finish.click()
        self.expect(corners).to_have_count(3)
        self.page.get_by_role("button", name="Remove").click()
        self.expect(corners).to_have_count(0)
        self.map.press("Control+z")
        self.expect(corners).to_have_count(3)
        self.save()
        self.assertEqual(len(Route.objects.get(name="Evening round").path), 3)

    def test_there_and_back_is_the_same_place(self):
        depot = Depot.objects.get()
        self.page.goto(f"/admin/deliveries/depot/{depot.pk}/change/")
        pin = self.map.locator(".br-pin")
        latitude = self.page.get_by_label("Latitude")
        before = latitude.input_value()
        for key in ("ArrowUp", "ArrowUp", "ArrowLeft", "ArrowDown", "ArrowRight"):
            pin.press(key)
        pin.press("ArrowDown")
        self.assertAlmostEqual(float(latitude.input_value()), float(before), 9)
        self.expect(pin).to_have_attribute("aria-label", re.compile("53.5415, 9.9675"))

    def test_a_whole_file_as_text(self):
        self.page.goto("/admin/deliveries/depot/add/")
        self.page.get_by_text("As text").click()
        box = self.page.get_by_role("textbox", name="As text")
        box.fill("Hamburg")
        box.blur()
        hint = self.map.locator("xpath=ancestor::*[@data-controller='br-map']")
        self.expect(hint.locator("[data-br-map-target=unreadable]")).to_be_visible()
        point = {"type": "Point", "coordinates": [9.98, 53.54, 12]}
        feature = {"type": "Feature", "properties": {}, "geometry": point}
        box.fill(json.dumps({"type": "FeatureCollection", "features": [feature]}))
        box.blur()
        self.expect(self.page.get_by_label("Latitude")).to_have_value("53.54")
        self.expect(hint.locator("[data-br-map-target=unreadable]")).to_be_hidden()

    def test_add_and_remove_parts_of_an_area(self):
        area = DeliveryArea.objects.get(name="City")
        self.page.goto(f"/admin/deliveries/deliveryarea/{area.pk}/change/")
        shapes = self.map.locator("path.br-shape")
        self.expect(shapes).to_have_count(1)
        self.page.get_by_role("button", name="Draw an area").click()
        for x, y in [(80, 20), (140, 20), (140, 60)]:
            self.click_map(x, y)
        self.page.get_by_role("button", name="Finish").click()
        self.expect(shapes).to_have_count(2)
        self.save()
        area.refresh_from_db()
        self.assertEqual(len(area.area), 2)
        self.page.goto(f"/admin/deliveries/deliveryarea/{area.pk}/change/")
        shapes.first.click()
        self.page.get_by_role("button", name="Remove").click()
        self.expect(shapes).to_have_count(1)
        self.save()
        area.refresh_from_db()
        self.assertEqual(len(area.area), 1)

    def test_choose_a_shape_with_the_keyboard(self):
        area = DeliveryArea.objects.get(name="City")
        self.page.goto(f"/admin/deliveries/deliveryarea/{area.pk}/change/")
        self.expect(self.page.get_by_text("Click a shape")).to_be_visible()
        shape = self.page.get_by_role("button", name="Shape 1")
        shape.focus()
        self.page.keyboard.press("Enter")
        self.expect(shape).to_be_focused()
        self.expect(self.page.get_by_text("Drag a corner")).to_be_visible()
        self.page.keyboard.press("Tab")
        self.expect(self.map.locator(".br-corner").first).to_be_focused()

    def test_save_while_a_shape_is_unfinished(self):
        self.page.goto("/admin/deliveries/route/add/")
        self.page.get_by_label("Name").fill("Evening round")
        self.page.get_by_label("Depot", exact=True).select_option("Quayside")
        self.page.get_by_role("button", name="Draw a line").click()
        self.click_map(100, 100)
        self.click_map(200, 150)
        self.page.get_by_role("button", name="Save", exact=True).click()
        self.expect(self.page.get_by_text("This shape isn’t finished")).to_be_visible()
        finish = self.page.get_by_role("button", name="Finish")
        self.expect(finish).to_be_focused()
        finish.click()
        self.expect(self.page.get_by_text("This shape isn’t finished")).to_be_hidden()
        self.save()
        self.assertEqual(len(Route.objects.get(name="Evening round").path), 2)

    def test_type_a_position_or_a_shape(self):
        self.page.goto("/admin/deliveries/depot/add/")
        self.page.get_by_text("As text").click()
        box = self.page.get_by_role("textbox", name="As text")
        latitude = self.page.get_by_label("Latitude")
        for text in [
            "53.54, 9.98",
            "POINT (9.98 53.54)",
            "SRID=4326;POINT(9.98 53.54)",
        ]:
            box.fill(text)
            box.blur()
            self.expect(latitude).to_have_value("53.54")
            self.expect(self.map.locator(".br-pin")).to_have_count(1)
            box.fill("")
            box.blur()
        latitude.fill("53.6, 10.1")
        latitude.blur()
        self.expect(self.page.get_by_label("Longitude")).to_have_value("10.1")

    def test_shape_with_thousands_of_corners(self):
        angles = [2 * pi * n / 3000 for n in range(3000)]
        ring = [(10 + 0.1 * cos(a), 53.5 + 0.1 * sin(a)) for a in angles]
        route = Route.objects.get()
        Route.objects.update(path=LineString(ring, srid=4326))
        self.page.goto(f"/admin/deliveries/route/{route.pk}/change/")
        corners = self.map.locator(".br-corner")
        self.map.locator("path.br-shape").wait_for(state="attached")
        self.expect(self.page.get_by_text("too many corners")).to_be_visible()
        self.expect(corners).to_have_count(0)
        zoom = self.page.get_by_role("button", name="Zoom in").first
        self.map.focus()
        for _ in range(12):
            self.page.keyboard.press("ArrowRight")
        self.page.wait_for_timeout(500)
        for _ in range(3):
            zoom.click()
            self.page.wait_for_timeout(400)
            self.map.focus()
        self.expect(self.page.get_by_text("Drag a corner").first).to_be_visible()

    def test_map_in_an_added_inline(self):
        route = Route.objects.get()
        self.page.goto(f"/admin/deliveries/route/{route.pk}/change/")
        self.expect(self.page.get_by_role("application")).to_have_count(3)
        self.page.get_by_role("button", name="Add stop").click()
        maps = self.page.get_by_role("application")
        self.expect(maps).to_have_count(4)
        self.page.get_by_label("Name").last.fill("Green Fork")
        maps.last.click()
        self.save()
        self.assertEqual(route.stops.count(), 3)
