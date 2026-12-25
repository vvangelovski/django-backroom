"""Takes the picture of the help desk for the documentation, with ``tox -e screenshots``."""

from tests.e2e.camera import CameraTestCase, ExampleCamera


class HelpDeskScreenshot(ExampleCamera, CameraTestCase):
    seed = "seed_helpdesk"
    password = "helpdesk"

    def test_list(self):
        self.enter("ana")
        self.page.goto("/admin/tickets/ticket/?q=checkout")
        self.page.get_by_role("button", name="Details of").click()
        self.expect(self.page.get_by_text("Ask Mira")).to_be_visible()
        self.shoot("helpdesk")
