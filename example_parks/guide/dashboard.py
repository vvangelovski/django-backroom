from django.urls import reverse

from backroom.dashboard import Number, Table

from .admin import current
from .models import Notice, Trail


def home(request):
    if not request.user.has_perm("guide.view_notice"):
        return []
    trails = reverse("admin:guide_trail_changelist")
    notices = reverse("admin:guide_notice_changelist")
    closed = Trail.objects.filter(is_closed=True).select_related("place")
    now = current(Notice.objects.select_related("place"))
    return [
        Number("Closed trails", closed.count(), url=f"{trails}?is_closed__exact=1"),
        Number("Notices today", now.count(), url=f"{notices}?when=now"),
        Table(
            "Closed trails",
            ["Trail", "Where", "Why", "Until"],
            [
                [
                    (trail, reverse("admin:guide_trail_change", args=[trail.pk])),
                    trail.place,
                    trail.closed_because,
                    trail.closed_until,
                ]
                for trail in closed[:8]
            ],
            empty="Every trail is open.",
        ),
        Table(
            "Notices today",
            ["Notice", "Where"],
            [
                [
                    (notice, reverse("admin:guide_notice_change", args=[notice.pk])),
                    notice.place,
                ]
                for notice in now[:8]
            ],
            empty="Nothing to warn about.",
        ),
    ]
