from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class Course(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        REVIEW = "review", "Waiting for review"
        PUBLISHED = "published", "Published"

    LEVELS = [
        ("beginner", "Beginner"),
        ("intermediate", "Intermediate"),
        ("advanced", "Advanced"),
    ]

    title = models.CharField(max_length=120)
    slug = models.SlugField(max_length=120, unique=True)
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL, models.PROTECT, related_name="courses"
    )
    level = models.CharField(max_length=20, choices=LEVELS, default="beginner")
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.DRAFT, editable=False
    )
    summary = models.CharField(max_length=200, blank=True)
    description = models.TextField(blank=True)
    picture = models.ImageField(upload_to="courses", blank=True)
    sent = models.DateTimeField("waiting since", blank=True, null=True, editable=False)
    remarks = models.TextField(
        "remarks for the teacher",
        blank=True,
        help_text="Only seen here, never by students.",
    )

    class Meta:
        ordering = ["title"]
        permissions = [("publish_course", "Can publish courses")]

    def __str__(self):
        return self.title

    def missing(self):
        """What a student would run into, as what it's about and a sentence."""
        sections = list(self.sections.prefetch_related("lessons__questions__choices"))
        if not sections:
            return [(self, "The course has no sections.")]
        found = [(s, f"“{s}” has no lessons.") for s in sections if not s.lessons.all()]
        for section in sections:
            for lesson in section.lessons.all():
                name = f"“{lesson}” in “{section}”"
                is_quiz = lesson.kind == Lesson.Kind.QUIZ
                if lesson.kind == Lesson.Kind.VIDEO and not lesson.video:
                    found.append((lesson, f"{name} has no video."))
                if lesson.kind == Lesson.Kind.TEXT and not (
                    lesson.text or lesson.handout
                ):
                    found.append((lesson, f"{name} is empty."))
                questions = lesson.questions.all() if is_quiz else []
                if is_quiz and not questions:
                    found.append((lesson, f"The quiz {name} has no questions."))
                for question in questions:
                    if not any(choice.is_right for choice in question.choices.all()):
                        sentence = f"“{question}” in “{lesson}” has no right answer."
                        found.append((question, sentence))
        return found


class Section(models.Model):
    course = models.ForeignKey(Course, models.CASCADE, related_name="sections")
    title = models.CharField(max_length=120)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["course", "position", "pk"]

    def __str__(self):
        return self.title


class Lesson(models.Model):
    class Kind(models.TextChoices):
        TEXT = "text", "Text"
        VIDEO = "video", "Video"
        QUIZ = "quiz", "Quiz"

    section = models.ForeignKey(Section, models.CASCADE, related_name="lessons")
    title = models.CharField(max_length=120)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.TEXT)
    minutes = models.PositiveSmallIntegerField(default=10)
    text = models.TextField(blank=True)
    video = models.URLField(blank=True)
    handout = models.FileField(upload_to="handouts", blank=True)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["section", "position", "pk"]

    def __str__(self):
        return self.title


class Question(models.Model):
    lesson = models.ForeignKey(Lesson, models.CASCADE, related_name="questions")
    text = models.CharField("question", max_length=250)
    explanation = models.TextField(blank=True, help_text="Shown after answering.")
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["lesson", "position", "pk"]

    def __str__(self):
        return self.text


class Choice(models.Model):
    question = models.ForeignKey(Question, models.CASCADE, related_name="choices")
    text = models.CharField("answer", max_length=200)
    is_right = models.BooleanField("right", default=False)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "pk"]

    def __str__(self):
        return self.text


class Student(models.Model):
    name = models.CharField(max_length=100)
    email = models.EmailField(unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Enrolment(models.Model):
    student = models.ForeignKey(Student, models.CASCADE, related_name="enrolments")
    course = models.ForeignKey(Course, models.CASCADE, related_name="enrolments")
    started = models.DateField(default=timezone.localdate)
    finished = models.DateField(blank=True, null=True)

    class Meta:
        ordering = ["-started", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["student", "course"],
                name="once_per_course",
                violation_error_message="This student takes the course already.",
            )
        ]

    def __str__(self):
        return f"{self.student} in {self.course}"

    def clean(self):
        if self.finished and self.started and self.finished < self.started:
            raise ValidationError({"finished": "This is before the start."})
