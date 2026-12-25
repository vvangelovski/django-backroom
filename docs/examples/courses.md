# Online courses

A school with courses that teachers write and an editor publishes. Django has no inlines inside
inlines, and this shows a way around it for content in four levels: a course has sections, those
have lessons, and a quiz has questions with answers.

![Dragging a lesson to the top of its section](../_static/screenshots/courses-moving.webp)

Each level is an inline of the one above it, with a link to a page of its own, and each page links
back up. One tab of a course shows everything in it:

![A course with all its sections, lessons and questions on one tab](../_static/screenshots/courses-outline.webp)

## Start it

In [the folder and virtual environment](index.md#set-up-once) that all examples share:

```sh
python examples/courses/manage.py migrate
python examples/courses/manage.py seed_courses
python examples/courses/manage.py runserver
```

It's at <http://localhost:8000/admin/>. If another example is still running, add another port, such
as `8001`, to the last line.

Log in as one of these. The password is `example` for each:

| Name | Who that is | What to try |
| --- | --- | --- |
| `teacher` | Writes two of the courses | Drag the lessons of "Sourdough" into another order. Send it for review |
| `editor` | Reviews and publishes | Send a course back with a remark, or publish it. Copy one with everything in it |
| `colleague`, `admin` | Another teacher, and someone who may do everything | |

## Review before it's public

A teacher can change a course only while it's a draft. Otherwise something could reach students
that nobody has reviewed. Nobody publishes their own course, and an editor who sends one back has
to say why.

![An editor's list of courses. One waits for review, and another is a draft](../_static/screenshots/courses.webp)

## Where the code is

| In `school/admin.py` | What it shows |
| --- | --- |
| `LevelAdmin` | What the pages of all levels share: the link up, and back to the level above after *Save* |
| `OwnCoursesMixin` | The rule about drafts, for all levels |
| `reopen()` | [A button that asks for more](../guides/actions.md#what-happens-next) than a yes or no |

## Start again

Stop the server, delete `examples/courses/db.sqlite3` and `examples/courses/media`, and run the
commands once more.

The accounts and settings are for your own computer only.
