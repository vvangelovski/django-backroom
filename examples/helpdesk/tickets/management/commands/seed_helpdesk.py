from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from tickets.models import Client, Project, Reply, Ticket, User
from tickets.roles import make_groups

PASSWORD = "helpdesk"

# Client, who looks after it, who works there, and its projects.
CLIENTS = [
    ("Harbour Wholesale", ["ana"], ["lena", "piet"], ["Web shop", "Stock app"]),
    ("Bistro Lumen", ["ana", "ben"], ["omar"], ["Website", "Table booking"]),
    ("Kantine Ost", ["ben"], ["greta"], ["Weekly menu"]),
]
NAMES = {
    "admin": ("Mira", "Stone"),
    "ana": ("Ana", "Kovač"),
    "ben": ("Ben", "Adeyemi"),
    "lena": ("Lena", "Brandt"),
    "piet": ("Piet", "de Wit"),
    "omar": ("Omar", "Haddad"),
    "greta": ("Greta", "Lind"),
}
# Project, who asks, subject, description, priority, status, assignee, days ago, and the
# replies. One that starts with "!" is an internal note, and one with "+" has a file.
TICKETS = [
    ("Web shop", "lena", "Checkout takes a minute", "Since Monday, paying takes about a minute. Customers call us.", 4, "open", "ana", 3, [
        ("ana", "Thank you. Is it all customers, or only those who pay by card?"),
        ("ana", "!Their host moved them to a smaller server. Ask Mira before we tell them."),
        ("lena", "+checkout.png+Only by card. Here's what a customer sent us."),
    ]),
    ("Web shop", "piet", "Wrong VAT on the invoice", "Orders from Norway show 20% VAT.", 3, "waiting", "ana", 6, [
        ("ana", "Which orders? One number is enough."),
    ]),
    ("Web shop", "lena", "New photos for the home page", "We have new photos of the harbour.", 1, "new", None, 1, []),
    ("Stock app", "piet", "Scanner doesn't read small labels", "The labels on the spice jars.", 2, "new", None, 0, []),
    ("Stock app", "lena", "Export the stock list", "Our accountant needs it once a year.", 2, "solved", "ana", 24, [
        ("ana", "It's under Reports now."),
        ("lena", "Found it, thank you!"),
    ]),
    ("Website", "omar", "Opening hours in December", "We're closed from the 24th to the 27th.", 3, "open", "ben", 2, [
        ("ben", "They're in. Please have a look."),
        ("omar", "The 27th still says open."),
    ]),
    ("Website", "omar", "The map shows the old address", "We moved to Quai 9 last week.", 2, "waiting", "ana", 9, [
        ("ana", "It's right on the site now. Can you see it on your phone too?"),
        ("ana", "!Took an hour. Not in their contract."),
    ]),
    ("Table booking", "omar", "Two bookings for one table", "Table 4, on Friday at 20:00.", 4, "open", None, 0, [
        ("omar", "+bookings.csv+It happened again. The list is attached."),
    ]),
    ("Table booking", "omar", "Reminder by text message", "Could guests get a message on the day before?", 1, "solved", "ben", 40, [
        ("ben", "Yes, we've turned it on for you."),
    ]),
    ("Weekly menu", "greta", "Allergens are cut off in print", "The last column is missing on paper.", 3, "open", "ben", 4, [
        ("ben", "Which browser do you print from?"),
        ("greta", "Firefox."),
        ("ben", "!Same as the bug from March."),
    ]),
    ("Weekly menu", "greta", "Second language for the menu", "English would be enough.", 1, "waiting", "ben", 15, [
        ("ben", "We can do that. Shall we send you an offer?"),
    ]),
]  # fmt: skip


SAMPLES = Path(__file__).parents[2] / "samples"


class Command(BaseCommand):
    help = "Fill the example help desk with sample data, and an account for each role."

    @transaction.atomic
    def handle(self, **options):
        if not settings.DEBUG:
            raise CommandError("Everyone knows the password of these accounts.")
        if User.objects.exists():
            raise CommandError("The help desk already has data.")
        agents, clients = make_groups()
        people = {
            name: User(username=name, first_name=first, last_name=last, is_staff=True)
            for name, (first, last) in NAMES.items()
        }
        people["admin"].is_superuser = True
        projects = {}
        for name, _agents, works_there, names in CLIENTS:
            client = Client.objects.create(name=name)
            for username in works_there:
                people[username].client = client
            for project in names:
                projects[project] = Project.objects.create(client=client, name=project)
        for person in people.values():
            person.set_password(PASSWORD)
            person.save()
            if not person.is_superuser:
                person.groups.add(clients if person.client else agents)
        for name, looked_after_by, _people, _names in CLIENTS:
            client = Client.objects.get(name=name)
            client.agents.set([people[username] for username in looked_after_by])
        for ticket in TICKETS:
            self.open(projects, people, *ticket)
        self.stdout.write(self.style.SUCCESS("The help desk is ready."))
        for name, role in (
            ("admin", "agency admin"),
            ("ana", "agent"),
            ("lena", "client"),
        ):
            self.stdout.write(f"  {name:<6} {PASSWORD}  {role}")

    def open(self, projects, people, project, author, subject, text, *more):
        priority, status, assignee, days, replies = more
        created = timezone.now() - timedelta(days=days, hours=2)
        ticket = Ticket.objects.create(
            project=projects[project],
            created_by=people[author],
            subject=subject,
            description=text,
            priority=priority,
            status=status,
            assignee=people.get(assignee),
            created=created,
        )
        for count, (name, said) in enumerate(replies, 1):
            file = ""
            if said.startswith("+"):
                _, file, said = said.split("+", 2)
            reply = Reply(
                ticket=ticket,
                author=people[name],
                text=said.lstrip("!"),
                is_internal=said.startswith("!"),
                created=created + timedelta(minutes=25 * count),
            )
            if file:
                reply.attachment = ContentFile((SAMPLES / file).read_bytes(), file)
            reply.save()
