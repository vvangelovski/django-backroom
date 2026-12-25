from django.db import transaction

from .models import Course


@transaction.atomic
def copy_course(course):
    """A draft with the same sections, lessons, questions and answers. No students."""
    sections = list(course.sections.prefetch_related("lessons__questions__choices"))
    new = Course.objects.get(pk=course.pk)
    new.pk, new.status, new.sent, new.remarks = None, Course.Status.DRAFT, None, ""
    new.title = f"{course.title[:110]} (copy)"
    number = 2
    while Course.objects.filter(slug=f"{course.slug[:110]}-{number}").exists():
        number += 1
    new.slug = f"{course.slug[:110]}-{number}"
    new.save()
    for section in sections:
        lessons = list(section.lessons.all())
        save_below(section, course=new)
        for lesson in lessons:
            questions = list(lesson.questions.all())
            save_below(lesson, section=section)
            for question in questions:
                choices = list(question.choices.all())
                save_below(question, lesson=lesson)
                for choice in choices:
                    save_below(choice, question=question)
    return new


def save_below(obj, **parent):
    obj.pk = None
    obj._state.adding = True
    for name, value in parent.items():
        setattr(obj, name, value)
    obj.save()
