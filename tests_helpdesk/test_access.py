"""One client signs in, and tries everything to reach another's data."""

import json
import re

from django.contrib.admin.models import LogEntry
from django.test import TestCase
from tickets.models import Reply, Ticket

from . import HelpDesk

LIST = "/admin/tickets/ticket/"
NOTE = re.compile(r'data-br-live-note-value="([^"]+)"')


class AccessTestCase(HelpDesk, TestCase):
    def setUp(self):
        self.set_up_people()
        self.client.force_login(self.lena)

    def change(self, ticket):
        return f"{LIST}{ticket.pk}/change/"

    def text(self, response):
        """Also of a file, and of the pages that led here."""
        text = response.getvalue().decode()
        return text + "".join(
            url for url, _status in getattr(response, "redirect_chain", [])
        )

    def data(self, **changes):
        """What a form of a ticket sends, with one empty reply."""
        return {
            "replies-TOTAL_FORMS": 1,
            "replies-INITIAL_FORMS": 0,
            "replies-0-text": "",
            **changes,
        }

    def log(self, user, ticket, message):
        LogEntry.objects.create(
            user=user,
            content_type_id=LogEntry.objects.model._meta.get_field("content_type")
            .related_model.objects.get_for_model(Ticket)
            .pk,
            object_id=str(ticket.pk),
            object_repr=str(ticket),
            action_flag=2,
            change_message=message,
        )


class OtherClientTests(AccessTestCase):
    def assertSafe(self, address, status=200, data=None, **options):
        """Nothing of the other client's, except what was in the question."""
        if data is None:
            response = self.client.get(address, follow=True, **options)
        else:
            response = self.client.post(address, data, follow=True, **options)
        self.assertEqual(response.status_code, status, address)
        self.assertNotIn("lumen", self.text(response).lower(), address)
        return response

    def test_pages_without_a_question(self):
        for address in (
            "/admin/",
            LIST,
            f"{LIST}?all=",
            f"{LIST}?o=-1.2",
            f"{LIST}add/",
            self.change(self.ours),
            f"{LIST}{self.ours.pk}/history/",
            "/admin/tickets/project/",
            "/admin/tickets/",
        ):
            self.assertSafe(address)

    def test_the_count(self):
        response = self.client.get(LIST)
        self.assertEqual(response.context_data["cl"].result_count, 1)
        self.assertEqual(response.context_data["cl"].full_result_count, 1)

    def test_addresses_of_the_other_ticket(self):
        pk = self.theirs.pk
        for page in ("change", "history"):
            # As in Django's admin: back to the start, with "perhaps it was deleted".
            response = self.assertSafe(f"{LIST}{pk}/{page}/")
            self.assertIn("deleted", self.text(response))
        self.assertSafe(f"{LIST}{pk}/delete/", status=403)
        self.assertSafe(f"{LIST}row-details/{pk}/", status=404)

    def test_pages_of_the_agency(self):
        for page in ("client", "user"):
            for address in ("", "add/", f"{self.lumen.pk}/change/"):
                self.assertSafe(f"/admin/tickets/{page}/{address}", status=403)
        self.assertSafe(f"/admin/tickets/project/{self.menu.pk}/change/")

    def test_buttons_for_the_other_ticket(self):
        self.assertSafe(f"{LIST}object-action/solve/{self.theirs.pk}/", data={})
        self.assertSafe(f"{LIST}row-action/take/{self.theirs.pk}/", data={})
        self.theirs.refresh_from_db()
        self.assertEqual(self.theirs.status, Ticket.Status.NEW)

    def test_search(self):
        for term in ("prices", str(self.theirs.pk), "menu"):
            self.assertEqual(
                self.client.get(LIST, {"q": term}).context_data["cl"].result_count,
                int(term == str(self.ours.pk)),
            )
            self.assertSafe(f"/admin/search/?term={term}")

    def test_lookups(self):
        ours = {"app_label": "tickets", "model_name": "ticket", "field_name": "project"}
        found = self.client.get("/admin/autocomplete/", ours).json()["results"]
        self.assertEqual([item["text"] for item in found], ["Web shop"])
        for model, field in (("project", "client"), ("ticket", "assignee")):
            response = self.client.get(
                "/admin/autocomplete/",
                {**ours, "model_name": model, "field_name": field},
            )
            self.assertIn(response.status_code, (403, 404))

    def test_filters(self):
        menu, lumen = self.menu.pk, self.lumen.pk
        for query in (
            f"project__id__exact={menu}",
            f"project__client__id__exact={lumen}",
            f"project={menu}",
            f"assignee__id__exact={self.ben.pk}",
        ):
            response = self.client.get(f"{LIST}?{query}", follow=True)
            self.assertNotIn("lumen", self.text(response).lower(), query)

    def test_a_ticket_in_their_project(self):
        address = f"{LIST}add/?project={self.menu.pk}"
        self.assertSafe(address)
        data = self.data(
            project=self.menu.pk, subject="Hello", description="?", priority=2
        )
        response = self.assertSafe(f"{LIST}add/", 422, data=data)
        self.assertContains(response, "valid choice", status_code=422)
        self.assertEqual(self.menu.tickets.count(), 1)

    def test_a_reply_to_their_ticket(self):
        data = self.data(**{"replies-0-text": "Hello"})
        self.assertSafe(self.change(self.theirs), data=data)
        # Or through one of ours, by the number of theirs.
        for name in ("replies-0-ticket", "replies-0-id"):
            data[name] = self.theirs.pk
        self.client.post(self.change(self.ours), data)
        self.assertEqual(self.theirs.replies.count(), 1)

    def test_changing_their_reply(self):
        data = {
            "replies-TOTAL_FORMS": 1,
            "replies-INITIAL_FORMS": 1,
            "replies-0-id": self.other_reply.pk,
            "replies-0-ticket": self.ours.pk,
            "replies-0-text": "Taken over",
        }
        self.assertSafe(self.change(self.ours), data=data)
        self.other_reply.refresh_from_db()
        self.assertEqual(self.other_reply.text, "lumen reply")

    def test_export(self):
        for selected in (
            {"_selected_action": [self.ours.pk, self.theirs.pk]},
            {"_selected_action": [self.ours.pk], "select_across": 1},
        ):
            response = self.assertSafe(LIST, data={"action": "export", **selected})
            self.assertIn("Checkout", self.text(response))

    def test_attachments(self):
        response = self.client.get(self.answer.attachment.url)
        self.assertEqual(response.getvalue(), b"We are looking")
        self.assertSafe(self.other_reply.attachment.url, status=404)
        self.client.logout()
        response = self.client.get(self.answer.attachment.url)
        self.assertEqual(response.status_code, 302)

    def test_live_updates(self):
        page = self.client.get(LIST).text
        sent = {"note": NOTE.search(page)[1], "rows": {str(self.theirs.pk): "x"}}
        address, options = (
            "/admin/live/",
            {
                "content_type": "application/json",
                "headers": {"X-Backroom-Live": "1"},
            },
        )
        self.assertSafe(address, data=json.dumps(sent), **options)
        # Ben opens the same address, and someone else's note is worth nothing.
        self.client.force_login(self.ben)
        response = self.client.post(address, json.dumps(sent), **options)
        self.assertEqual(response.status_code, 404)

    def test_a_ticket_that_moves_away_while_it_is_open(self):
        page = self.client.get(self.change(self.ours)).text
        sent = {"note": NOTE.search(page)[1], "page": "x"}
        Ticket.objects.filter(pk=self.ours.pk).update(project=self.menu)
        self.log(self.ben, self.ours, "Moved")
        response = self.client.post(
            "/admin/live/",
            json.dumps(sent),
            content_type="application/json",
            headers={"X-Backroom-Live": "1"},
        )
        self.assertNotIn("lumen", response.text.lower())

    def test_agents_too(self):
        """Ana doesn't look after Lumen."""
        self.client.force_login(self.ana)
        for address in (
            "/admin/",
            LIST,
            "/admin/tickets/client/",
            "/admin/tickets/project/",
        ):
            # Colleagues are no secret, so only what's Lumen's counts.
            text = (
                self.text(self.client.get(address)).lower().replace("ben-of-lumen", "")
            )
            self.assertNotIn("lumen", text, address)
        for ticket in (self.theirs,):
            response = self.client.get(self.change(ticket))
            self.assertEqual(response.status_code, 302)
        self.assertEqual(
            self.client.get(self.other_reply.attachment.url).status_code, 404
        )

    def test_someone_without_clients(self):
        self.harbour.agents.clear()
        self.client.force_login(self.ana)
        self.assertEqual(self.client.get(LIST).context_data["cl"].result_count, 0)


class InternalNoteTests(AccessTestCase):
    """A client's own ticket, but not what the agency says about it among themselves."""

    def assertNoNote(self, address, data=None, status=200):
        if data is None:
            response = self.client.get(address, follow=True)
        else:
            response = self.client.post(address, data, follow=True)
        self.assertEqual(response.status_code, status)
        text = self.text(response).lower()
        self.assertNotIn("hush", text, address)
        self.assertNotIn("internal", text, address)
        self.assertNotIn("hidden from client", text, address)
        return response

    def test_pages(self):
        for address in (
            "/admin/",
            LIST,
            self.change(self.ours),
            f"{LIST}{self.ours.pk}/history/",
            f"{LIST}row-details/{self.ours.pk}/",
        ):
            self.assertNoNote(address)
        self.assertNoNote(self.note.attachment.url, status=404)
        self.assertNoNote(LIST, {"action": "export", "_selected_action": self.ours.pk})

    def test_the_agency_sees_it(self):
        self.client.force_login(self.ana)
        for address in (self.change(self.ours), f"{LIST}row-details/{self.ours.pk}/"):
            self.assertContains(self.client.get(address), "hush")
        response = self.client.get(self.note.attachment.url)
        self.assertEqual(response.getvalue(), b"hush, their server")

    def test_search_does_not_tell_that_it_exists(self):
        for user, count in ((self.lena, 0), (self.ana, 1)):
            self.client.force_login(user)
            found = self.client.get(LIST, {"q": "hush"}).context_data["cl"]
            self.assertEqual(found.result_count, count)
            results = self.client.get("/admin/search/", {"term": "hush"}).json()
            self.assertEqual(len(results["results"]), count)

        # What they may read, they can also find.
        self.client.force_login(self.lena)
        found = self.client.get(LIST, {"q": "looking"}).context_data["cl"]
        self.assertEqual(found.result_count, 1)

    def test_an_address_does_not_tell_that_it_exists(self):
        for query in (
            "replies__is_internal__exact=1",
            "replies__text__contains=hush",
            f"replies__id={self.note.pk}",
            f"replies={self.note.pk}",
            "replies__isnull=False",
        ):
            response = self.client.get(f"{LIST}?{query}")
            self.assertEqual(response.status_code, 400, query)

    def test_the_date_of_the_last_reply(self):
        Reply.objects.filter(is_internal=False).delete()
        for user in (self.lena, self.ana):
            self.client.force_login(user)
            (ticket,) = self.client.get(LIST).context_data["cl"].result_list
            self.assertIsNone(ticket.last_reply)

    def test_history_and_live_updates_do_not_tell_that_it_exists(self):
        page = self.client.get(self.change(self.ours)).text
        sent = json.dumps({"note": NOTE.search(page)[1], "page": "x"})
        options = {
            "content_type": "application/json",
            "headers": {"X-Backroom-Live": "1"},
        }
        self.client.force_login(self.ana)
        self.write(text="hush again", internal=True)
        self.assertEqual(self.ours.replies.count(), 3)
        self.client.force_login(self.lena)
        self.assertNotContains(self.client.get(f"{LIST}{self.ours.pk}/history/"), "ana")
        self.assertNotIn(
            "changed", self.client.post("/admin/live/", sent, **options).text
        )
        # An ordinary reply is in both.
        self.client.force_login(self.ana)
        self.write(text="Done")
        self.client.force_login(self.lena)
        self.assertContains(self.client.get(f"{LIST}{self.ours.pk}/history/"), "ana")
        self.assertIn(
            "ana changed", self.client.post("/admin/live/", sent, **options).text
        )

    def write(self, text, internal=False):
        self.ours.refresh_from_db()
        shown = list(self.ours.replies.all())
        new = f"replies-{len(shown)}"
        data = {
            "subject": self.ours.subject,
            "description": self.ours.description,
            "status": self.ours.status,
            "priority": self.ours.priority,
            "assignee": self.ana.pk,
            "replies-TOTAL_FORMS": len(shown) + 1,
            "replies-INITIAL_FORMS": len(shown),
            f"{new}-text": text,
        }
        for index, reply in enumerate(shown):
            data[f"replies-{index}-id"] = reply.pk
        if internal:
            data[f"{new}-is_internal"] = "on"
        response = self.client.post(self.change(self.ours), data)
        self.assertEqual(response.status_code, 302)


class ClientFormTests(AccessTestCase):
    """What a client sends, beyond the boxes they're shown."""

    def test_a_new_ticket(self):
        data = self.data(
            project=self.shop.pk,
            subject="Hello",
            description="?",
            priority=2,
            status="solved",
            assignee=self.ben.pk,
            created_by=self.omar.pk,
        )
        response = self.client.post(f"{LIST}add/", data)
        self.assertEqual(response.status_code, 302)
        ticket = Ticket.objects.get(subject="Hello")
        self.assertEqual(ticket.status, Ticket.Status.NEW)
        self.assertIsNone(ticket.assignee)
        self.assertEqual(ticket.created_by, self.lena)

    def test_a_reply(self):
        data = self.data(
            subject="Changed",
            status="solved",
            project=self.menu.pk,
            **{
                "replies-0-text": "Any news?",
                "replies-0-is_internal": "on",
                "replies-0-author": self.ana.pk,
            },
        )
        # The page has a row for the reply they can see.
        data.update(
            {
                "replies-TOTAL_FORMS": 2,
                "replies-INITIAL_FORMS": 1,
                "replies-0-id": self.answer.pk,
                "replies-1-text": "Any news?",
                "replies-1-is_internal": "on",
                "replies-1-author": self.ana.pk,
            }
        )
        response = self.client.post(self.change(self.ours), data)
        self.assertEqual(response.status_code, 302)
        reply = self.ours.replies.get(text="Any news?")
        self.assertEqual(reply.author, self.lena)
        self.assertFalse(reply.is_internal)
        self.answer.refresh_from_db()
        self.assertEqual(self.answer.text, "We are looking")
        self.ours.refresh_from_db()
        self.assertEqual(self.ours.subject, "Checkout is slow")
        self.assertEqual(self.ours.project, self.shop)

    def test_actions_of_the_agency(self):
        page = self.client.get(LIST).text
        self.assertNotIn("assign_to", page)
        data = {
            "action": f"assign_to_{self.ana.pk}",
            "_selected_action": self.ours.pk,
        }
        Ticket.objects.update(assignee=None)
        self.client.post(LIST, data)
        self.client.post(f"{LIST}row-action/take/{self.ours.pk}/")
        self.ours.refresh_from_db()
        self.assertIsNone(self.ours.assignee)
        for page in ("change", "delete"):
            self.client.post(f"{LIST}{self.ours.pk}/{page}/", {"post": "yes"})
        self.assertTrue(Ticket.objects.filter(pk=self.ours.pk).exists())
