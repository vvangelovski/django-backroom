"""An agent and a client at the same time, in two browsers."""

from unittest import mock

from tickets.models import Ticket

from backroom import live
from tests.e2e.browser import BrowserTestCase

from . import HelpDesk

LIST = "/admin/tickets/ticket/"


class TogetherTests(HelpDesk, BrowserTestCase):
    """``self.page`` is the agent Ana's, and ``self.theirs`` is Lena's, a client."""

    is_live = True

    def setUp(self):
        self.answer_one_at_a_time()
        patch = mock.patch.object(live, "POLL", 1)
        patch.start()
        self.addCleanup(patch.stop)
        super().setUp()
        self.set_up_people()
        self.page.goto("about:blank")
        # Before any page is open: those ask the server for news, and SQLite
        # refuses to write while another thread reads.
        for user in (self.ana, self.lena, self.root):
            user.set_password("pw")
            user.save()
        self.page = self.sign_in(self.ana)
        self.theirs = self.sign_in(self.lena)

    def tearDown(self):
        for page in (self.page, self.theirs):
            page.goto("about:blank")
        self.page.wait_for_timeout(500)
        super().tearDown()

    def sign_in(self, user):
        context = self.new_context()
        self.addCleanup(context.close)
        page = context.new_page()
        page.on("pageerror", lambda error: self.problems.append(str(error)))
        page.goto("/admin/")
        page.get_by_label("Username").fill(user.username)
        page.get_by_label("Password").fill("pw")
        page.get_by_role("button", name="Log in").click()
        self.expect(page).to_have_url(f"{self.live_server_url}/admin/")
        return page

    def test_a_reply_reaches_the_list_of_the_agent(self):
        Ticket.objects.update(status=Ticket.Status.WAITING)
        self.page.goto(LIST)
        row = self.page.get_by_role("row", name="Checkout is slow")
        self.expect(row).to_contain_text("Answered")

        self.theirs.goto(f"{LIST}{self.ours.pk}/change/")
        self.expect(self.theirs.get_by_text("We are looking")).to_be_visible()
        self.expect(self.theirs.get_by_text("hush")).to_have_count(0)
        self.theirs.get_by_label("Text").fill("It is still slow")
        self.theirs.get_by_role("button", name="Save", exact=True).click()

        # The first question about a list comes after ten seconds.
        self.page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        self.expect(row).to_contain_text("In progress")

    def test_who_else_has_the_ticket_open(self):
        address = f"{LIST}{self.ours.pk}/change/"
        self.page.goto(address)
        other = self.sign_in(self.root)
        other.goto(address)
        self.expect(self.page.locator("#object-news")).to_contain_text("root")
        other.goto("about:blank")

    def test_assign_several(self):
        Ticket.objects.update(assignee=None)
        self.page.goto(LIST)
        self.page.get_by_label("Select #").first.check()
        self.page.get_by_label("Action").select_option(label="Assign to ana")
        self.page.get_by_role("button", name="Run").click()
        self.expect(self.page.get_by_text("1 assigned to ana.")).to_be_visible()
