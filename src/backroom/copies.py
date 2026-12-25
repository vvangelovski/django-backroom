"""
"Save as new" for files.

A browser only sends files that were chosen just now, so without this a copy has
none, and nobody is told. The copy gets files of its own: sharing them would lose
them if a project removes files along with their object.
"""

from pathlib import PurePath

from django.core.exceptions import ValidationError
from django.core.files import File
from django.db.models import FileField

from . import compat, later


class CopiedFile(File):
    """Marks a file that nobody has to choose again after an error."""

    # The key of the inline row it was copied from.
    source = None


# Names that row in a form that comes back, where its own key is gone.
SOURCE = "_source"


def original_of(view, object_id):
    """What "Save as new" copies, or None if this user can't see it."""
    if object_id is None:
        return None
    request, model_admin = view.request, view.model_admin
    original = model_admin.get_object(request, compat.unquote(object_id))
    if original is None or not model_admin.has_view_or_change_permission(
        request, original
    ):
        return None
    return original


def add_files(view, object_id):
    """Add the original's files to the request, where there's no new one."""
    request, model_admin = view.request, view.model_admin
    original = original_of(view, object_id)
    if original is None:
        return
    copy_files(request, original)
    for formset_class, inline in model_admin.get_formsets_with_inlines(
        request, original
    ):
        if not any(isinstance(f, FileField) for f in inline.model._meta.fields):
            continue
        prefix = formset_class.get_default_prefix()
        queryset = formset_class(
            instance=original, prefix=prefix, queryset=inline.get_queryset(request)
        ).get_queryset()
        rows = {str(row.pk): row for row in queryset}
        pk = inline.model._meta.pk.name
        for index in range(len(rows)):
            key = request.POST.get(f"{prefix}-{index}-{pk}") or request.POST.get(
                f"{prefix}-{index}-{SOURCE}"
            )
            if key in rows:
                copy_files(request, rows[key], f"{prefix}-{index}-")


def add_rows(view, object_id, saved):
    """
    Copy the rows of an inline that weren't on the page, because it shows some at a
    time or nobody opened it. The form says which ones were, as rows may have come or gone since.
    """
    request, model_admin = view.request, view.model_admin
    original = original_of(view, object_id)
    if original is None:
        return
    for formset_class, inline in model_admin.get_formsets_with_inlines(
        request, original
    ):
        prefix = formset_class.get_default_prefix()
        link = getattr(formset_class, "fk", None)
        is_partial = (
            getattr(inline, "per_page", None)
            or later.sent_closed(request, inline, prefix) is not None
        )
        if (
            not is_partial
            or link is None
            or not inline.has_add_permission(request, saved)
        ):
            continue
        rows = inline.get_queryset(request).filter(**{link.name: original})
        if not rows.ordered:
            rows = rows.order_by("pk")
        shown = shown_keys(request.POST, prefix, inline.model).split(",")
        for row in rows:
            if str(row.pk) not in shown:
                copy_row(row, link, saved)


# Lists those rows in a form that comes back, where their own keys are gone.
SHOWN = "_shown"


def shown_keys(data, prefix, model):
    if keys := data.get(f"{prefix}-{SHOWN}"):
        return keys
    count = data.get(f"{prefix}-INITIAL_FORMS", "")
    names = [
        f"{prefix}-{index}-{model._meta.pk.name}"
        for index in range(min(int(count) if count.isdecimal() else 0, 1000))
    ]
    return ",".join(data[name] for name in names if data.get(name))


def copy_row(row, link, saved):
    related = {
        field.name: list(getattr(row, field.name).all())
        for field in row._meta.many_to_many
        if field.remote_field.through._meta.auto_created
    }
    files = {}
    for field in row._meta.concrete_fields:
        if isinstance(field, FileField) and (stored := getattr(row, field.name)):
            files[field.name] = stored.name, stored.storage
    row.pk = None
    # A model that extends another has a key for each. With one left, saving would take the
    # row away from the original instead.
    for parent in row._meta.get_parent_list():
        setattr(row, parent._meta.pk.attname, None)
    row._state.adding = True
    setattr(row, link.name, saved)
    for name, (path, storage) in files.items():
        try:
            with storage.open(path) as content:
                getattr(row, name).save(PurePath(path).name, File(content), save=False)
        except (OSError, ValidationError):
            continue
    row.save()
    for name, objects in related.items():
        getattr(row, name).set(objects)


def copy_files(request, original, prefix=""):
    for field in original._meta.fields:
        name = f"{prefix}{field.name}"
        if (
            not isinstance(field, FileField)
            or name in request.FILES
            or f"{name}-clear" in request.POST
        ):
            continue
        stored = getattr(original, field.name)
        if not stored:
            continue
        try:
            content = stored.storage.open(stored.name)
        except (OSError, ValidationError):
            continue
        copy = CopiedFile(content, name=PurePath(stored.name).name)
        copy.source = original.pk
        request.FILES[name] = copy
