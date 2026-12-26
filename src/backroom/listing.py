"""Shape Django's ``ChangeList`` into what the list template shows."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs

from django import forms
from django.core.exceptions import FieldDoesNotExist
from django.template.loader import get_template
from django.utils.functional import cached_property
from django.utils.html import format_html_join
from django.utils.http import escape_leading_slashes, urlencode
from django.utils.translation import gettext as _

from . import actions, compat, details, older, packages
from .display import Value, display_value
from .drilldown import date_drilldown
from .filters import FormFilter
from .replacing import replace_widgets

# Dropdowns longer than this get a box to narrow their choices.
LONG_FILTER = 10


def css_name(name, index):
    """What Django's admin calls a column in its classes, "field-<name>"."""
    if callable(name):
        return str(index) if name.__name__ == "<lambda>" else name.__name__
    return name


def names_of_selected(choices):
    """Joined as HTML, because a choice can be. Plain ones are escaped."""
    names = [(c.get("display", ""),) for c in choices if c.get("selected")]
    return format_html_join(", ", "{}", names)


@dataclass
class Header:
    label: Any
    sort_url: str | None = None
    direction: str | None = None
    name: str = ""
    is_number: bool = False
    # The column that links to the object, which stays in sight.
    is_name: bool = False


@dataclass
class Cell:
    value: Value | None = None
    url: str | None = None
    bound: Any = None
    name: str = ""
    is_name: bool = False


@dataclass
class Row:
    obj: Any
    cells: list
    form: Any = None
    # What a pop-up hands back when this row is picked.
    choice: str | None = None
    # For a row that's edited here. See conflicts.py.
    opened: str = ""
    actions: list = field(default_factory=list)
    # Where to get what it shows when it's opened. See details.py.
    details_url: str | None = None
    # What it shows, in short. See live.py.
    mark: str = ""
    # Whether to point out that it changed.
    is_news: bool = False
    # Where it is, in a list that's a tree. See treeview.py.
    tree: Any = None

    @cached_property
    def name(self):
        """Kept, since some projects' ``__str__()`` asks the database."""
        return str(self.obj)


def draws_itself(spec, choices):
    """
    Whether only the filter's own template knows what to do with its choices. Links are
    ours to show, also those that a package put into a dropdown with a script. With only
    "All", there must be something else to choose with, such as a box for text.
    """
    template = getattr(spec, "template", None)
    if not template or template == compat.FieldListFilter.template:
        return False
    return len(choices) < 2 or any(
        "query_string" not in c or "display" not in c for c in choices
    )


@dataclass
class Filter:
    """
    One filter button. ``kind`` picks the panel: choices, several, form, search, or own
    for one that a template of the project's or a package's draws.
    """

    title: Any
    kind: str
    summary: Any
    is_active: bool
    # None for a filter that applies by default, which can only be changed.
    clear_url: str | None
    params: list
    hidden: list
    choices: list
    form: Any = None
    html: str = ""
    search: dict | None = None

    @property
    def in_address(self):
        """For one that takes several, what's chosen, as its form sends it."""
        chosen = [c["value"] for c in self.choices if c.get("selected")]
        return ",".join(chosen)

    @property
    def is_long(self):
        return len(self.choices) > LONG_FILTER


class ListPage:
    tree = None

    def __init__(self, view, changelist, formset=None, only_rows=False):
        self.view = view
        self.model_admin = view.model_admin
        self.changelist = changelist
        self.columns = [
            (index, name)
            for index, name in enumerate(changelist.list_display)
            if name != "action_checkbox"
            and not packages.is_handle(self.model_admin, name)
        ]
        self.headers = self.make_headers()
        self.rows = self.make_rows(formset)
        for index, header in enumerate(self.headers):
            header.is_number = any(
                row.cells[index].value and row.cells[index].value.is_number
                for row in self.rows
            )
        if only_rows:
            return
        made = [self.make_filter(spec) for spec in changelist.filter_specs]
        self.filters = [found for found in made if found.kind != "own" or found.html]
        self.dates = date_drilldown(changelist)

    def set_tree(self, tree):
        self.tree = tree
        tree.dress(self, self.changelist.queryset)

    @property
    def is_tree(self):
        return bool(self.tree) and not self.tree.is_flat

    @property
    def total(self):
        """How many the list has. ``None`` if nobody counted."""
        cl = self.changelist
        return cl.full_result_count if self.is_tree else cl.result_count

    # Search and state

    @property
    def is_narrowed(self):
        cl = self.changelist
        return bool(
            cl.query
            or any(f.clear_url for f in self.filters)
            or (self.dates and self.dates["trail"])
        )

    @property
    def hides_objects(self):
        """There's something to list, but nothing that's shown."""
        return bool(
            self.is_narrowed
            or any(f.is_active for f in self.filters)
            or self.changelist.full_result_count
        )

    @property
    def reset_url(self):
        """The full list, in the same order."""
        order = self.changelist.params.get(compat.ORDER_VAR)
        # Any order of its own would leave a tree flat.
        return self.address(
            {compat.ORDER_VAR: order} if order and not self.tree else {}
        )

    def address(self, keep):
        cl = self.changelist
        if cl.is_popup:
            keep[compat.POPUP_VAR] = 1
            if cl.to_field:
                keep[compat.TO_FIELD_VAR] = cl.to_field
        if keep:
            return f"?{urlencode(keep)}"
        return escape_leading_slashes(self.view.request.path)

    @property
    def tree_url(self):
        """From a list that was only sorted."""
        return self.address({})

    def hidden_inputs(self, *without):
        """Current parameters for a GET form to repeat, except its own."""
        return [
            (name, value)
            for name, values in self.changelist.filter_params.items()
            if name not in without
            for value in values
        ]

    @property
    def search_hidden(self):
        return self.hidden_inputs(compat.SEARCH_VAR)

    @property
    def facets_url(self):
        cl = self.changelist
        if not (cl.is_facets_optional and self.filters):
            return None
        return cl.remove_facet_link if cl.add_facets else cl.add_facet_link

    # Table

    @cached_property
    def link_names(self):
        links = self.changelist.list_display_links or ()
        if self.changelist.is_popup and not links:
            links = [self.columns[0][1]]
        return list(links)

    @cached_property
    def name_column(self):
        columns = [index for index, name in self.columns if name in self.link_names]
        # Any further on, and it would cover the ones before it.
        return columns[0] if columns and columns[0] == self.columns[0][0] else None

    def make_headers(self):
        cl = self.changelist
        sorted_by = cl.get_ordering_field_columns()
        headers = []
        for index, name in self.columns:
            label = compat.label_for_field(name, cl.model, self.model_admin)
            header = Header(
                label, name=css_name(name, index), is_name=index == self.name_column
            )
            if self.can_sort(name):
                header.direction = sorted_by.get(index)
                prefix = "-" if header.direction == "asc" else ""
                header.sort_url = cl.get_query_string(
                    {compat.ORDER_VAR: f"{prefix}{index}"}
                )
            headers.append(header)
        return headers

    def can_sort(self, name):
        cl = self.changelist
        if cl.sortable_by is not None and name not in cl.sortable_by:
            return False
        if "__" not in str(name):
            _label, method = compat.label_for_field(
                name, cl.model, self.model_admin, return_attr=True
            )
            # It could share its name with a relation from another model.
            if method and not getattr(method, "admin_order_field", None):
                return False
        try:
            return bool(cl.get_ordering_field(name))
        except (AttributeError, FieldDoesNotExist):
            return False

    def make_rows(self, formset):
        links = self.link_names
        if formset is None:
            return [
                self.make_row(obj, None, links) for obj in self.changelist.result_list
            ]
        return [self.make_row(form.instance, form, links) for form in formset.forms]

    @property
    def has_actions(self):
        if self.is_tree:
            return self.tree.has_buttons
        return any(row.actions for row in self.rows)

    def make_row(self, obj, form, links):
        url = self.view.with_list_state(self.view.url("change", compat.quote(obj.pk)))
        cells = []
        for index, name in self.columns:
            css = css_name(name, index)
            if form is not None and name in form.fields and name not in links:
                cells.append(Cell(bound=form[name], name=css))
                continue
            is_link = name in links
            # django-mptt's indents, as we do.
            shown = "__str__" if packages.is_indented(self.model_admin, name) else name
            value = display_value(shown, obj, self.model_admin, avoid_link=is_link)
            cells.append(
                Cell(
                    value,
                    url if is_link else None,
                    name=css,
                    is_name=index == self.name_column,
                )
            )
        choice = None
        if self.changelist.is_popup:
            attr = self.changelist.to_field or obj._meta.pk.attname
            choice = str(obj.serializable_value(attr))
        buttons = []
        if not self.changelist.is_popup:
            buttons = actions.buttons(self.view, "row", obj)
        opened = getattr(form, "opened", None) if form is not None else None
        details_url = None
        if not self.changelist.is_popup and details.are_offered(self.model_admin):
            key = compat.quote(obj.pk)
            details_url = self.view.with_list_state(self.view.url("row_details", key))
        return Row(
            obj,
            cells,
            form,
            choice,
            json.dumps(opened) if opened else "",
            buttons,
            details_url,
        )

    # Filters

    def make_filter(self, spec):
        cl = self.changelist
        params = spec.expected_parameters()
        is_active = any(any(cl.filter_params.get(name) or ()) for name in params)
        form = getattr(spec, "form", None)
        choices, search, html = [], None, ""
        if isinstance(spec, FormFilter):
            kind, summary = "form", spec.summary() if spec.values else ""
        elif isinstance(form, forms.BaseForm):
            # From a package, such as django-admin-rangefilter.
            kind, form = "form", self.prepare_form(form)
            used = [text for n in params for text in cl.filter_params.get(n) or ()]
            summary = ", ".join(str(text) for text in used if text)
            choices = [choice for choice in spec.choices(cl) if "display" in choice]
        else:
            choices = [self.name_empty(choice) for choice in spec.choices(cl)]
            if isinstance(spec, compat.DateFieldListFilter):
                choices = [self.keep_date(spec, choice) for choice in choices]
            kind = "choices"
            if getattr(spec, "is_multiple", False):
                kind = "several"
                choices = [choice for choice in choices if "value" in choice]
            summary = names_of_selected(choices)
            if searched := packages.searched_field(spec, cl, self.view.request):
                kind = "search"
                search, chosen = searched
                summary, choices = names_of_selected(chosen), choices + chosen
            elif draws_itself(spec, choices):
                kind = "own"
                context = {"title": spec.title, "choices": choices, "spec": spec}
                html = get_template(spec.template).render(context)
                html = html if html.strip() else ""
                typed = [cl.filter_params.get(name) for name in params]
                summary = summary or ", ".join(
                    str(compat.last_value(value)) for value in typed if value
                )
            elif getattr(spec, "searches", False):
                kind = "search"
                opts = spec.field.model._meta
                search = {
                    "name": spec.lookup_kwarg,
                    "app_label": opts.app_label,
                    "model_name": opts.model_name,
                    "field_name": spec.field.name,
                }
        clear_url = cl.get_query_string(dict.fromkeys(params)) if is_active else None
        if not is_active and isinstance(spec, compat.SimpleListFilter):
            # One that picks a choice by itself narrows the list without a
            # parameter to show for it.
            # Its first choice is usually "All", which says nothing.
            has_own = compat.is_overridden(type(spec), "choices")
            # And one with a template of its own needn't have choices at all.
            has_own = has_own and kind != "own"
            first = [c for c in choices[:1] if has_own and c.get("display") != _("All")]
            is_active = any(c.get("selected") for c in [*first, *choices[1:]])
            if is_active:
                summary = names_of_selected(choices)
        return Filter(
            title=spec.title,
            kind=kind,
            summary=summary if is_active else "",
            is_active=is_active,
            clear_url=clear_url,
            params=params,
            hidden=self.hidden_inputs(*params),
            choices=choices,
            form=form,
            search=search,
            html=html,
        )

    def prepare_form(self, form):
        """Our widgets, and a label where there was only a hint inside the box."""
        for part in form.fields.values():
            hint = part.widget.attrs.pop("placeholder", "")
            part.label = part.label or hint
        replace_widgets(form, self.model_admin, subclasses=True)
        return form

    def name_empty(self, choice):
        """Django lists "nothing chosen" as a bare dash."""
        display = str(choice.get("display", ""))
        empty = str(self.model_admin.get_empty_value_display())
        if display == empty or display.startswith(f"{empty} ("):
            choice = {**choice, "display": _("None") + display[len(empty) :]}
        return choice

    def keep_date(self, spec, choice):
        """
        Date filters drop the month picked in the date links for the same field,
        although their counts assume it still applies. Keep it.
        """
        names = [f"{spec.field_path}__{part}" for part in ("year", "month", "day")]
        params = self.changelist.filter_params
        kept = {n: params[n] for n in names if params.get(n)}
        if not kept:
            return choice
        query = choice["query_string"]
        joined = urlencode(kept, doseq=True)
        separator = "&" if len(query) > 1 else ""
        wanted = parse_qs(query.lstrip("?"))
        return {
            **choice,
            "query_string": f"{query}{separator}{joined}",
            "selected": all(
                params.get(name) == wanted.get(name)
                for name in spec.expected_parameters()
            ),
        }

    @property
    def filter_errors(self):
        return [
            (f.title, field.label, field.errors)
            for f in self.filters
            if f.form is not None
            for field in f.form
            if field.errors
        ]

    # Pages

    @property
    def selects_across(self):
        """Whether actions may be offered for every page at once."""
        return self.model_admin.actions_selection_counter

    @property
    def pages(self):
        cl = self.changelist
        if not cl.multi_page or (cl.show_all and cl.can_show_all):
            return []
        return [
            {
                "label": number,
                "url": cl.get_query_string({compat.PAGE_VAR: number})
                if isinstance(number, int)
                else None,
                "current": number == cl.page_num,
            }
            for number in older.page_numbers(cl.paginator, cl.page_num)
        ]

    def page_url(self, step):
        cl = self.changelist
        number = cl.page_num + step
        if self.pages and 1 <= number <= cl.paginator.num_pages:
            return cl.get_query_string({compat.PAGE_VAR: number})
        return None

    @property
    def previous_url(self):
        return self.page_url(-1)

    @property
    def next_url(self):
        return self.page_url(1)

    @property
    def show_all_url(self):
        cl = self.changelist
        if self.pages and cl.can_show_all:
            return cl.get_query_string({compat.ALL_VAR: 1})
        return None
