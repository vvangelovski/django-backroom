"""The help desk example. Run with ``tox -e helpdesk``."""

import tempfile

from django.core.files.base import ContentFile
from django.test import override_settings
from tickets.models import Client, Project, Reply, Ticket, User
from tickets.roles import make_groups


class HelpDesk:
    """
    Two clients of one agency. Whatever belongs to Lumen has "lumen" in it, and internal
    notes have "hush", so that a test can look for them on any page.
    """

    def set_up_people(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        changed = override_settings(MEDIA_ROOT=folder.name)
        changed.enable()
        self.addCleanup(changed.disable)

        agents, clients = make_groups()
        self.clients = clients
        self.harbour = Client.objects.create(name="Harbour")
        self.lumen = Client.objects.create(name="Bistro Lumen")
        # The tests in a browser have made this account already, to log in with.
        self.root = User.objects.filter(username="root").first()
        self.root = self.root or User.objects.create_superuser("root")
        self.ana = self.person("ana", agents)
        self.ben = self.person("ben-of-lumen", agents)
        self.lena = self.person("lena", clients, client=self.harbour)
        self.omar = self.person("omar-of-lumen", clients, client=self.lumen)
        self.harbour.agents.add(self.ana)
        self.lumen.agents.add(self.ben)
        self.shop = Project.objects.create(client=self.harbour, name="Web shop")
        self.menu = Project.objects.create(client=self.lumen, name="Lumen menu")
        self.ours = self.ticket(self.shop, self.lena, "Checkout is slow", self.ana)
        self.theirs = self.ticket(self.menu, self.omar, "Lumen prices", self.ben)
        self.note = self.reply(self.ours, self.ana, "hush, their server", True)
        self.answer = self.reply(self.ours, self.ana, "We are looking")
        self.other_reply = self.reply(self.theirs, self.ben, "lumen reply")

    def person(self, name, group, client=None):
        # Without a password, which would take most of the time of these tests.
        user = User.objects.create_user(name, is_staff=True, client=client)
        user.groups.add(group)
        return user

    def ticket(self, project, user, subject, assignee=None):
        return Ticket.objects.create(
            project=project,
            subject=subject,
            description=f"About {project.name}",
            created_by=user,
            assignee=assignee,
        )

    def reply(self, ticket, author, text, is_internal=False):
        name = f"{text.split()[0].strip(',')}.txt"
        return Reply.objects.create(
            ticket=ticket,
            author=author,
            text=text,
            is_internal=is_internal,
            attachment=ContentFile(text.encode(), name=name),
        )
