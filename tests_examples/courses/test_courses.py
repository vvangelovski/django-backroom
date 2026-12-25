from django.contrib.auth.models import User
from school.copying import copy_course
from school.models import Choice, Course, Enrolment, Lesson, Question, Section, Student

from tests_examples import ExampleTestCase


class CoursesTests(ExampleTestCase):
    seed = "seed_courses"

    def setUp(self):
        self.draft = Course.objects.get(title="Sourdough")
        self.published = Course.objects.get(title="Bread for beginners")
        self.theirs = Course.objects.get(title="Watercolour landscapes")

    def test_each_account_opens_what_it_may_see(self):
        self.assertNotIn("Student", self.open_everything("teacher"))
        self.assertIn("Student", self.open_everything("editor"))
        self.assertIn("User", self.open_everything("admin"))

    def test_teachers_only_reach_their_own_courses(self):
        self.log_in("teacher")
        section = self.theirs.sections.first()
        lesson = section.lessons.first()
        for obj in (self.theirs, section, lesson):
            page = self.client.get(self.url(type(obj), "change", obj.pk))
            self.assertNotEqual(page.status_code, 200)
            self.assertNotContains(self.client.get(self.url(type(obj))), "atercolour")
        # Someone else's section can't be sent by its number either.
        mine = self.draft.sections.first().lessons.first()
        address = self.url(Lesson, "change", mine.pk)
        self.assertEqual(self.save(address, section=section.pk).status_code, 422)

    def test_what_students_see_only_changes_after_a_review(self):
        self.log_in("teacher")
        question = Question.objects.filter(
            lesson__section__course=self.published
        ).first()
        for obj in (self.published, question, question.lesson, question.lesson.section):
            address = self.url(type(obj), "change", obj.pk)
            self.assertEqual(self.client.get(address).status_code, 200)
            self.assertEqual(self.client.post(address, {}).status_code, 403)
        # Nor by moving something of a draft into it, or adding to it.
        address = self.url(Section, "change", self.draft.sections.first().pk)
        self.assertEqual(self.save(address, course=self.published.pk).status_code, 422)

    def test_from_draft_to_published(self):
        self.log_in("teacher")
        empty = Lesson.objects.create(
            section=self.draft.sections.first(), title="Tools"
        )
        response = self.press(self.draft, "submit")
        [message] = self.messages(response)
        self.assertIn("“Tools” in “A starter of your own” is empty.", message)
        self.assertIn(self.url(Lesson, "change", empty.pk), message)
        empty.delete()
        self.press(self.draft, "submit")
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.status, "review")
        self.press(self.draft, "publish")
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.status, "review")

        self.log_in("editor")
        response = self.press(self.draft, "reopen")
        self.assertContains(response, "Send it back", status_code=422)
        address = self.url(Course, "action", "object", "reopen", self.draft.pk)
        self.client.post(address, {"remarks": "Say how warm the kitchen is."})
        self.draft.refresh_from_db()
        self.assertEqual((self.draft.status, self.draft.sent), ("draft", None))
        self.log_in("teacher")
        home = self.client.get("/admin/")
        self.assertContains(home, "Say how warm the kitchen is.")
        self.log_in("editor")
        self.press(self.draft, "publish")
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.status, "published")

    def test_a_question_needs_a_right_answer(self):
        self.log_in("editor")
        choice = Choice.objects.filter(is_right=True).first()
        address = self.url(Question, "change", choice.question_id)
        data = self.form_data(address)
        prefix = next(
            name[: -len("id")]
            for name, value in data.items()
            if name.startswith("choices-")
            and name.endswith("-id")
            and str(value) == str(choice.pk)
        )
        del data[f"{prefix}is_right"]
        response = self.client.post(address, data)
        self.assertContains(
            response, "Tick at least one right answer.", status_code=422
        )

    def test_lessons_are_put_in_order(self):
        self.log_in("teacher")
        section = self.draft.sections.first()
        before = [lesson.title for lesson in section.lessons.all()]
        address = self.url(Section, "change", section.pk)
        places = {f"lessons-{index}-position": 3 - index for index in range(3)}
        self.assertEqual(self.save(address, **places).status_code, 302)
        after = [lesson.title for lesson in section.lessons.all()]
        self.assertEqual(after, before[::-1])

    def test_a_moved_lesson_goes_last(self):
        self.log_in("teacher")
        first, second = self.draft.sections.all()
        lesson = first.lessons.first()
        address = self.url(Lesson, "change", lesson.pk)
        response = self.save(address, section=second.pk)
        self.assertRedirects(response, self.url(Section, "change", second.pk))
        self.assertEqual(second.lessons.last(), lesson)
        history = self.client.get(self.url(Course, "history", self.draft.pk))
        self.assertContains(history, f"Changed the lesson “{lesson}”.")

    def test_nobody_publishes_their_own_course(self):
        self.log_in("editor")
        Course.objects.filter(pk=self.theirs.pk).update(teacher=self.user)
        self.press(self.theirs, "publish")
        self.theirs.refresh_from_db()
        self.assertEqual(self.theirs.status, "review")

    def test_a_course_goes_to_someone_who_works_here(self):
        User.objects.filter(username="teacher").update(is_active=False)
        self.log_in("editor")
        address = self.url(Course, "change", self.theirs.pk)
        teacher = self.draft.teacher_id
        self.assertEqual(self.save(address, teacher=teacher).status_code, 422)
        self.assertEqual(self.save(address).status_code, 302)

    def test_deleting_a_row_says_what_goes_with_it(self):
        """Backroom asks, because the form doesn't show what's in a section."""
        self.log_in("teacher")
        address = self.url(Course, "change", self.draft.pk)
        ticked = {"sections-0-DELETE": "on"}
        response = self.save(address, **ticked)
        self.assertContains(response, "3 lessons", status_code=422)
        self.assertEqual(self.draft.sections.count(), 2)
        self.assertEqual(self.save(address, **ticked, _cascade="1").status_code, 302)
        self.assertEqual(self.draft.sections.count(), 1)

    def test_a_copy_has_everything_but_students(self):
        copy = copy_course(self.published)
        self.assertEqual((copy.status, copy.enrolments.count()), ("draft", 0))

        def content(course):
            return [
                (
                    section.title,
                    lesson.title,
                    lesson.text,
                    question.text,
                    choice.text,
                    choice.is_right,
                )
                for section in course.sections.all()
                for lesson in section.lessons.all()
                for question in lesson.questions.all() or [Question()]
                for choice in (question.choices.all() if question.pk else [Choice()])
            ]

        self.assertEqual(content(copy), content(self.published))
        self.assertEqual(self.published.sections.count(), 2)

    def test_the_outline_shows_text_as_text(self):
        lesson = self.draft.sections.first().lessons.first()
        Lesson.objects.filter(pk=lesson.pk).update(title="<script>alert(1)</script>")
        self.log_in("editor")
        page = self.client.get(self.url(Course, "change", self.draft.pk))
        self.assertContains(page, "&lt;script&gt;alert(1)")
        self.assertNotContains(page, "<script>alert(1)")

    def test_nobody_takes_a_course_twice(self):
        self.log_in("editor")
        taken = Enrolment.objects.first()
        data = {
            "student": taken.student_id,
            "course": taken.course_id,
            "started": "2026-12-01",
        }
        response = self.client.post(self.url(Enrolment, "add"), data)
        self.assertContains(response, "takes the course already", status_code=422)
        self.assertEqual(Student.objects.count(), 6)
        self.assertEqual(User.objects.count(), 4)
