from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format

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
    parts = [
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
            ["Course", "Teacher", "Since"],
            [
                [
                    (course, reverse("admin:school_course_change", args=[course.pk])),
                    course.teacher,
                    date_format(timezone.localtime(course.sent)) if course.sent else "",
                ]
                for course in waiting.select_related("teacher").order_by("sent")
            ],
            empty="Nothing is waiting.",
        ),
    ]
    back = courses.filter(status=Course.Status.DRAFT, teacher=request.user)
    back = back.exclude(remarks="")
    if back:
        parts.insert(
            0,
            Table(
                "Came back to you",
                ["Course", "What to change"],
                [
                    [
                        (
                            course,
                            reverse("admin:school_course_change", args=[course.pk]),
                        ),
                        course.remarks,
                    ]
                    for course in back
                ],
            ),
        )
    return parts
