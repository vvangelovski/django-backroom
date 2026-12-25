from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from backroom.dashboard import Chart, Number, Table

from .models import Booking, Cleaning, Home


def home(request):
    today = timezone.localdate()
    parts = []
    if request.user.has_perm("homes.view_booking"):
        page = reverse("admin:homes_booking_changelist")
        booked = Booking.objects.exclude(status=Booking.Status.CANCELLED)
        requests = booked.filter(status=Booking.Status.REQUESTED)
        days = [today + timedelta(days=count) for count in range(14)]
        stays = list(
            booked.filter(arrival__lte=days[-1], departure__gt=today).values_list(
                "arrival", "departure"
            )
        )
        week = today, today + timedelta(days=6)
        parts += [
            Number(
                "To confirm", requests.count(), url=f"{page}?status__exact=requested"
            ),
            Number(
                "Homes",
                Home.objects.filter(is_listed=True, listed_from__lte=today).count(),
                "listed now",
            ),
            Chart(
                "Homes taken",
                [f"{day:%a} {day.day}" for day in days],
                {"Homes": [sum(a <= day < d for a, d in stays) for day in days]},
                kind="column",
                note="Each night of the next two weeks, with what’s only requested.",
            ),
            stays_on("arrival", "Arriving this week", booked, week),
            stays_on("departure", "Leaving this week", booked, week),
        ]
    if request.user.has_perm("homes.change_cleaning"):
        cleanings = Cleaning.objects.filter(is_done=False, day__lte=today)
        if not request.user.has_perm("homes.add_cleaning"):
            cleanings = cleanings.filter(cleaner=request.user)
        parts.append(
            Table(
                "To clean",
                ["Home", "Address", "Planned for"],
                [
                    [
                        (
                            cleaning.home,
                            reverse("admin:homes_cleaning_change", args=[cleaning.pk]),
                        ),
                        cleaning.home.address,
                        "Today"
                        if cleaning.day == today
                        else f"{cleaning.day:%a %d %b}, overdue",
                    ]
                    for cleaning in cleanings.select_related("home")
                ],
                empty="Nothing left for today.",
            )
        )
    return parts


def stays_on(name, title, booked, week):
    stays = booked.filter(**{f"{name}__range": week}).select_related("home", "guest")
    return Table(
        title,
        ["Day", "Home", "Guest", "Status"],
        [
            [
                f"{getattr(stay, name):%a %d %b}",
                stay.home,
                (stay.guest, reverse("admin:homes_booking_change", args=[stay.pk])),
                stay.get_status_display(),
            ]
            for stay in stays.order_by(name)
        ],
        empty="Nobody this week.",
    )
