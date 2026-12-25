"""
Content in four levels: a course has sections, those have lessons, and a quiz has questions
with answers.

Django has no inlines inside inlines. So each level is an inline of the one above, with a link to
a page of its own, and each page links back up.
"""

from django.contrib import admin
from django.core.exceptions import ValidationError
from django.forms.models import BaseInlineFormSet
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.html import format_html, format_html_join

from backroom.actions import action
from backroom.filters import AutocompleteFilter, DateRangeFilter, MultipleChoiceFilter

from .copying import copy_course
from .models import Choice, Course, Enrolment, Lesson, Question, Section, Student

admin.site.site_header = "Lantern School"
admin.site.site_url = None


def is_editor(user):
    return user.has_perm("school.publish_course")


class OwnCoursesMixin:
    """
    Teachers see their own courses, and change them as long as they're drafts. Otherwise
    something could reach students that nobody has reviewed. Editors see and change all.
    """

    to_course = ""  # The way from this model to its course.

    def path(self, *names):
        return "__".join(name for name in (self.to_course, *names) if name)

    def get_queryset(self, request):
        found = super().get_queryset(request)
        if is_editor(request.user):
            return found
        return found.filter(**{self.path("teacher"): request.user})

    def course_of(self, obj):
        for name in filter(None, self.to_course.split("__")):
            obj = getattr(obj, name)
        return obj

    def is_open(self, request, obj):
        return (
            obj is None
            or is_editor(request.user)
            or self.course_of(obj).status == Course.Status.DRAFT
        )

    def has_change_permission(self, request, obj=None):
        allowed = super().has_change_permission(request, obj)
        return allowed and self.is_open(request, obj)

    def has_delete_permission(self, request, obj=None):
        allowed = super().has_delete_permission(request, obj)
        return allowed and self.is_open(request, obj)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        # Not only what's offered: this also refuses the number of someone else's section.
        related = self.admin_site._registry.get(db_field.remote_field.model)
        if isinstance(related, OwnCoursesMixin):
            found = related.get_queryset(request)
            if not is_editor(request.user):
                found = found.filter(**{related.path("status"): Course.Status.DRAFT})
            kwargs["queryset"] = found
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


class LevelAdmin(OwnCoursesMixin, admin.ModelAdmin):
    """A page between a course and its smallest parts."""

    parent = ""

    def get_object_links(self, request, obj):
        above = getattr(obj, self.parent)
        address = reverse(
            f"admin:school_{self.parent}_change",
            args=[above.pk],
            current_app=self.admin_site.name,
        )
        return [(f"Up to “{above}”", address), *super().get_object_links(request, obj)]


class SectionInline(admin.TabularInline):
    model = Section
    ordering_field = "position"
    show_change_link = True
    extra = 0
    tab = True


class LessonInline(admin.TabularInline):
    model = Lesson
    fields = ["title", "kind", "minutes", "position"]
    ordering_field = "position"
    show_change_link = True
    extra = 0


class QuestionInline(admin.TabularInline):
    model = Question
    fields = ["text", "position"]
    ordering_field = "position"
    show_change_link = True
    extra = 0


class ChoiceFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        answers = [
            form.cleaned_data
            for form in self.forms
            if form.is_valid()
            and form.cleaned_data.get("text")
            and not form.cleaned_data.get("DELETE")
        ]
        if answers and not any(answer["is_right"] for answer in answers):
            raise ValidationError("Tick at least one right answer.")


class ChoiceInline(admin.TabularInline):
    model = Choice
    formset = ChoiceFormSet
    ordering_field = "position"
    extra = 0
    min_num = 2


@admin.register(Course)
class CourseAdmin(OwnCoursesMixin, admin.ModelAdmin):
    icon = "graduation-cap"
    list_display = ["title", "teacher", "level", "status", "lessons"]
    list_filter = [("status", MultipleChoiceFilter), "level"]
    list_select_related = ["teacher"]
    search_fields = ["title", "summary"]
    prepopulated_fields = {"slug": ["title"]}
    radio_fields = {"level": admin.HORIZONTAL}
    rich_text_fields = ["description"]
    readonly_fields = ["status", "outline"]
    status_labels = {
        "status": {"draft": "neutral", "review": "warning", "published": "success"}
    }
    row_details = ["summary", SectionInline]
    object_actions = ["submit", "publish", "reopen", "copy"]
    inlines = [SectionInline]
    fieldsets = [
        (None, {"fields": ["title", "status", "remarks"]}),
        (
            "About",
            {
                "classes": ["tab"],
                "fields": [
                    "slug",
                    "teacher",
                    "level",
                    "summary",
                    "description",
                    "picture",
                ],
            },
        ),
        ("Contents", {"classes": ["tab"], "fields": ["outline"]}),
    ]

    @admin.display(description="Contents")
    def outline(self, obj):
        """Everything in the course on one page, with a way to each part."""
        if obj.pk is None:
            return None
        return format_html_join(
            "",
            "<p><strong>{}</strong></p><ul>{}</ul>",
            (
                (section, format_html_join("", "<li>{}</li>", self.describe(section)))
                for section in obj.sections.prefetch_related(
                    "lessons__questions__choices"
                )
            ),
        )

    def describe(self, section):
        for lesson in section.lessons.all():
            address = reverse(
                "admin:school_lesson_change",
                args=[lesson.pk],
                current_app=self.admin_site.name,
            )
            is_quiz = lesson.kind == Lesson.Kind.QUIZ
            questions = format_html_join(
                "",
                "<li>{} ({})</li>",
                (
                    (
                        question,
                        ", ".join(
                            f"{'✓ ' if choice.is_right else ''}{choice}"
                            for choice in question.choices.all()
                        ),
                    )
                    for question in (lesson.questions.all() if is_quiz else ())
                ),
            )
            yield (
                format_html(
                    '<a href="{}">{}</a>, {}, {} min<ul>{}</ul>',
                    address,
                    lesson,
                    lesson.get_kind_display().lower(),
                    lesson.minutes,
                    questions,
                ),
            )

    @admin.display(description="Lessons")
    def lessons(self, obj):
        return Lesson.objects.filter(section__course=obj).count()

    def get_readonly_fields(self, request, obj=None):
        if is_editor(request.user):
            return self.readonly_fields
        return [*self.readonly_fields, "teacher", "remarks"]

    def save_model(self, request, obj, form, change):
        if obj.teacher_id is None:
            obj.teacher = request.user
        super().save_model(request, obj, form, change)

    def has_submit_permission(self, request, obj=None):
        is_draft = obj is None or obj.status == Course.Status.DRAFT
        return is_draft and self.has_change_permission(request, obj)

    def has_publish_permission(self, request, obj=None):
        is_open = obj is None or obj.status != Course.Status.PUBLISHED
        return is_open and is_editor(request.user)

    def has_reopen_permission(self, request, obj=None):
        if obj is None:
            return request.user.has_perm("school.change_course")
        if is_editor(request.user):
            return obj.status != Course.Status.DRAFT
        # A teacher may take their course back until it's published.
        return obj.status == Course.Status.REVIEW and obj.teacher == request.user

    def move_to(self, request, obj, status, message):
        """Change the status, unless a student would run into something that's missing."""
        missing = obj.missing() if status != Course.Status.DRAFT else []
        for sentence in missing:
            self.message_user(request, sentence, "error")
        if missing:
            return
        obj.status = status
        obj.save()
        self.log_change(request, obj, message)
        self.message_user(request, f"{obj}: {message}")

    @action(description="Send for review", permissions=["submit"])
    def submit(self, request, obj):
        self.move_to(request, obj, Course.Status.REVIEW, "Sent for review.")

    @action(description="Publish", permissions=["publish"])
    def publish(self, request, obj):
        self.move_to(request, obj, Course.Status.PUBLISHED, "Published.")

    @action(
        description="Back to draft",
        permissions=["reopen"],
        confirm="Make this course a draft again? Then nobody can start it.",
        danger=True,
    )
    def reopen(self, request, obj):
        self.move_to(request, obj, Course.Status.DRAFT, "Made a draft again.")

    @action(description="Copy", permissions=["add"])
    def copy(self, request, obj):
        new = copy_course(obj)
        self.log_addition(request, new, f"Copied from {obj}.")
        self.message_user(request, f"This is a copy of {obj}, with everything in it.")
        return redirect("admin:school_course_change", new.pk)


@admin.register(Section)
class SectionAdmin(LevelAdmin):
    icon = "layers"
    parent = to_course = "course"
    list_display = ["title", "course"]
    list_filter = [("course", AutocompleteFilter)]
    search_fields = ["title", "course__title"]
    autocomplete_fields = ["course"]
    fields = ["course", "title"]
    inlines = [LessonInline]


@admin.register(Lesson)
class LessonAdmin(LevelAdmin):
    icon = "book"
    parent = "section"
    to_course = "section__course"
    list_display = ["title", "section", "course", "kind", "minutes"]
    list_filter = [
        ("kind", MultipleChoiceFilter),
        ("section__course", AutocompleteFilter),
    ]
    list_select_related = ["section__course"]
    search_fields = ["title", "section__title", "section__course__title"]
    autocomplete_fields = ["section"]
    radio_fields = {"kind": admin.HORIZONTAL}
    rich_text_fields = ["text"]
    conditional_fields = {
        "video": {"kind": "video"},
        "text": {"kind": ["text", "video"]},
    }
    fields = ["section", "title", "kind", "minutes", "video", "text", "handout"]
    inlines = [QuestionInline]

    @admin.display(description="Course", ordering="section__course__title")
    def course(self, obj):
        return obj.section.course

    def get_lookup_label(self, lesson):
        return f"{lesson} ({lesson.section.course})"

    def get_inlines(self, request, obj):
        # Save a new lesson as a quiz first. Then it has a place for questions.
        return self.inlines if obj and obj.kind == Lesson.Kind.QUIZ else []


@admin.register(Question)
class QuestionAdmin(LevelAdmin):
    parent = "lesson"
    to_course = "lesson__section__course"
    list_display = ["text", "lesson"]
    search_fields = ["text"]
    autocomplete_fields = ["lesson"]
    fields = ["lesson", "text", "explanation"]
    inlines = [ChoiceInline]


@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    icon = "users"
    list_display = ["name", "email"]
    search_fields = ["name", "email"]


@admin.register(Enrolment)
class EnrolmentAdmin(OwnCoursesMixin, admin.ModelAdmin):
    icon = "ticket"
    to_course = "course"
    list_display = ["student", "course", "started", "finished"]
    list_filter = [("course", AutocompleteFilter), ("started", DateRangeFilter)]
    list_select_related = ["student", "course"]
    search_fields = ["student__name", "student__email", "course__title"]
    autocomplete_fields = ["student", "course"]
    date_hierarchy = "started"
