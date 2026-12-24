"""What someone started and how far it is, and the home page's figures."""

import json
import re
from datetime import timedelta
from html import unescape
from unittest import mock

from django.contrib.auth.models import User
from django.db.models import Sum
from django.test import RequestFactory, override_settings
from django.utils import timezone
from shop.models import Product
from shop.work import check_products

from backroom import progress
from backroom.dashboard import Number
from backroom.models import Progress

from .test_live import LiveTestCase


def wait(response):
    return response["X-Backroom-Wait"]


class ProgressTestCase(LiveTestCase):
    def setUp(self):
        super().setUp()
        self.user = User.objects.get(is_superuser=True)

    def ask(self, note, **more):
        return self.client.post(
            "/admin/live/",
            json.dumps({"note": note, **more}),
            content_type="application/json",
            HTTP_X_BACKROOM_LIVE="1",
        )


class ProgressTests(ProgressTestCase):
    def start(self, user=None, **kwargs):
        request = RequestFactory().get("/")
        request.user = user or self.user
        request.session = self.client.session
        job = progress.start(request, "Counting", **kwargs)
        request.session.save()
        return job

    def note(self, url="/admin/shop/supplier/"):
        response = self.client.get(url)
        found = re.search(
            r'class="br-jobs".*?data-br-live-note-value="([^"]+)" '
            r'data-br-live-after-value="(-?\d+)"',
            response.content.decode(),
            re.DOTALL,
        )
        return found and (unescape(found[1]), found[2])

    def test_from_start_to_end(self):
        job = self.start(total=1200)
        note, after = self.note()
        self.assertEqual(after, "1")
        job.advance(300)
        response = self.ask(note)
        self.assertContains(response, "300 of 1")
        self.assertContains(response, 'value="300" max="1200"')
        self.assertEqual(wait(response), "2")
        job.finish("All counted.")
        response = self.ask(note)
        self.assertContains(response, "All counted.")
        # There's nothing more to ask, and the next page doesn't repeat it.
        self.assertEqual(wait(response), "0")
        self.assertIsNone(self.note())
        self.assertNotIn(progress.SESSION_KEY, self.client.session)

    def test_the_end_is_shown_once_on_a_page(self):
        self.start().finish("All counted.")
        page = self.client.get("/admin/")
        self.assertContains(page, "All counted.")
        self.assertNotContains(self.client.get("/admin/"), "All counted.")

    def test_a_result_stays_until_it_is_closed(self):
        job = self.start()
        job.finish("Ready.", url="/media/report.csv")
        for _ in range(2):
            note, after = self.note()
            self.assertEqual(after, "-1")
        self.assertContains(self.client.get("/admin/"), 'href="/media/report.csv"')
        self.ask(note, close=job.key)
        self.assertIsNone(self.note())

    def test_an_error_is_not_shown(self):
        job = self.start()
        with self.assertRaises(ValueError), job:
            raise ValueError("password=1234")
        page = self.client.get("/admin/")
        self.assertContains(page, "This went wrong and stopped.")
        self.assertNotContains(page, "1234")

    def test_only_for_whoever_started_it(self):
        job = self.start()
        note, _after = self.note()
        ana = User.objects.create_superuser("ana", password="pw")
        self.client.force_login(ana)
        self.assertEqual(self.ask(note).status_code, 404)
        session = self.client.session
        session[progress.SESSION_KEY] = [job.key]
        session.save()
        self.assertIsNone(self.note())

    def test_silence(self):
        job = self.start()
        long_ago = timezone.now() - timedelta(minutes=6)
        Progress.objects.update(updated_at=long_ago)
        self.assertContains(self.client.get("/admin/"), "It may have stopped.")
        job.advance()
        self.assertNotContains(self.client.get("/admin/"), "It may have stopped.")

    def test_writes_once_a_second_and_several_can_share(self):
        job = self.start(total=100)
        with self.assertNumQueries(1):
            for _ in job.track(range(50)):
                pass
        with self.assertNumQueries(1):
            job.write()
        other = progress.resume(job.key)
        other.advance(50)
        self.assertEqual(Progress.objects.get().done, 100)

    def test_nothing_changes_after_the_end(self):
        job = self.start()
        progress.resume(job.key).fail("No paper.")
        job.finish("Fine.")
        found = Progress.objects.get()
        self.assertEqual((found.state, found.message), ("failed", "No paper."))

    def test_old_ones_are_removed(self):
        self.start()
        Progress.objects.update(updated_at=timezone.now() - timedelta(days=8))
        self.start()
        self.assertEqual(Progress.objects.count(), 1)

    def test_costs_nothing_without_any(self):
        self.client.get("/admin/")
        with mock.patch.object(progress, "find") as find:
            self.client.get("/admin/")
        find.assert_not_called()

    @override_settings(BACKROOM={"LIVE": False})
    def test_without_live_updates(self):
        job = self.start(total=10)
        self.assertEqual(self.note()[1], "-1")
        job.advance(4)
        self.assertContains(self.client.get("/admin/"), "4 of 10")

    def test_an_action_of_the_example(self):
        with mock.patch("shop.work.Thread") as thread, self.captureOnCommitCallbacks(
            execute=True
        ):
            response = self.client.post(
                "/admin/shop/product/",
                {"action": "check", "_selected_action": [self.product.pk]},
                follow=True,
            )
        self.assertContains(response, "Checking products")
        thread.return_value.start.assert_called_once_with()
        with mock.patch("shop.work.connection"):
            check_products(*thread.call_args[1]["args"], pause=0)
        self.assertContains(self.client.get("/admin/"), "have no description.")


def home(request):
    if not request.user.has_perm("shop.view_product"):
        return []
    total = Product.objects.aggregate(total=Sum("units_in_stock"))["total"]
    return [Number("In stock", total), Number("Language", request.GET.get("l", "-"))]


HOME = {"HOME": "tests.test_progress.home"}


@override_settings(BACKROOM=HOME)
class HomeTests(ProgressTestCase):
    def open(self, url="/admin/"):
        text = self.client.get(url).content.decode()
        note = re.search(r'br-dashboard".*?data-br-live-note-value="([^"]+)"', text)
        marks = dict(re.findall(r'id="part-(\d+)" data-mark="(\w+)"', text))
        return note and unescape(note[1]), marks

    def test_only_what_changed(self):
        note, marks = self.open("/admin/?l=en")
        response = self.ask(note, marks=marks)
        self.assertNotContains(response, "turbo-stream")
        self.assertEqual(wait(response), "30")
        Product.objects.update(units_in_stock=4711)
        response = self.ask(note, marks=marks)
        self.assertContains(response, "4711")
        self.assertContains(response, "<turbo-stream", count=1)

    def test_permission_is_checked_each_time(self):
        note, marks = self.open()
        Product.objects.update(units_in_stock=4711)
        User.objects.filter(pk=self.user.pk).update(is_superuser=False)
        self.assertNotContains(self.ask(note, marks=marks), "4711")
        User.objects.filter(pk=self.user.pk).update(is_staff=False)
        self.assertEqual(self.ask(note, marks=marks).status_code, 302)

    def test_turned_off(self):
        note, marks = self.open()
        for more in ({"LIVE": False}, {"HOME_REFRESH": None}):
            with override_settings(BACKROOM={**HOME, **more}):
                self.assertIsNone(self.open()[0])
        with override_settings(BACKROOM={**HOME, "LIVE": False}):
            self.assertEqual(self.ask(note, marks=marks).status_code, 404)

    def test_malformed(self):
        note, _marks = self.open()
        self.assertContains(self.ask(note, marks=[1]), "<turbo-stream", count=2)
