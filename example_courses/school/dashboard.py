from django.db.models import Count, Q
from django.urls import reverse

from backroom.dashboard import Chart, Number, Table

from .models import Course


def home(request):
    if not request.user.has_perm("school.view_course"):
        return []
    courses = Course.objects.all()
    is_editor = request.user.has_perm("school.publish_course")
    if not is_editor:
        courses = courses.filter(teacher=request.user)
    page = reverse("admin:school_course_changelist")
    waiting = courses.filter(status=Course.Status.REVIEW)
    counted = courses.annotate(
        started=Count("enrolments"),
        done=Count("enrolments", filter=Q(enrolments__finished__isnull=False)),
    ).order_by("-started")[:8]
    return [
        Number(
            "Waiting for review", waiting.count(), url=f"{page}?status__exact=review"
        ),
        Number(
            "Published" if is_editor else "Your published courses",
            courses.filter(status=Course.Status.PUBLISHED).count(),
            url=f"{page}?status__exact=published",
        ),
        Chart(
            "Students",
            [course.title for course in counted],
            {
                "Started": [course.started for course in counted],
                "Finished": [course.done for course in counted],
            },
            kind="bar",
        ),
        Table(
            "To review" if is_editor else "Sent for review",
            ["Course", "Teacher"],
            [
                [
                    (course, reverse("admin:school_course_change", args=[course.pk])),
                    course.teacher,
                ]
                for course in waiting.select_related("teacher")
            ],
            empty="Nothing is waiting.",
        ),
    ]
