import random
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import Group, Permission, User
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from school.models import Choice, Course, Enrolment, Lesson, Question, Section, Student

COURSES = [
    (
        "Bread for beginners",
        "teacher",
        "published",
        ["Flour and water", "The first loaf"],
    ),
    ("Sourdough", "teacher", "draft", ["A starter of your own", "Shaping"]),
    (
        "Watercolour landscapes",
        "colleague",
        "review",
        ["Paper and paint", "Skies", "Trees"],
    ),
    ("Repair your bicycle", "colleague", "published", ["Tools", "Brakes", "Gears"]),
]
STUDENTS = [
    "Ana Prieto",
    "Ben Carter",
    "Chiara Conti",
    "Dmitri Orlov",
    "Efua Mensah",
    "Finn Berg",
]
CONTENT = ("section", "lesson", "question", "choice")
ROLES = {
    "teacher": {
        "course": "view add change",
        **dict.fromkeys(CONTENT, "view add change delete"),
        "enrolment": "view",
    },
    "editor": {
        "course": "view add change delete publish",
        **dict.fromkeys(CONTENT, "view add change delete"),
        "enrolment": "view add change delete",
        "student": "view add change",
    },
}


SAMPLES = Path(__file__).parents[2] / "samples"


def sample(name):
    return ContentFile((SAMPLES / name).read_bytes(), name)


class Command(BaseCommand):
    help = "Fill the courses example. Makes the accounts admin, teacher, colleague and editor."

    @transaction.atomic
    def handle(self, **options):
        if not settings.DEBUG:
            raise CommandError(
                "The accounts have a known password, so this needs DEBUG."
            )
        if Course.objects.exists():
            raise CommandError("There are courses already.")
        pick = random.Random(1)
        groups = {}
        for role, models in ROLES.items():
            groups[role] = Group.objects.create(name=role.title())
            groups[role].permissions.set(
                Permission.objects.filter(
                    content_type__app_label="school",
                    codename__in=[
                        f"{verb}_{model}"
                        for model, verbs in models.items()
                        for verb in verbs.split()
                    ],
                )
            )
        users = {"admin": User.objects.create_superuser("admin", password="example")}
        for name, role in [
            ("teacher", "teacher"),
            ("colleague", "teacher"),
            ("editor", "editor"),
        ]:
            users[name] = User.objects.create_user(
                name, password="example", is_staff=True
            )
            users[name].groups.add(groups[role])

        students = [
            Student.objects.create(name=name, email=f"{slugify(name)}@example.com")
            for name in STUDENTS
        ]
        for title, teacher, status, sections in COURSES:
            course = Course.objects.create(
                title=title,
                slug=slugify(title),
                teacher=users[teacher],
                status=status,
                sent=timezone.now() - timedelta(days=2) if status == "review" else None,
                summary=f"{title}, step by step.",
                picture=sample(f"{slugify(title)}.jpg"),
                description=f"<p>Everything you need to start with {title.lower()}.</p>",
            )
            for place, name in enumerate(sections, 1):
                self.fill(
                    Section.objects.create(course=course, title=name, position=place)
                )
            if status == "published":
                for student in pick.sample(students, 4):
                    started = timezone.localdate() - timedelta(
                        days=pick.randrange(20, 90)
                    )
                    Enrolment.objects.create(
                        student=student,
                        course=course,
                        started=started,
                        finished=started + timedelta(days=15)
                        if pick.random() < 0.5
                        else None,
                    )
        self.stdout.write(
            f"Added {len(COURSES)} courses. Log in as {', '.join(users)}, password: example."
        )

    def fill(self, section):
        Lesson.objects.create(
            section=section,
            title=f"About {section.title.lower()}",
            text="<p>Read this first.</p>",
            handout=sample("first-loaf.pdf")
            if section.title == "The first loaf"
            else "",
            position=1,
        )
        Lesson.objects.create(
            section=section,
            title=f"Watch: {section.title.lower()}",
            kind="video",
            video="https://example.com/video",
            position=2,
        )
        quiz = Lesson.objects.create(
            section=section,
            title="What do you remember?",
            kind="quiz",
            minutes=5,
            position=3,
        )
        question = Question.objects.create(
            lesson=quiz, text=f"What was “{section.title}” about?", position=1
        )
        for place, (text, is_right) in enumerate(
            [("What the title says", True), ("Something else", False)], 1
        ):
            Choice.objects.create(
                question=question, text=text, is_right=is_right, position=place
            )
