"""The home page. Each role has its own, from tickets that ``visible_to()`` lets through."""

from django.db.models import Count
from django.urls import reverse
from django.utils import timezone
from django.utils.timesince import timesince

from backroom.dashboard import Chart, Number, Table

from .models import Ticket, User

Status = Ticket.Status


def home(request):
    """What people see first. Named in ``BACKROOM["HOME"]``."""
    user = request.user
    if not user.has_perm("tickets.view_ticket"):
        return []
    address = reverse("admin:tickets_ticket_changelist")
    tickets = Ticket.objects.visible_to(user).unsolved()

    def number(label, *statuses, more="", **lookups):
        """One figure, which leads to the list of the same tickets."""
        found = tickets.filter(status__in=statuses, **lookups)
        url = f"{address}?status__in={','.join(statuses)}{more}"
        return Number(label, found.count(), url=url)

    if user.is_client:
        return [
            number("Answered", Status.WAITING),
            number("We're working on it", Status.NEW, Status.OPEN),
            waiting(
                tickets.filter(status=Status.WAITING), "Answered, and waiting for you"
            ),
        ]
    mine = f"&assignee__id__exact={user.pk}"
    ours = [Status.NEW, Status.OPEN]
    parts = [
        number("Yours to answer", *ours, assignee=user, more=mine),
        number(
            "Assigned to nobody", *ours, assignee=None, more="&assignee__isnull=True"
        ),
        number("Answered, with the client", Status.WAITING),
        by_client(tickets),
        waiting(tickets.filter(status__in=ours), "Longest open"),
    ]
    if user.is_superuser:
        parts.append(by_agent(tickets.filter(status__in=ours), address))
    return parts


def by_agent(tickets, address):
    found = tickets.exclude(assignee=None).values_list("assignee").order_by("assignee")
    counts = dict(found.annotate(count=Count("pk")))
    ours = f"{address}?status__in={Status.NEW},{Status.OPEN}&assignee__id__exact="
    return Table(
        "Who has how much",
        ["Agent", "To answer"],
        [
            [(str(agent), f"{ours}{agent.pk}"), counts.get(agent.pk, 0)]
            for agent in User.objects.agency()
        ],
    )


def by_client(tickets):
    counts = {}
    names = "project__client__name", "status"
    for name, status, count in (
        tickets.order_by(*names).values_list(*names).annotate(count=Count("pk"))
    ):
        counts.setdefault(name, {})[status] = count
    return Chart(
        "Open tickets by client",
        labels=list(counts),
        series={
            status.label: [found.get(status, 0) for found in counts.values()]
            for status in (Status.NEW, Status.OPEN, Status.WAITING)
        },
        kind="bar",
    )


def waiting(tickets, title):
    now = timezone.now()
    return Table(
        title,
        ["Ticket", "Project", "Since"],
        [
            [
                (str(ticket), reverse("admin:tickets_ticket_change", args=[ticket.pk])),
                ticket.project,
                # Only the first part, or the table would be drawn again each minute.
                timesince(ticket.created, now, depth=1),
            ]
            for ticket in tickets.select_related("project").order_by("created")[:6]
        ],
        empty="Nothing.",
    )
