from django.contrib.auth.models import Permission
from django.contrib.gis.geos import LineString
from django.test import override_settings
from guide.models import Hut, Notice, Photo, Place, Trail

from tests_examples import ExampleTestCase


class ParksTests(ExampleTestCase):
    seed = "seed_parks"

    def setUp(self):
        self.mine = Trail.objects.get(name="Eagle Valley round")
        self.other = Trail.objects.get(name="Outer Islands round")

    def test_each_account_opens_what_it_may_see(self):
        for name in ("ranger", "editor", "admin"):
            self.assertIn("Place", self.open_everything(name))

    def test_rangers_change_what_they_look_after(self):
        self.log_in("ranger")
        address = self.url(Trail, "change", self.other.pk)
        self.assertEqual(self.client.get(address).status_code, 200)
        self.assertEqual(self.client.post(address, {}).status_code, 403)
        address = self.url(Trail, "change", self.mine.pk)
        self.assertEqual(self.save(address, hours="4").status_code, 302)
        # Not by moving it somewhere else either.
        response = self.save(address, place=self.other.place_id)
        self.assertEqual(response.status_code, 422)

    def test_rangers_are_offered_their_own_places(self):
        self.log_in("ranger")
        query = {"app_label": "guide", "model_name": "notice", "field_name": "place"}
        found = self.client.get("/admin/autocomplete/", {**query, "term": ""}).json()
        names = {place["text"] for place in found["results"]}
        self.assertEqual(
            names,
            {
                "Highlands › Skarn Peaks",
                "Highlands › Skarn Peaks › Eagle Valley",
                "Highlands › Skarn Peaks › Glacier Lake",
            },
        )

    def test_a_closed_trail_says_why(self):
        self.log_in("ranger")
        address = self.url(Trail, "change", self.mine.pk)
        response = self.save(address, is_closed="on")
        self.assertContains(response, "Say why", status_code=422)
        closed = {"is_closed": "on", "closed_because": "The bridge is gone."}
        response = self.save(address, **closed, closed_until="2020-01-15")
        self.assertContains(response, "This day is over", status_code=422)
        self.save(address, **closed)
        Notice.objects.create(place=self.mine.place, title="Bridge out")
        response = self.press(self.mine, "reopen")
        self.assertIn(
            "“Bridge out” for Eagle Valley is still up", self.messages(response)[-1]
        )
        self.mine.refresh_from_db()
        self.assertEqual((self.mine.is_closed, self.mine.closed_because), (False, ""))
        self.save(address, **closed)
        # A date that isn't known is empty on the home page, rather than "None".
        self.assertNotContains(self.client.get("/admin/"), "None")
        self.save(address, is_closed=None)
        self.mine.refresh_from_db()
        self.assertEqual((self.mine.is_closed, self.mine.closed_because), (False, ""))

    def test_a_line_far_from_its_park(self):
        self.log_in("ranger")
        address = self.url(Trail, "change", self.mine.pk)
        response = self.save(
            address, path=LineString((12, 60), (13, 60), srid=4326).geojson
        )
        self.assertContains(response, "far from Skarn Peaks", status_code=422)
        self.assertEqual(self.mine.length, 8.7)

    def test_the_filter_finds_what_is_below(self):
        self.log_in("editor")
        park = Place.objects.get(name="Skarn Peaks")
        response = self.client.get(self.url(Trail), {"place__id__exact": park.pk})
        self.assertContains(response, "Eagle Valley round")
        self.assertNotContains(response, "Outer Islands round")

    def test_deleting_a_place_names_everything_below(self):
        self.log_in("editor")
        region = Place.objects.get(name="Highlands")
        address = self.url(Place, "delete", region.pk)
        self.assertContains(self.client.get(address), "Eagle Valley hut")
        self.client.post(address, {"post": "yes"})
        self.assertTrue(Hut.objects.filter(name="Eagle Valley hut").exists())
        Trail.objects.all().delete()
        Hut.objects.all().delete()
        self.assertContains(self.client.get(address), "Lower Moor")

    def test_moving_an_area(self):
        area = Place.objects.get(name="Eagle Valley")
        islands = Place.objects.get(name="Outer Islands")
        move = {"_tree_move": area.pk, "place": "inside", "target": islands.pk}
        self.log_in("ranger")
        self.assertEqual(self.client.post(self.url(Place), move).status_code, 403)
        self.log_in("editor")
        self.assertContains(self.client.get(self.url(Place)), "br-handle")
        response = self.client.post(self.url(Place), move)
        self.assertContains(response, "Moved “Eagle Valley” into “Outer Islands”.")
        area = Place.objects.get(pk=area.pk)
        self.assertEqual(area.get_parent(), islands)

    def test_who_else_looks_after_it(self):
        self.log_in("editor")
        area = Place.objects.get(name="Eagle Valley")
        page = self.client.get(self.url(Place, "change", area.pk))
        self.assertContains(page, "ranger (Skarn Peaks)")

    def test_an_area_belongs_somewhere(self):
        self.log_in("editor")
        address = self.url(Place, "add")
        response = self.save(address, name="Otter Bay", kind="area")
        self.assertContains(response, "Only a region stands by itself", status_code=422)
        response = self.save(
            address, name="Inland", kind="region", treebeard_position="sorted-child"
        )
        self.assertEqual(response.status_code, 302)

    def test_two_places_of_one_name(self):
        self.log_in("editor")
        park = Place.objects.get(name="Skarn Peaks")
        data = {"kind": "area", "treebeard_position": "sorted-child"}
        data["treebeard_ref_node"] = park.pk
        response = self.save(self.url(Place, "add"), name="eagle valley", **data)
        self.assertContains(response, "here already", status_code=422)
        data["treebeard_ref_node"] = Place.objects.get(name="Outer Islands").pk
        response = self.save(self.url(Place, "add"), name="Eagle Valley", **data)
        self.assertEqual(response.status_code, 302)

    def test_a_border_that_makes_no_sense(self):
        self.log_in("editor")
        area = Place.objects.get(name="Eagle Valley")
        address = self.url(Place, "change", area.pk)
        west, south, east, north = area.get_parent().boundary.extent
        bow = f"{west} {south}, {east} {north}, {east} {south}, {west} {north}"
        for corners, message in [
            (f"{bow}, {west} {south}", "crosses itself"),
            ("30 10, 31 10, 31 11, 30 10", "far from Skarn Peaks"),
        ]:
            response = self.save(address, boundary=f"POLYGON (({corners}))")
            self.assertContains(response, message, status_code=422)

    def test_a_ranger_who_may_change_places(self):
        self.log_in("ranger")
        self.user.user_permissions.add(Permission.objects.get(codename="change_place"))
        islands = Place.objects.get(name="Outer Islands")
        address = self.url(Place, "change", islands.pk)
        self.assertEqual(self.client.post(address, {}).status_code, 403)
        valley = Place.objects.get(name="Eagle Valley")
        address = self.url(Place, "change", valley.pk)
        data = {"summary": "Steep.", "rangers": [], "treebeard_ref_node": islands.pk}
        self.assertEqual(self.save(address, **data).status_code, 302)
        valley = Place.objects.get(pk=valley.pk)
        self.assertEqual(valley.summary, "Steep.")
        self.assertEqual(valley.get_parent().name, "Skarn Peaks")
        # Nor by dragging, also between two places of theirs.
        self.assertNotContains(self.client.get(self.url(Place)), "br-handle")
        lake = valley.get_siblings().exclude(pk=valley.pk).first()
        move = {"_tree_move": valley.pk, "place": "inside", "target": lake.pk}
        self.assertEqual(self.client.post(self.url(Place), move).status_code, 403)
        park = Place.objects.get(name="Skarn Peaks")
        self.save(self.url(Place, "change", park.pk), rangers=[])
        self.assertEqual(park.rangers.count(), 1)

    def test_rangers_find_their_own(self):
        self.log_in("ranger")
        page = self.client.get(self.url(Trail), {"mine": "yes"})
        self.assertContains(page, "Eagle Valley round")
        self.assertNotContains(page, "Outer Islands round")

    def test_photos_without_alternative_text(self):
        self.log_in("editor")
        page = self.client.get(
            self.url(Place, "change", self.mine.place.get_parent().pk)
        )
        self.assertContains(page, 'data-controller="br-gallery"')
        address = self.url(Place)
        found = self.client.get(address, {"photos": "textless"})
        self.assertContains(found, "Skarn Peaks")
        self.assertNotContains(found, "Eagle Valley")
        Photo.objects.update(alt_text="Hills.")
        found = self.client.get(address, {"photos": "textless"})
        self.assertNotContains(found, "Skarn Peaks")

    def test_the_banner_shows_what_matters(self):
        park = Place.objects.get(name="Skarn Peaks")
        Photo.objects.filter(object_id=park.pk, position=0).update(focus="93% 60%")
        page = self.client.get(park.get_absolute_url())
        self.assertContains(page, "object-position: 93% 60%", count=1)
        region = self.client.get(park.get_parent().get_absolute_url())
        self.assertContains(region, "object-position: 93% 60%", count=1)

    def test_the_public_page(self):
        park = Place.objects.get(name="Skarn Peaks")
        park.description += "<script>alert(1)</script>"
        park.save()
        page = self.client.get(park.get_absolute_url())
        self.assertContains(page, "<h2>Getting there</h2>")
        self.assertContains(page, "Snow above 1,200 metres")
        self.assertNotContains(page, "<script>")
        Place.objects.update(is_public=False)
        with override_settings(DEBUG=False):
            self.assertEqual(self.client.get(park.get_absolute_url()).status_code, 404)
