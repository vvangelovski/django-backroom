"""Takes the pictures of the online courses, with ``tox -e screenshots``."""

from school.models import Course, Section

from tests.e2e.camera import CameraTestCase, ExampleCamera
from tests.e2e.film import Film, FilmTestCase


class CoursesScreenshots(ExampleCamera, CameraTestCase):
    seed = "seed_courses"

    def test_list(self):
        self.enter("editor")
        self.page.goto("/admin/school/course/")
        self.shoot("courses")

    def test_outline(self):
        page = self.page
        self.enter("editor")
        course = Course.objects.get(title="Watercolour landscapes")
        page.set_viewport_size({"width": 1120, "height": 860})
        page.goto(f"/admin/school/course/{course.pk}/change/")
        page.get_by_role("tab", name="Contents").click()
        self.shoot("courses-outline")


class CoursesAnimations(ExampleCamera, FilmTestCase):
    seed = "seed_courses"

    def test_order(self):
        """A lesson goes to the top."""
        page = self.page
        self.enter("teacher")
        section = Section.objects.get(title="A starter of your own")
        page.goto(f"/admin/school/section/{section.pk}/change/")
        film = Film(self.part(page, page.locator("main a").first, 560))
        film.wait(1000)
        handles = page.locator(".br-inline .br-handle")
        top = handles.first.bounding_box()
        film.hold(handles.nth(2), (top["x"] + 9, top["y"] - 4))
        film.wait(1200)
        film.save("courses-moving")
