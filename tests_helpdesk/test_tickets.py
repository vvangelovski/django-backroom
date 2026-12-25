"""What the help desk does for the people who may do it."""

import csv
from io import StringIO
from tempfile import TemporaryDirectory

from django.contrib.admin.models import LogEntry
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from tickets.models import Client, Reply, Ticket, User

from . import HelpDesk

LIST = "/admin/tickets/ticket/"


class TicketTests(HelpDesk, TestCase):
    def setUp(self):
        self.set_up_people()
        self.client.force_login(self.ana)

    def test_replies_move_the_ticket_along(self):
        self.ours.answered(by=self.ana)
        self.assertEqual(self.ours.status, Ticket.Status.WAITING)
        self.ours.answered(by=self.lena)
        self.assertEqual(self.ours.status, Ticket.Status.OPEN)

    def test_a_new_ticket_stays_new_until_the_agency_answers(self):
        self.ours.answered(by=self.lena)
        self.assertEqual(self.ours.status, Ticket.Status.NEW)

    def test_nobody_takes_a_ticket_from_a_colleague(self):
        self.client.force_login(self.root)
        self.client.post(f"{LIST}row-action/take/{self.ours.pk}/")
        self.ours.refresh_from_db()
        self.assertEqual(self.ours.assignee, self.ana)

    def test_a_new_reply_says_that_it_stays(self):
        page = self.client.get(f"{LIST}{self.ours.pk}/change/")
        # In the empty reply, and in the one that "Add reply" copies. Not on what was sent.
        self.assertContains(page, "be changed once it’s sent", count=2)

    def test_someone_who_cannot_log_in_yet(self):
        self.client.force_login(self.root)
        address = f"/admin/tickets/user/{self.lena.pk}/change/"
        data = {
            "username": "lena",
            "client": self.harbour.pk,
            "is_active": "on",
            "date_joined_0": "2026-12-25",
            "date_joined_1": "10:00",
        }
        page = self.client.post(address, data, follow=True)
        self.assertContains(page, "lena can’t use the help desk yet")
        data.update(is_staff="on", groups=self.clients.pk)
        page = self.client.post(address, data, follow=True)
        self.assertNotContains(page, "use the help desk yet")

    def test_a_client_replies(self):
        Ticket.objects.update(status=Ticket.Status.WAITING)
        self.client.force_login(self.lena)
        self.client.post(
            f"{LIST}{self.ours.pk}/change/",
            {
                "replies-TOTAL_FORMS": 2,
                "replies-INITIAL_FORMS": 1,
                "replies-0-id": self.answer.pk,
                "replies-1-text": "It is still slow",
            },
        )
        self.ours.refresh_from_db()
        self.assertEqual(self.ours.status, Ticket.Status.OPEN)

    def test_take_and_solve(self):
        Ticket.objects.update(assignee=None)
        self.client.post(f"{LIST}row-action/take/{self.ours.pk}/")
        self.client.post(f"{LIST}object-action/solve/{self.ours.pk}/")
        self.ours.refresh_from_db()
        self.assertEqual(self.ours.assignee, self.ana)
        self.assertEqual(self.ours.status, Ticket.Status.SOLVED)
        self.assertEqual(LogEntry.objects.count(), 2)

    def test_assign_only_to_someone_who_can_open_it(self):
        self.client.force_login(self.root)
        response = self.client.post(
            LIST,
            {
                "action": f"assign_to_{self.ben.pk}",
                "_selected_action": [self.ours.pk, self.theirs.pk],
            },
            follow=True,
        )
        self.assertContains(response, "1 assigned to ben-of-lumen.")
        self.assertContains(response, f"Left as they were: #{self.ours.pk}.")
        self.ours.refresh_from_db()
        self.assertEqual(self.ours.assignee, self.ana)
        self.ours.assignee = self.ben
        with self.assertRaises(ValidationError):
            self.ours.full_clean()

    def test_only_the_agency_is_assigned(self):
        form = self.client.get(f"{LIST}{self.ours.pk}/change/").context_data["form"]
        offered = set(form.fields["assignee"].queryset)
        self.assertEqual(offered, {self.root, self.ana, self.ben})

    def test_the_project_stays(self):
        """Or everything said so far would be there for another client to read."""
        self.client.force_login(self.root)
        form = self.client.get(f"{LIST}{self.ours.pk}/change/").context_data["form"]
        self.assertNotIn("project", form.fields)

    def test_export_is_safe_to_open_in_a_spreadsheet(self):
        Ticket.objects.filter(pk=self.ours.pk).update(subject="=1+1")
        response = self.client.post(
            LIST, {"action": "export", "_selected_action": self.ours.pk}
        )
        rows = list(csv.reader(StringIO(response.text)))
        self.assertEqual(rows[1][1:4], ["'=1+1", "Harbour", "Web shop"])

    def test_home(self):
        for user, expected in (
            (self.root, ["Open tickets by client", "Bistro Lumen", "Harbour"]),
            (self.ana, ["Yours", "Harbour"]),
            (self.lena, ["Answered, and waiting for you"]),
        ):
            self.client.force_login(user)
            page = self.client.get("/admin/")
            for text in expected:
                self.assertContains(page, text)

    def test_only_the_agency_admin_adds_people(self):
        self.assertEqual(self.client.get("/admin/tickets/user/").status_code, 403)
        self.client.force_login(self.root)
        page = self.client.get(f"/admin/tickets/user/{self.lena.pk}/change/")
        self.assertIn("client", page.context_data["form"].fields)


class SampleDataTests(TestCase):
    @override_settings(DEBUG=True)
    def test_seed(self):
        with TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=folder):
            call_command("seed_helpdesk", stdout=StringIO())
            with self.assertRaises(CommandError):
                call_command("seed_helpdesk", stdout=StringIO())
        for ticket in Ticket.objects.all():
            ticket.full_clean()
        self.assertGreater(Reply.objects.count(), 10)
        self.assertGreater(Client.objects.count(), 2)
        for name in ("admin", "ana", "lena"):
            self.assertTrue(self.client.login(username=name, password="helpdesk"))
            self.assertEqual(self.client.get(LIST).status_code, 200)

    def test_not_on_a_real_site(self):
        """Everyone knows the password."""
        with self.assertRaises(CommandError):
            call_command("seed_helpdesk", stdout=StringIO())
        self.assertFalse(User.objects.exists())
