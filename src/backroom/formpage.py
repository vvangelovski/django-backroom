"""Shape a form and its inlines into the sections the form template shows."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from django.core.exceptions import FieldDoesNotExist, ObjectDoesNotExist
from django.forms import FileField, HiddenInput
from django.forms.formsets import DELETION_FIELD_NAME
from django.utils.html import strip_tags
from django.utils.safestring import mark_safe
from django.utils.text import capfirst

from . import compat, conditions, later, maps, older, packages, pictures
from .copies import SOURCE, CopiedFile
from .display import Value, display_value
from .widgets import check_names, keep_unoffered, replace_widgets


def safe_capfirst(label):
    """``capfirst()`` for a label that may be HTML, which it would escape."""
    return mark_safe(capfirst(label)) if hasattr(label, "__html__") else capfirst(label)  # noqa: S308


def plain(label):
    """The words of a label that may be HTML."""
    return strip_tags(label).strip() if hasattr(label, "__html__") else str(label)


def name_of(obj):
    """``str()`` of an object that may be empty, if its row was deleted meanwhile."""
    if obj is None:
        return ""
    if obj.pk is not None:
        return str(obj)
    try:
        return str(obj)
    except Exception:  # A project's own __str__ can fail in any way.
        return ""


@dataclass
class FormRow:
    """One field: either editable (``bound``) or only shown (``value``)."""

    name: str
    label: Any
    bound: Any = None
    value: Value | None = None
    help_text: Any = ""
    # JSON for the browser: when to show the field, and what to fill it from.
    show_when: str = ""
    prepopulate: str = ""
    hidden: bool = False
    # The browser still has the files that were chosen. See pictures.js.
    is_kept: bool = False

    @property
    def is_required(self):
        return self.bound is not None and self.bound.field.required

    @property
    def has_errors(self):
        return bool(self.bound is not None and self.bound.errors)

    @property
    def target(self):
        """The id to link to from the list of errors."""
        if self.bound.use_fieldset:
            return f"{self.bound.auto_id}_label"
        return self.bound.id_for_label

    @property
    def lost_file(self):
        """
        The name of a file that was sent along with a mistake elsewhere. Browsers
        don't let a page fill in a file box, so it has to be chosen again.
        """
        if self.is_kept:
            return ""
        return self.sent_name

    @property
    def kept_file(self):
        """The same, where our script says that it can put the file back."""
        return self.sent_name if self.is_kept else ""

    @property
    def sent_name(self):
        if self.has_errors or self.bound is None or not self.bound.form.is_bound:
            return ""
        if file := self.sent_file:
            return "" if isinstance(file, CopiedFile) else file.name
        # It still has to be chosen after a second mistake.
        if not isinstance(self.bound.field, FileField):
            return ""
        return self.bound.form.data.get(self.lost_name, "")

    @property
    def lost_name(self):
        return f"{self.bound.html_name}-_lost"

    @property
    def copied_file(self):
        """The name of a file that "Save as new" takes along."""
        file = self.sent_file
        return file.name if isinstance(file, CopiedFile) else ""

    @property
    def copied_from(self):
        return self.sent_file.source

    @property
    def source_name(self):
        return self.bound.form.add_prefix(SOURCE)

    @property
    def sent_file(self):
        if self.bound is None or not self.bound.form.is_bound:
            return None
        return self.bound.form.files.get(self.bound.html_name)


@dataclass
class Fieldset:
    label: Any
    description: Any
    collapsible: bool
    in_tab: bool
    lines: list
    classes: str = ""
    kind: str = "fieldset"

    @property
    def error_count(self):
        """How many of its fields need attention, as FormView.problems() lists them."""
        return sum(
            bool(row.has_errors or row.lost_file) for line in self.lines for row in line
        )

    @property
    def has_errors(self):
        return self.error_count > 0


class RowBuilder:
    """Builds rows for one form, on the main page or in an inline."""

    def __init__(self, view, form, admin, readonly, prepopulated=None, skip=()):
        self.view = view
        self.form = form
        self.admin = admin
        self.readonly = readonly
        self.prepopulated = prepopulated or {}
        self.skip = skip
        check_names(form, view.request)
        keep_unoffered(form, view.request, admin.admin_site)

    def fieldset(self, label, options):
        classes = options.get("classes") or ()
        lines = []
        for names in options["fields"]:
            names = names if isinstance(names, (list, tuple)) else [names]
            line = [self.row(name) for name in names if name not in self.skip]
            line = [row for row in line if not self.is_hidden_input(row)]
            if line:
                lines.append(line)
        return Fieldset(
            label=label,
            description=options.get("description"),
            collapsible="collapse" in classes,
            in_tab="tab" in classes,
            lines=lines,
            # Those that Django has a meaning for are taken care of.
            classes=" ".join(c for c in classes if c not in ("collapse", "tab")),
        )

    @staticmethod
    def is_hidden_input(row):
        return row.bound is not None and row.bound.is_hidden

    def row(self, name):
        if name in self.readonly or name not in self.form.fields:
            row = self.readonly_row(name)
        else:
            bound = self.form[name]
            row = FormRow(name, bound.label, bound=bound, help_text=bound.help_text)
            row.is_kept = "X-Backroom-Keeps-Files" in self.view.request.headers
            row.prepopulate = self.prepopulate_rule(name)
        if rules := conditions.rules_for(self.admin, name):
            watched = conditions.browser_rules(self.form, rules)
            row.show_when = json.dumps(watched) if watched else ""
            row.hidden = not row.has_errors and not conditions.matches(self.form, rules)
        return row

    def prepopulate_rule(self, name):
        sources = self.prepopulated.get(name)
        if not sources:
            return ""
        form_field = self.form.fields[name]
        return json.dumps(
            {
                "from": [self.form.add_prefix(source) for source in sources],
                "max": getattr(form_field, "max_length", None) or 50,
                "unicode": getattr(form_field, "allow_unicode", False),
            }
        )

    def readonly_row(self, name):
        meta = self.form._meta
        label = (getattr(meta, "labels", None) or {}).get(
            name
        ) or compat.label_for_field(name, self.model, self.admin, form=self.form)
        help_text = (getattr(meta, "help_texts", None) or {}).get(
            name
        ) or compat.help_text_for_field(name, self.model)
        return FormRow(
            name if isinstance(name, str) else name.__name__,
            safe_capfirst(label),
            value=self.readonly_value(name),
            help_text=help_text,
        )

    @property
    def model(self):
        return self.form._meta.model

    def readonly_value(self, name):
        form_field = self.form.fields.get(name) if isinstance(name, str) else None
        if form_field is not None and getattr(form_field.widget, "read_only", False):
            # For example the password summary, which must not show the raw hash.
            return Value(form_field.widget.render(name, self.form[name].value()))
        try:
            if isinstance(name, str) and (shown := self.readonly_map(name)):
                return Value(shown)
            value = display_value(name, self.form.instance, self.admin)
            if value.related is not None:
                value.url = self.view.related_url(value.related)
            return value
        except (AttributeError, ValueError, ObjectDoesNotExist):
            return Value(self.admin.get_empty_value_display())

    def readonly_map(self, name):
        try:
            model_field = self.model._meta.get_field(name)
        except FieldDoesNotExist:
            return None
        return maps.render_read_only(
            model_field, getattr(self.form.instance, name, None)
        )


@dataclass
class InlineItem:
    """One related object inside an inline."""

    form: Any
    fieldsets: list
    original: Any = None
    can_delete: bool = False
    change_url: str | None = None
    can_change: bool = False
    site_url: str | None = None
    # In a gallery: the name of the picture's field, and of those that are always shown.
    picture_name: str = ""
    shown_names: tuple = ()
    thumbnail: str = ""

    @property
    def name(self):
        return name_of(self.original)

    @property
    def row_id(self):
        """What the list of errors links to, for mistakes in the row as a whole."""
        return f"{self.form.prefix}-row"

    @property
    def rows(self):
        return [r for section in self.fieldsets for line in section.lines for r in line]

    @property
    def picture(self):
        return next((row for row in self.rows if row.name == self.picture_name), None)

    @property
    def stored_picture(self):
        """The file itself, for someone who may only look at it."""
        stored = getattr(self.original, self.picture_name, None)
        return stored if stored and pictures.address_of(stored) else None

    @property
    def stored_name(self):
        return str(self.stored_picture or "").rpartition("/")[2]

    @property
    def shown_rows(self):
        return [row for row in self.rows if row.name in self.shown_names]

    @property
    def more_rows(self):
        names = (self.picture_name, *self.shown_names)
        return [row for row in self.rows if row.name not in names]

    @property
    def more_has_errors(self):
        return any(row.has_errors or row.lost_file for row in self.more_rows)

    @property
    def deletion_field(self):
        return self.form[DELETION_FIELD_NAME] if self.can_delete else None

    @property
    def hidden_fields(self):
        return [f for f in self.form.hidden_fields() if f.name != DELETION_FIELD_NAME]


@dataclass
class Inline:
    label: Any
    verbose_name: Any
    formset: Any
    is_table: bool
    collapsible: bool
    in_tab: bool
    can_add: bool = False
    can_change: bool = False
    ordering_name: str = ""
    is_gallery: bool = False
    # The field that several files at once go to. See pictures.takes_many().
    files_name: str = ""
    # For one that waits until someone opens it. See later.py.
    frame_id: str = ""
    url: str = ""
    closed_name: str = ""
    opened_name: str = ""
    previous_url: str = ""
    next_url: str = ""
    pages: list = field(default_factory=list)
    items: list = field(default_factory=list)
    blank: InlineItem | None = None
    kind: str = "inline"

    @property
    def page(self):
        return self.formset.page

    @property
    def headers(self):
        item = self.blank or (self.items[0] if self.items else None)
        return item.rows if item else []

    @property
    def error_count(self):
        if not self.formset.is_bound:
            return 0
        return len(self.formset.non_form_errors()) + sum(
            bool(item.form.non_field_errors())
            + sum(fieldset.error_count for fieldset in item.fieldsets)
            for item in self.items
        )

    @property
    def has_errors(self):
        # An error can be on a row that isn't on this page.
        return bool(
            self.error_count
            or (self.formset.is_bound and self.formset.total_error_count())
        )

    @property
    def keeps_all(self):
        """Rows that can be edited here but not removed, which needs a reason."""
        return self.can_change and any(
            item.original and not item.can_delete for item in self.items
        )

    @property
    def shows_removal(self):
        return self.can_add or any(item.can_delete for item in self.items)

    @property
    def max_forms(self):
        return self.formset.max_num


def sent_position(item, ordering):
    """Where the user had put this row before the form came back."""
    is_blank = item.original is None and not item.form.has_changed()
    value = item.form[ordering].value() if ordering in item.form.fields else None
    try:
        return (is_blank, int(value))
    except (TypeError, ValueError):
        return (True, 0)


def build_inline(view, inline, formset, obj, can_edit_parent):
    request = view.request
    classes = inline.classes or ()
    about = {
        "label": safe_capfirst(inline.verbose_name_plural),
        "verbose_name": inline.verbose_name,
        "formset": formset,
        "is_table": "tabular" in str(inline.template),
        "collapsible": "collapse" in classes,
        "in_tab": bool(getattr(inline, "tab", False)) or "tab" in classes,
    }
    if later.is_closed(formset):
        return Inline(
            **about,
            frame_id=later.frame_id(formset.prefix),
            url=later.address(request, formset.prefix),
            closed_name=f"{formset.prefix}-{later.CLOSED}",
        )
    fieldsets = list(inline.get_fieldsets(request, obj))
    readonly = list(inline.get_readonly_fields(request, obj))
    prepopulated = dict(inline.get_prepopulated_fields(request, obj))
    can_add = can_edit_parent and inline.has_add_permission(request, obj)
    can_change = can_edit_parent and inline.has_change_permission(request, obj)
    can_delete = (
        can_edit_parent
        and formset.can_delete
        and inline.has_delete_permission(request, obj)
    )
    if not can_edit_parent:
        formset.extra = formset.max_num = 0

    foreign_key = getattr(formset, "fk", None)
    skip = {foreign_key.name} if foreign_key else set()
    ordering = packages.ordering_field(inline)
    can_sort = bool(ordering and can_change and ordering not in readonly)
    if ordering and not (can_change or can_add) and ordering not in readonly:
        skip.add(ordering)  # Only the place of the row, which it's in already.
    all_names = compat.flatten_fieldsets(fieldsets)
    picture = pictures.picture_field(inline) if pictures.is_gallery(inline) else ""
    is_gallery = picture in all_names

    def make_item(form, original=None):
        conditions.restore_hidden(form)
        replace_widgets(form)
        pictures.prepare(form, inline)
        if can_sort and ordering in form.fields:
            form.fields[ordering].widget = HiddenInput()
        locked = readonly if original is None or can_change else [*readonly, *all_names]
        builder = RowBuilder(view, form, inline, locked, prepopulated, skip)
        item = InlineItem(
            form=form,
            fieldsets=[builder.fieldset(*fieldset) for fieldset in fieldsets],
            original=original,
            can_delete=bool(original and can_delete),
        )
        if is_gallery:
            item.picture_name = picture
            item.shown_names = pictures.shown_names(inline, item, picture)
            item.thumbnail = pictures.thumbnail_of(inline, original) if original else ""
        if original is not None:
            if inline.show_change_link:
                item.change_url = view.framework.change_url(request, original)
                item.can_change = view.framework.may_change(request, original)
            item.site_url = inline.get_view_on_site_url(original)
        return item

    items = [make_item(form, form.instance) for form in formset.initial_forms]
    if can_add:
        items += [make_item(form) for form in formset.extra_forms]
    if can_sort and formset.is_bound:
        items.sort(key=lambda item: sent_position(item, ordering))

    blank = make_item(formset.empty_form) if can_add else None

    def page_url(number):
        query = request.GET.copy()
        query.pop(later.PARAMETER, None)
        query[f"{formset.prefix}-page"] = number
        return f"?{query.urlencode()}"

    page = formset.page
    return Inline(
        previous_url=page_url(page.number - 1) if page and page.has_previous() else "",
        next_url=page_url(page.number + 1) if page and page.has_next() else "",
        pages=[
            {
                "label": number,
                "url": page_url(number) if isinstance(number, int) else "",
                "current": number == page.number,
            }
            for number in older.page_numbers(page.paginator, page.number)
        ]
        if page and page.has_other_pages()
        else [],
        **about,
        frame_id=later.frame_id(formset.prefix),
        opened_name=f"{formset.prefix}-{later.OPENED}",
        can_add=can_add,
        can_change=can_change and inline.can_delete,
        ordering_name=ordering if can_sort else "",
        items=items,
        blank=blank,
        is_gallery=is_gallery,
        files_name=pictures.takes_many(blank.form, picture) if blank else "",
    )


def split_tabs(sections):
    """Sections above the tabs, the tabs, and sections below them, in order."""
    tabs = [section for section in sections if section.in_tab]
    first = sections.index(tabs[0]) if tabs else 0
    above = [section for section in sections[:first] if not section.in_tab]
    below = [section for section in sections[first:] if not section.in_tab]
    return above, tabs, below
