"""Takes the picture of the help desk for the documentation, with ``tox -e screenshots``."""

from io import StringIO
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.test import override_settings
from tickets.models import User

from tests.e2e.camera import CameraTestCase


@override_settings(DEBUG=True)
class HelpDeskScreenshot(CameraTestCase):
    def test_list(self):
        User.objects.all().delete()
        with TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=folder):
            call_command("seed_helpdesk", stdout=StringIO())
        self.page.context.clear_cookies()
        self.page.goto("/admin/")
        self.page.get_by_label("Username").fill("ana")
        self.page.get_by_label("Password").fill("helpdesk")
        self.page.get_by_role("button", name="Log in").click()
        self.page.goto("/admin/tickets/ticket/?q=checkout")
        self.page.get_by_role("button", name="Details of").click()
        self.expect(self.page.get_by_text("Ask Mira")).to_be_visible()
        self.shoot("helpdesk")
