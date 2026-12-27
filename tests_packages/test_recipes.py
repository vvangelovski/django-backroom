"""The recipes in docs/guides. Their code is that of shop/ and notes/, next to this file."""

import re
import shutil
import tempfile
from datetime import date, timedelta
from importlib.util import find_spec
from io import BytesIO
from pathlib import Path
from unittest import mock, skipUnless

from django.apps import apps
from django.contrib.auth.models import Permission, User
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from backroom.models import Progress
from tests_packages.test_packages import BrowserTestCase, PackageTestCase

HERE = Path(__file__).parent
GUIDES = ["exports", "pdf", "notes", "long-jobs"]
installed = skipUnless(find_spec("weasyprint"), "Needs WeasyPrint")


class GuideTests(PackageTestCase):
    def test_code_is_what_is_tested_here(self):
        files = [
            " ".join(path.read_text("utf-8").split())
            for name in ("shop", "notes")
            for path in (HERE / name).rglob("*")
            if path.suffix in {".py", ".html"}
        ]
        for guide in GUIDES:
            text = (HERE.parent / f"docs/guides/{guide}.md").read_text("utf-8")
            blocks = re.findall(
                r"^```(?:python|html\+django)\n(.*?)^```", text, re.S | re.M
            )
            self.assertTrue(blocks, guide)
            for block in blocks:
                # The first line can name the file, and "..." stands for what's left out.
                block = re.sub(r"\A(\{# \S+ #\}|# \S+\.py)\n", "", block)
                for part in re.split(r"^ *\.\.\.$", block, flags=re.M):
                    with self.subTest(guide, part=part.strip()[:200]):
                        code = " ".join(part.split())
                        self.assertTrue(any(code in file for file in files))


@installed
class RecipeTestCase(PackageTestCase):
    url = "/admin/shop/order/"

    def setUp(self):
        super().setUp()
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        settings = override_settings(PRIVATE_ROOT=folder)
        settings.enable()
        self.addCleanup(settings.disable)
        self.Order = apps.get_model("shop.Order")
        self.File = apps.get_model("shop.PreparedFile")
        self.orders = [self.order(name) for name in ("Ana", "Ben", "Cleo")]

    def order(self, customer, lines=2):
        order = self.Order.objects.create(
            customer=customer, ordered=date(2026, 12, 1), remarks="Pays late"
        )
        for number in range(lines):
            order.lines.create(product=f"Tea {number}", quantity=2, unit_price="1.50")
        return order

    def act(self, action, orders=None):
        chosen = [order.pk for order in orders or self.orders]
        data = {"action": action, "_selected_action": chosen, "index": 0}
        return self.client.post(self.url, data)

    def text(self, pdf):
        from pypdf import PdfReader

        return [page.extract_text() for page in PdfReader(BytesIO(pdf)).pages]


class ExportTests(RecipeTestCase):
    def export(self, query="", resource="0"):
        data = {"resource": resource, "format": "0"}
        for name in ("number", "customer", "ordered", "total", "remarks"):
            data[f"orderexport_{name}"] = "on"
            data[f"orderexportwithremarks_{name}"] = "on"
        return self.client.post(f"{self.url}export/{query}", data)

    def test_columns_and_filters(self):
        lines = self.export("?customer=Ben").text.splitlines()
        self.assertEqual(lines[0], "Order,Customer,Ordered on,Total")
        self.assertEqual(lines[1:], [f"{self.orders[1].pk},Ben,2026-12-01,6.00"])

    def test_queries_do_not_grow(self):
        with self.assertNumQueries(5):
            self.export()

    def test_remarks_are_only_for_some(self):
        self.assertIn("Pays late", self.export(resource="1").text)
        self.login_with("view_order")
        page = self.client.get(f"{self.url}export/")
        self.assertNotContains(page, "remarks")
        self.assertNotIn("Pays late", self.export(resource="1").text)

    @override_settings(IMPORT_EXPORT_EXPORT_PERMISSION_CODE="change")
    def test_permission(self):
        self.login_with("view_order")
        self.assertEqual(self.client.get(f"{self.url}export/").status_code, 403)

    def test_formulas(self):
        self.order('=HYPERLINK("x")')
        self.assertIn("=HYPERLINK", self.export().text)
        with override_settings(IMPORT_EXPORT_ESCAPE_FORMULAE_ON_EXPORT=True):
            self.assertNotIn("=HYPERLINK", self.export().text)


class PdfTests(RecipeTestCase):
    def test_one_order(self):
        order = self.order("<b>Dora</b>", lines=80)
        address = reverse(
            "admin:shop_order_action", args=["object", "delivery_note", order.pk]
        )
        response = self.client.post(address)
        self.assertEqual(response["Content-Type"], "application/pdf")
        pages = self.text(response.content)
        self.assertGreater(len(pages), 1)
        self.assertIn("<b>Dora</b>", pages[0])
        for page in pages:
            self.assertIn("Quantity", page)

    def test_several(self):
        pages = self.text(self.act("delivery_notes").content)
        self.assertEqual(len(pages), 3)
        self.assertIn("Cleo", pages[2])

    def test_nothing_is_loaded(self):
        from shop import documents

        html = '<img src="file:///etc/hostname"><img src="http://127.0.0.1:1/x.png">'
        template = mock.patch.object(documents, "render_to_string", return_value=html)
        network = mock.patch("urllib.request.OpenerDirector.open")
        logged = self.assertLogs("weasyprint", "ERROR")
        with template, network as opened, logged as logs:
            documents.delivery_note(self.orders[0])
        opened.assert_not_called()
        self.assertEqual(str(logs.output).count("disallowed protocol"), 2)


class NotesTests(RecipeTestCase):
    def setUp(self):
        super().setUp()
        self.address = f"{self.url}{self.orders[0].pk}/notes/"

    def test_add_and_read(self):
        page = self.client.get(f"{self.url}{self.orders[0].pk}/change/")
        self.assertContains(page, f'src="{self.address}"')
        self.assertNotContains(self.client.get(f"{self.url}add/"), "<h2>Notes</h2>")
        self.assertContains(self.client.get(self.address), "No notes yet")
        self.assertEqual(self.client.post(self.address, {"text": ""}).status_code, 422)
        text = {"text": "Call <b>first</b>"}
        self.assertRedirects(self.client.post(self.address, text), self.address)
        self.assertContains(self.client.get(self.address), "Call &lt;b&gt;first")
        other = f"{self.url}{self.orders[1].pk}/notes/"
        self.assertContains(self.client.get(other), "No notes yet")
        self.assertEqual(self.client.get(f"{self.url}999/notes/").status_code, 404)

    def test_permissions(self):
        self.login_with("view_order")
        self.assertNotContains(self.client.get(self.address), "Add note")
        self.assertEqual(self.client.post(self.address, {"text": "x"}).status_code, 403)
        user = User.objects.get(username="limited")
        user.user_permissions.set(Permission.objects.filter(codename="add_note"))
        self.assertEqual(self.client.get(self.address).status_code, 403)

    def test_deleted_with_the_order(self):
        self.client.post(self.address, {"text": "Hello"})
        page = self.client.post(
            f"{self.url}{self.orders[0].pk}/delete/", {"post": "yes"}
        )
        self.assertRedirects(page, self.url)
        self.assertFalse(apps.get_model("notes.Note").objects.exists())


class LongJobTests(RecipeTestCase):
    def prepare(self):
        """As the thread does it, but in this one."""
        here = mock.patch("shop.admin.run_in_thread", lambda work, *args: work(*args))
        with here, self.captureOnCommitCallbacks(execute=True):
            self.act("prepare_delivery_notes")
        return Progress.objects.latest("started_at")

    def test_file_is_only_for_who_asked(self):
        job = self.prepare()
        self.assertEqual(job.message, "3 of 3 delivery notes are ready.")
        response = self.client.get(job.url)
        self.assertEqual(len(self.text(b"".join(response.streaming_content))), 3)
        User.objects.create_superuser("other", password="pw")
        self.client.login(username="other", password="pw")
        self.assertEqual(self.client.get(job.url).status_code, 404)

    def test_one_that_fails(self):
        from shop import work

        def fail(order, make=work.delivery_note):
            if order == self.orders[1]:
                raise ValueError
            return make(order)

        failing = mock.patch.object(work, "delivery_note", fail)
        with failing, self.assertLogs("shop.work", "ERROR"):
            job = self.prepare()
        self.assertIn(f"Missing: {self.orders[1].pk}.", job.message)
        self.assertEqual(job.done, 3)

    def test_old_files_go(self):
        self.prepare()
        old = self.File.objects.get()
        week = timezone.now() - timedelta(days=8)
        self.File.objects.update(created=week)
        self.prepare()
        self.assertFalse(self.File.objects.filter(pk=old.pk).exists())
        self.assertFalse(Path(old.file.path).exists())


@installed
class RecipeBrowserTests(BrowserTestCase):
    is_live = True

    def test_pdf(self):
        Order = apps.get_model("shop.Order")
        order = Order.objects.create(customer="Ana", ordered=date(2026, 12, 1))
        page = self.page
        page.goto(f"/admin/shop/order/{order.pk}/change/")
        with page.expect_download() as download:
            page.get_by_role("button", name="Delivery note").click()
        name = f"delivery-note-{order.pk}.pdf"
        self.assertEqual(download.value.suggested_filename, name)
        # The page still works.
        page.get_by_label("New note").fill("Printed")

    def test_notes_and_a_long_job(self):
        Order = apps.get_model("shop.Order")
        order = Order.objects.create(customer="Ana", ordered=date(2026, 12, 1))
        page = self.page
        page.goto(f"/admin/shop/order/{order.pk}/change/")
        page.get_by_label("Customer").fill("Anna")
        page.get_by_label("New note").fill("Call first")
        page.get_by_role("button", name="Add note").click()
        self.expect(page.locator("#notes li")).to_contain_text("Call first")
        self.expect(page.get_by_label("Customer")).to_have_value("Anna")
        page.get_by_role("button", name="Save", exact=True).click()
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        from shop import admin

        def prepare(*args, work=admin.prepare_delivery_notes):
            with self.lock:
                work(*args)

        patch = mock.patch.object(admin, "prepare_delivery_notes", prepare)
        with patch, override_settings(PRIVATE_ROOT=folder):
            page.get_by_role("checkbox").nth(1).check()
            page.get_by_label("Action").select_option("prepare_delivery_notes")
            page.get_by_role("button", name="Run").click()
            strip = page.get_by_text("1 of 1 delivery notes are ready.")
            self.expect(strip).to_be_visible()
            with page.expect_download() as download:
                page.locator('a[href*="/prepared/"]').click()
            self.assertIn("delivery-notes", download.value.suggested_filename)
