"""
The only module that may import from ``django.contrib.admin``.

Everything else goes through these functions, so when a Django release changes
the admin, this is the one file to update. ``tests/test_isolation.py`` enforces
the rule.
"""

import copy
import inspect
import json
import types
from datetime import datetime
from datetime import timezone as datetime_timezone
from pathlib import Path

import django
from django import forms
from django.apps import apps
from django.conf import settings
from django.contrib.admin import widgets as admin_widgets
from django.contrib.admin.filters import (
    DateFieldListFilter,
    FieldListFilter,
    RelatedFieldListFilter,
    RelatedOnlyFieldListFilter,
    SimpleListFilter,
)
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.contrib.admin.options import IS_POPUP_VAR as POPUP_VAR
from django.contrib.admin.options import (
    TO_FIELD_VAR,
    DisallowedModelAdminToField,
    IncorrectLookupParameters,
    ModelAdmin,
    get_content_type_for_model,
)
from django.contrib.admin.sites import AdminSite, all_sites
from django.contrib.admin.utils import display_for_field as admin_display_for_field
from django.contrib.admin.utils import (
    display_for_value,
    flatten_fieldsets,
    get_fields_from_path,
    help_text_for_field,
    label_for_field,
    lookup_field,
    quote,
    unquote,
)
from django.contrib.admin.views.main import (
    ALL_VAR,
    ERROR_FLAG,
    ORDER_VAR,
    PAGE_VAR,
    SEARCH_VAR,
)
from django.core.paginator import Paginator
from django.db import router
from django.db.models import FileField, URLField
from django.template import TemplateDoesNotExist, TemplateSyntaxError
from django.template.loader import get_template
from django.urls import URLResolver, reverse
from django.utils import timezone
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy as _lazy

from . import guards, packages

try:
    # New in Django 5.0.
    from django.contrib.admin.options import IS_FACETS_VAR as FACETS_VAR
except ImportError:
    FACETS_VAR = "_facets"

try:
    # New in Django 6.1.
    from django.contrib.admin.options import SOURCE_MODEL_VAR
except ImportError:
    SOURCE_MODEL_VAR = "_source_model"

if "avoid_link" in inspect.signature(admin_display_for_field).parameters:
    display_for_field = admin_display_for_field
else:
    # New in Django 5.2.
    def display_for_field(value, field, empty_value_display, avoid_link=False):
        if avoid_link and value and isinstance(field, (FileField, URLField)):
            return display_for_value(value, empty_value_display)
        return admin_display_for_field(value, field, empty_value_display)


__all__ = [
    "ACTION_CHECKBOX_NAME",
    "ALL_VAR",
    "CUSTOM_PAGES",
    "ERROR_FLAG",
    "FACETS_VAR",
    "ORDER_VAR",
    "PAGE_VAR",
    "POPUP_VAR",
    "SEARCH_VAR",
    "SOURCE_MODEL_VAR",
    "TO_FIELD_VAR",
    "AdminAuthenticationForm",
    "DateFieldListFilter",
    "DisallowedModelAdminToField",
    "FieldListFilter",
    "IncorrectLookupParameters",
    "ModelAdmin",
    "RelatedFieldListFilter",
    "SimpleListFilter",
    "action_form",
    "add_view_allowed",
    "admin_widgets",
    "app_list",
    "clone_site",
    "complete_list",
    "copy_of",
    "count_log_entries",
    "custom_site_urls",
    "display_for_field",
    "display_for_value",
    "django_page_reasons",
    "flatten_fieldsets",
    "formset_kwargs",
    "get_fields_from_path",
    "help_text_for_field",
    "history",
    "ignored_overrides",
    "ignored_templates",
    "inlines_of",
    "is_djangos_page",
    "is_overridden",
    "is_page_name",
    "is_registered",
    "label_for_field",
    "last_log_key",
    "last_value",
    "limits_as_params",
    "log_admin",
    "log_deletion",
    "log_message",
    "login_form_class",
    "lookup_field",
    "lookup_label",
    "model_admins",
    "model_urls",
    "newest_change",
    "open_list",
    "own_methods",
    "own_paginator",
    "page_addresses",
    "password_form_class",
    "protected_objects",
    "quiet_changelist",
    "quote",
    "recent_changes",
    "registered_sites",
    "searchable_admin",
    "template_names",
    "third_party_media",
    "unquote",
    "was_changed_after",
]


class ModelPages(ModelAdmin):
    """
    Goes between a project's ``ModelAdmin`` class and Django's own, so that
    ``super().change_view()`` in an overridden view leads to our page and
    whatever the project does around it still happens.

    ``add_view()`` and ``change_view()`` both end up in ``changeform_view()``.
    ``super()`` here is Django's own page, for what ours can't do. See
    ``django_page_reasons()``.
    """

    def get_list_links(self, request):
        """
        ``(label, address)`` pairs to show above the list. A dictionary of HTML
        attributes can follow.
        """
        return []

    def get_object_links(self, request, obj):
        """The same, to show above an object's form."""
        return []

    def get_lookup_label(self, obj):
        """What a lookup in another model's form calls this object."""
        return str(obj)

    def get_object_buttons(self, request, obj):
        """
        ``(name, label)`` pairs for more buttons that save the form. The name is in
        ``request.POST`` when ``response_change()`` is called.
        """
        return []

    def get_add_buttons(self, request):
        """The same for the page to add an object, and for ``response_add()``."""
        return []

    def get_page_labels(self, request, obj=None):
        """
        What the list and the form call things, for one user or object. ``None`` leaves
        something out. See ``conf.PAGE_LABELS``.
        """
        return getattr(self, "page_labels", None) or {}

    if django.VERSION < (4, 1):

        def get_view_on_site_url(self, obj=None):
            # Django forgot which of two admins this is, and led to the other one.
            if obj and self.view_on_site is True and hasattr(obj, "get_absolute_url"):
                content_type = get_content_type_for_model(obj).pk
                return reverse(
                    "admin:view_on_site",
                    kwargs={"content_type_id": content_type, "object_id": obj.pk},
                    current_app=self.admin_site.name,
                )
            return super().get_view_on_site_url(obj)

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        guards.reached(request)
        if uses_django_page(self, "form", request):
            return super().changeform_view(request, object_id, form_url, extra_context)
        args = [] if object_id is None else [object_id]
        return self.admin_site.backroom.page(
            "form", self, request, *args, extra_context=extra_context
        )

    def get_search_results(self, request, queryset, search_term):
        """
        People type what they see. For a model called "order", "Order 41" also
        finds what "41" does, if nothing has that text in it.
        """
        found = super().get_search_results(request, queryset, search_term)
        name, term = str(self.opts.verbose_name).lower(), search_term.strip()
        rest = term[len(name) :].strip(" #:")
        if not term.lower().startswith(f"{name} ") or not rest or found[0].exists():
            return found
        return super().get_search_results(request, queryset, rest)

    def get_deleted_objects(self, objs, request):
        # A project's own method came before this one, with what Django would give it.
        objs = packages.with_descendants(self, objs)
        return super().get_deleted_objects(objs, request)

    def changelist_view(self, request, extra_context=None):
        guards.reached(request)
        if uses_django_page(self, "list", request):
            return super().changelist_view(request, extra_context)
        return self.admin_site.backroom.page(
            "list", self, request, extra_context=extra_context
        )

    def delete_view(self, request, object_id, extra_context=None):
        if uses_django_page(self, "delete", request):
            return super().delete_view(request, object_id, extra_context)
        return self.admin_site.backroom.page(
            "delete", self, request, object_id, extra_context=extra_context
        )

    def history_view(self, request, object_id, extra_context=None):
        if uses_django_page(self, "history", request):
            return super().history_view(request, object_id, extra_context)
        return self.admin_site.backroom.page(
            "history", self, request, object_id, extra_context=extra_context
        )


class SitePages(AdminSite):
    """The same for a project's ``AdminSite`` class."""

    def each_context(self, request):
        # For pages of a project or package that extend ours. See fill_page().
        return {
            "backroom_page": (self.backroom, {}),
            **super().each_context(request),
        }

    def index(self, request, extra_context=None):
        if has_template(self, "index_template"):
            return super().index(request, extra_context)
        return self.backroom.index(request, extra_context)

    def app_index(self, request, app_label, extra_context=None):
        if has_template(self, "app_index_template"):
            return super().app_index(request, app_label, extra_context)
        return self.backroom.app_index(request, app_label, extra_context)

    def login(self, request, extra_context=None):
        if is_patched("login") or has_template(self, "login_template"):
            return super().login(request, extra_context)
        return self.backroom.login(request, extra_context)

    def logout(self, request, extra_context=None):
        if is_patched("logout"):
            return super().logout(request, extra_context)
        return self.backroom.logout(request)

    def password_change(self, request, extra_context=None):
        if is_patched("password_change") or has_template(
            self, "password_change_template"
        ):
            return super().password_change(request, extra_context)
        return self.backroom.password_change(request, extra_context)

    def autocomplete_view(self, request):
        return self.backroom.autocomplete(request)


SITE_TEMPLATES = [
    "index_template",
    "app_index_template",
    "login_template",
    "password_change_template",
]

# What decides how one of Django's pages looks, beyond what ours can follow: an
# attribute that names a template, methods, and templates for one app or model.
CUSTOM_PAGES = {
    "list": (
        [
            "change_list_template",
            "import_export_change_list_template",
        ],
        [
            "change_list",
            "change_list_object_tools",
            "change_list_results",
            "actions",
            "date_hierarchy",
            "pagination",
            "search_form",
        ],
    ),
    "form": (
        [
            "change_form_template",
            "add_form_template",
            "render_change_form",
            "_create_formsets",
            "get_inline_formsets",
        ],
        ["change_form", "change_form_object_tools", "submit_line"],
    ),
    "delete": (
        ["delete_confirmation_template", "render_delete_form"],
        ["delete_confirmation"],
    ),
    "history": (["object_history_template"], ["object_history"]),
}


def is_patched(name):
    """
    Whether a package has put a method of its own on Django's ``AdminSite``, such as
    django-two-factor-auth for a second step. Skipping it would let people in without.
    """
    method = getattr(AdminSite, name)
    while method is not None:
        # Not __module__, which a decorator copies from what it wraps.
        module = getattr(method, "__globals__", {}).get("__name__", "")
        if not module.startswith("django."):
            return True
        method = getattr(method, "__wrapped__", None)
    return False


def has_template(instance, name):
    """Whether a project or package chose this template, on a class or on the site itself."""
    return bool(getattr(instance, name, None)) and (
        name in vars(instance) or is_overridden(type(instance), name)
    )


def django_page_reasons(model_admin, page):
    """
    What a project customised that only Django's own version of a page can show.
    Ours would leave it out without a word: buttons, totals, or a dashboard in
    place of the list. So people get Django's page until it's been moved over.
    """
    names, templates = CUSTOM_PAGES[page]
    found = [
        name
        for name in names
        if getattr(model_admin, name, None) and is_overridden(type(model_admin), name)
    ]
    for_model, for_app, _ours = template_names("", model_admin.opts)
    folders = [for_app, for_model]
    # A project that wrote one of our templates has moved over what its template for
    # Django's page had. One for the app says nothing about a single model's.
    if exists(f"{for_model}{page}.html"):
        folders = []
        found = [name for name in found if not name.endswith("_template")]
    elif exists(f"{for_app}{page}.html"):
        folders = [for_model]
    paths = [
        f"{folder.replace('backroom', 'admin', 1)}{name}.html"
        for folder in folders
        for name in templates
    ]
    replaced = packages.TEMPLATES_WE_REPLACE
    paths = [path for path in paths if path not in replaced]
    if page == "form":
        found += pages_of_their_own(type(model_admin))
    if page == "list":
        found += packages.tree_reasons(model_admin)
    return found + replaced_templates(paths)


def template_names(name, opts):
    """Where a project can put its own version of a page, the closest first."""
    return [
        f"backroom/{opts.app_label}/{opts.model_name}/{name}",
        f"backroom/{opts.app_label}/{name}",
        f"backroom/{name}",
    ]


def exists(name):
    try:
        get_template(name)
    except TemplateDoesNotExist:
        return False
    except TemplateSyntaxError:
        pass  # It's there. The page itself will say what's wrong.
    return True


def pages_of_their_own(cls):
    """
    Views that build Django's form page themselves instead of calling ``super()``, as
    django-nested-inline's do. Ours never gets to see the request.
    """
    found = []
    for name in ["add_view", "change_view", "changeform_view"]:
        if is_overridden(cls, name):
            code = getattr(inspect.unwrap(getattr(cls, name)), "__code__", None)
            names = code.co_names if code else ()
            if "render_change_form" in names and "super" not in names:
                found.append(f"{name}()")
    return found


def is_djangos_page(page, chosen, reasons, is_popup=False):
    """
    The rule for who draws a page. ``chosen`` is the ``django_pages`` of its ``ModelAdmin``,
    and ``reasons`` is called only if those of ``django_page_reasons()`` matter.
    """
    if is_popup:
        # Django's pop-ups are windows, which don't fit well in ours. A form is asked for
        # by name if ours would lose something, and that goes for a pop-up too.
        return page == "form" and chosen is not None and page in chosen
    if chosen is not None:
        return page in chosen
    return bool(reasons())


def uses_django_page(model_admin, page, request):
    is_popup = POPUP_VAR in request.GET or POPUP_VAR in request.POST
    return is_left_to_django(model_admin, page, is_popup)


def is_left_to_django(model_admin, page, is_popup=False):
    def reasons():
        if settings.DEBUG:
            # Someone may be writing the template that moves the page over.
            return django_page_reasons(model_admin, page)
        known = model_admin.__dict__.setdefault("_backroom_reasons", {})
        if page not in known:
            known[page] = django_page_reasons(model_admin, page)
        return known[page]

    chosen = getattr(model_admin, "django_pages", None)
    return is_djangos_page(page, chosen, reasons, is_popup)


def copy_with_pages(instance, pages):
    """A copy that has our pages, just before Django's in line."""
    cls = type(instance)
    base = pages.__bases__[0]
    extras, kept = packages.pages_for(cls)
    bases = (*extras, pages) if cls is base else (*extras, cls, pages)
    names = {
        **kept,
        "__module__": cls.__module__,
        "__qualname__": cls.__qualname__,
    }
    cls = types.new_class(
        cls.__name__, bases, exec_body=lambda namespace: namespace.update(names)
    )
    # Python doesn't let every instance change its class, such as one whose first base
    # is typing.Generic.
    clone = object.__new__(cls)
    vars(clone).update(vars(instance))
    return clone


def is_overridden(cls, name):
    """
    Whether a project defines this attribute, rather than Django, us, or a package
    that we have pages for.
    """
    owner = packages.owner_of(cls, name)
    if owner is None or packages.is_theirs(cls, name):
        return False
    return not owner.__module__.startswith(("django.", "backroom."))


def bind_methods(clone, model_admin):
    """
    Have the copy's own methods work on the copy. Some classes add methods to the instance
    in ``__init__()``, as django-admin-sortable2 does for the column with the handles.
    """
    for name, value in vars(model_admin).items():
        setattr(clone, name, bound_to(clone, value, model_admin))


def clone_site(site, name, backroom):
    """
    Copy ``site`` and its ``ModelAdmin`` instances under another URL name.

    ``ModelAdmin`` methods such as ``response_change()`` build URLs from
    ``self.admin_site.name``. Copies let those methods point at our pages
    without altering the site the project registered with.
    """
    registry = site._registry  # Also resolves the lazy default site before copying.
    clone = copy_with_pages(copy.copy(site), SitePages)
    clone.name = name
    clone.backroom = backroom
    # Django's default site is a proxy.
    clone.copied_from = getattr(site, "_wrapped", site)
    clone._registry = {}
    clone.followed = []
    for model, model_admin in registry.items():
        original, model_admin = model_admin, copy_with_pages(model_admin, ModelPages)
        bind_methods(model_admin, original)
        model_admin.admin_site = clone
        # The delete action renders this template through Django's own code.
        if not has_template(model_admin, "delete_selected_confirmation_template"):
            model_admin.delete_selected_confirmation_template = template_names(
                "delete_selected.html", model_admin.opts
            )
        model_admin.popup_response_template = "backroom/popup_response.html"
        if hasattr(model_admin, "change_user_password_template"):
            model_admin.change_user_password_template = "backroom/password.html"  # noqa: S105
            if not hasattr(model_admin, "conditional_fields"):
                # What Django's own script does on the page for adding a user. A
                # form may lack that field, which counts as empty. The form itself
                # ignores passwords that aren't wanted, so nothing is left out.
                model_admin.conditions_in_browser_only = True
                needs_password = {"usable_password": ["true", ""]}
                model_admin.conditional_fields = {
                    "password1": needs_password,
                    "password2": needs_password,
                }
        clone._registry[model] = model_admin
        clone.followed.append(Followed(registry[model], model_admin))
    add_log(clone)
    # What's set on the default site lands on the real one.
    clone.followed.append(Followed(clone.copied_from, clone))
    return clone


def copy_of(site, admin):
    """
    A widget in a form of the project's own names the site that they registered with. Its
    links belong to the copy that ``admin`` is on: the other one can have an address too.
    """
    clone = getattr(admin, "admin_site", None)
    original = getattr(clone, "copied_from", None)
    same = original is not None and getattr(site, "_wrapped", site) is original
    return clone if same else site


class Followed:
    """
    Something of the project's and our copy of it. What the project sets on it after
    ``site_urls()`` counts too, as in Django's admin: such as ``site.has_permission``,
    which would otherwise let people in.
    """

    def __init__(self, original, clone):
        self.original, self.clone = original, clone
        self.seen = dict(vars(original))
        self.ours = {
            name
            for name, value in vars(clone).items()
            if value is not self.seen.get(name)
            and not isinstance(self.seen.get(name), types.MethodType)
        }

    def catch_up(self):
        if vars(self.original) == self.seen:
            return
        now = dict(vars(self.original))
        for name in {*now, *self.seen} - self.ours:
            if isinstance(self.clone, ModelAdmin) and not hasattr(
                type(self.clone), name
            ):
                continue  # Not an option. Some keep the request there while they work.
            if name not in now:
                vars(self.clone).pop(name, None)
            elif name not in self.seen or now[name] is not self.seen[name]:
                setattr(
                    self.clone, name, bound_to(self.clone, now[name], self.original)
                )
        self.seen = now


def bound_to(clone, value, original):
    """A method that was added to the original works on the copy instead."""
    if isinstance(value, types.MethodType) and value.__self__ is original:
        return types.MethodType(value.__func__, clone)
    return value


def log_admin(site):
    from django.contrib.admin.models import LogEntry

    return site._registry.get(LogEntry) or site.backroom_log


def add_log(site):
    """
    A list of everyone's changes, for those with the permission to view log entries.
    Deleted objects have no history page left, so this is where to look for them.
    """
    from django.contrib.admin.models import LogEntry

    from .filters import DateRangeFilter, TextFilter

    class LogEntryAdmin(ModelPages):
        list_display = ["action_time", "user", "action_flag", "content_type", "what"]
        list_display += ["message"]
        list_filter = [
            ("user", RelatedOnlyFieldListFilter),
            "action_flag",
            ("content_type", RelatedOnlyFieldListFilter),
            ("action_time", DateRangeFilter),
            ("object_repr", TextFilter),
        ]
        list_select_related = ["user", "content_type"]
        show_full_result_count = False
        actions = None
        fields = ["action_time", "user", "action_flag", "content_type", "what"]
        fields += ["object_id", "message"]

        def what(self, entry):
            return entry.object_repr

        what.short_description = _lazy("object")
        what.admin_order_field = "object_repr"

        def message(self, entry):
            return entry.get_change_message()

        message.short_description = _lazy("change message")

        def has_add_permission(self, request):
            return False

        def has_change_permission(self, request, obj=None):
            return False

        def has_delete_permission(self, request, obj=None):
            return False

    # Not among the registered ones: Django would ask for the permission to delete log
    # entries from anyone who deletes a user.
    site.backroom_log = LogEntryAdmin(LogEntry, site)


def model_admins(site):
    return site._registry.items()


def action_form(model_admin, request):
    """The form that picks a bulk action, or None if the user has none."""
    if not model_admin.get_actions(request):
        return None
    form = model_admin.action_form(auto_id="bulk-%s")
    form.fields["action"].choices = model_admin.get_action_choices(request)
    return form


def searchable_admin(site, model, request):
    """The ``ModelAdmin`` for ``model`` if it can be searched, or None."""
    model_admin = site._registry.get(model)
    if model_admin is None or not model_admin.get_search_fields(request):
        return None
    return model_admin


def lookup_label(site, obj):
    model_admin = site._registry.get(type(obj))
    # The site of Django's own admin has no such method.
    if hasattr(model_admin, "get_lookup_label"):
        return str(model_admin.get_lookup_label(obj))
    return str(obj)


def own_paginator(model_admin):
    """Whether a project counts or divides long lists in a way of its own."""
    return model_admin.paginator is not Paginator or is_overridden(
        type(model_admin), "get_paginator"
    )


def login_form_class(site):
    return site.login_form or AdminAuthenticationForm


def path_of(asset):
    # Django 6.1 and django-hijack wrap paths in objects whose str() is a tag. Django's
    # ``path`` is the finished address, which hashed files only have after collectstatic.
    path = getattr(asset, "_path", None)
    return str(getattr(asset, "path", asset) if path is None else path)


# Our pages do what the scripts of these packages do.
REPLACED_MEDIA = (
    "import_export/",
    "adminsortable2/",
    "hijack/",
    "django-admin-autocomplete-filter/",
)


def is_djangos_file(path):
    """
    A project can have files of its own under ``admin/``. Django's have had ".min"
    beside them in some versions, and packages still ask for those.
    """
    if not path.startswith("admin/"):
        return False
    folder = Path(admin_widgets.__file__).parent / "static"
    return (folder / path.replace(".min.", ".")).exists() or (folder / path).exists()


def is_kept(asset):
    path = path_of(asset)
    return (
        not path.startswith(REPLACED_MEDIA)
        and not is_djangos_file(path)
        and path not in packages.scripts_we_replace()
    )


def third_party_media(media):
    """
    The project's own scripts and styles as HTML, without those of Django's admin,
    and whether they need the page to be loaded in full.
    """
    kept = forms.Media(
        css={
            medium: [path for path in paths if is_kept(path)]
            for medium, paths in media._css.items()
        },
        js=[path for path in media._js if is_kept(path)],
    )
    # A script not written for Turbo expects a page load of its own.
    needs_load = any(
        not path_of(asset).startswith("backroom/")
        and "data-turbo" not in getattr(asset, "attributes", {})
        for asset in kept._js
    )
    # Lets Turbo unload one page's stylesheets when it moves to the next.
    styles = "\n".join(kept.render_css()).replace(
        "<link ", '<link data-turbo-track="dynamic" '
    )
    html = mark_safe("\n".join([styles, *kept.render_js()]))  # noqa: S308
    return html, needs_load


def password_form_class(site):
    from django.contrib.admin.forms import AdminPasswordChangeForm

    return getattr(site, "password_change_form", None) or AdminPasswordChangeForm


def add_view_allowed(model_admin, request):
    """
    ``has_add_permission()``, plus a rule Django keeps inside ``UserAdmin``'s
    add view: creating users needs the change permission too. Otherwise someone
    who may only add users could create a superuser and log in as them.
    """
    from django.contrib.auth.admin import UserAdmin

    if isinstance(model_admin, UserAdmin) and not model_admin.has_change_permission(
        request
    ):
        return False
    return model_admin.has_add_permission(request)


def admin_for(site, model):
    """The ``ModelAdmin`` registered for this model, if there is one."""
    return site._registry.get(model)


def add_intro(model_admin):
    """What Django says above the form for a new user."""
    from django.contrib.auth.admin import UserAdmin

    if not isinstance(model_admin, UserAdmin):
        return ""
    return _("After you’ve created a user, you’ll be able to edit more user options.")


def history(model, object_id):
    from django.contrib.admin.models import LogEntry
    from django.contrib.contenttypes.models import ContentType

    return (
        LogEntry.objects.filter(
            object_id=object_id,
            content_type=ContentType.objects.get_for_model(
                model, for_concrete_model=False
            ),
        )
        .select_related("user")
        .order_by("-action_time")
    )


def was_changed_after(obj, moment):
    """Whether the change log says so. ``moment`` is a number of seconds."""
    moment = datetime.fromtimestamp(moment, datetime_timezone.utc)
    if not settings.USE_TZ:
        moment = timezone.make_naive(moment)
    return history(type(obj), obj.pk).filter(action_time__gt=moment).exists()


def last_log_key():
    from django.contrib.admin.models import LogEntry

    return LogEntry.objects.order_by("-pk").values_list("pk", flat=True).first() or 0


def newest_change(obj, key):
    """The last entry about an object since the one with this key, or None."""
    entries = history(type(obj), obj.pk).filter(pk__gt=key)
    return entries.select_related("user").order_by("-pk").first()


def is_registered(model):
    """Whether any admin site has this model, in every kind of process."""
    from django.contrib.admin.sites import all_sites

    return any(model in site._registry for site in all_sites)


def open_list(model_admin, request, narrow=None):
    """
    ``narrow`` gets the rows that the filters leave, and returns those to list. Facets
    count the rest too.
    """
    if narrow is not None:
        plain = model_admin

        def narrowed(request, **kwargs):
            class NarrowChangeList(plain.get_changelist(request, **kwargs)):
                def get_queryset(self, request, **kwargs):
                    found = super().get_queryset(request, **kwargs)
                    return found if "exclude_parameters" in kwargs else narrow(found)

            return NarrowChangeList

        model_admin = copy.copy(model_admin)
        model_admin.get_changelist = narrowed
    if django.VERSION < (3, 2):
        # It counted pages from 0, and had them in addresses that way.
        def get_changelist(request, **kwargs):
            class ChangeListFromOne(model_admin.get_changelist(request, **kwargs)):
                def get_results(self, request):
                    self.page_num = max(self.page_num - 1, 0)
                    super().get_results(request)
                    self.page_num += 1

            return ChangeListFromOne

        opened = copy.copy(model_admin)
        opened.get_changelist = get_changelist
    else:
        opened = model_admin
    return complete_list(opened.get_changelist_instance(request), request)


def inlines_of(model_admin, request, obj):
    if hasattr(model_admin, "get_inlines"):
        # New in Django 3.0.
        return model_admin.get_inlines(request, obj)
    return model_admin.inlines


def quiet_changelist(model_admin, request):
    """
    The ``ChangeList`` for this request without its rows. Its filters and search have
    been applied to ``queryset``, but nothing was counted or loaded.
    """

    def get_changelist(request, **kwargs):
        class QuietChangeList(model_admin.get_changelist(request, **kwargs)):
            def get_results(self, request):
                self.result_count = self.full_result_count = 0
                self.show_full_result_count = self.show_admin_actions = False
                self.result_list = []
                self.can_show_all = True
                self.multi_page = False
                self.paginator = None

        return QuietChangeList

    quiet = copy.copy(model_admin)
    quiet.get_changelist = get_changelist
    return complete_list(quiet.get_changelist_instance(request), request)


def log_message(entry):
    """The parts of a structured log message, or none for plain text."""
    try:
        parts = json.loads(entry.change_message)
    except ValueError:
        return []
    return parts if isinstance(parts, list) else []


def count_log_entries(users):
    from django.contrib.admin.models import LogEntry

    return LogEntry.objects.filter(user__in=users).count()


def protected_objects(objects):
    """Objects that stop these from being deleted."""
    from django.contrib.admin.utils import NestedObjects

    collector = NestedObjects(using=router.db_for_write(type(objects[0])))
    collector.collect(objects)
    return collector.protected


def cascaded(obj):
    """What goes along when this is deleted, such as ``["3 lessons", "1 question"]``."""
    from django.contrib.admin.utils import NestedObjects, model_ngettext

    collector = NestedObjects(using=router.db_for_write(type(obj)))
    collector.collect([obj])
    # A model that inherits from another has a part of itself there.
    parents = type(obj)._meta.get_parent_list()
    found = []
    for model, instances in collector.data.items():
        count = len(set(instances) - {obj})
        if count and model not in parents and not model._meta.auto_created:
            found.append(f"{count} {model_ngettext(model._meta, count)}")
    return found


def recent_changes(user, limit=10):
    from django.contrib.admin.models import LogEntry

    entries = LogEntry.objects.filter(user=user).select_related("content_type")
    return entries.order_by("-action_time")[:limit]


def nested_code(function):
    """The code of every function that's defined inside this one."""
    found, waiting = set(), [function.__code__]
    while waiting:
        inner = [c for c in waiting.pop().co_consts if isinstance(c, types.CodeType)]
        found.update(inner)
        waiting += inner
    return found


# ``get_urls()`` wraps each of Django's views in a function of its own. A pattern
# with another one is the project's, even at an address that Django uses too.
MODEL_WRAPPERS = nested_code(ModelAdmin.get_urls)
SITE_WRAPPERS = nested_code(AdminSite.get_urls)


def is_wrapped_by(pattern, wrappers):
    callback = getattr(pattern, "callback", None)
    return getattr(callback, "__code__", None) in wrappers


def model_urls(model_admin):
    """
    What ``ModelAdmin.get_urls()`` returns, in order, as ``(page, pattern)``. The
    page is "change", for example, "autocomplete" before Django 3.2, "short" for the
    address from before Django 1.9, or None for a pattern of the project's own.
    """
    opts = model_admin.opts
    prefix = f"{opts.app_label}_{opts.model_name}_"
    found = []
    for pattern in model_admin.get_urls():
        page = None
        if is_wrapped_by(pattern, MODEL_WRAPPERS):
            page = (pattern.name or "short").replace(prefix, "", 1)
        found.append((page, pattern))
    return found


def has_own_view(model_admin, page):
    """Whether a project does something of its own before the list or the form."""
    names = {
        "changelist": ["changelist_view"],
        "change": ["change_view", "changeform_view"],
    }
    return bool(own_methods(model_admin, names[page]))


def own_methods(model_admin, names):
    """Which of these a project defines, on the class or on the instance itself."""
    return [
        name
        for name in names
        if name in vars(model_admin) or is_overridden(type(model_admin), name)
    ]


def page_addresses(model_admin):
    """
    The pages of a model that ``get_urls()`` has an address for, such as "changelist", and
    whether a view of the project's own answers there instead of the ``ModelAdmin``'s.
    """
    prefix = f"{model_admin.opts.app_label}_{model_admin.opts.model_name}_"
    own, found = set(), {}
    for page, pattern in model_urls(model_admin):
        address, name = str(pattern.pattern), getattr(pattern, "name", None)
        if page is None:
            own.add(address)
            if is_page_name(model_admin, name):
                found.setdefault(name.replace(prefix, "", 1), True)
        else:
            # The first pattern that fits an address gets the request.
            found.setdefault(page, address in own)
    return found


def is_page_name(model_admin, name):
    """Whether Django has a page by this name for the model."""
    opts = model_admin.opts
    pages = ("changelist", "add", "history", "delete", "change")
    return name in {f"{opts.app_label}_{opts.model_name}_{page}" for page in pages}


def custom_site_urls(site):
    """URL patterns a project added in ``AdminSite.get_urls()``."""
    if type(site).get_urls is AdminSite.get_urls:
        return []

    def key(pattern):
        return str(pattern.pattern), getattr(pattern, "name", None)

    plain = AdminSite(name=site.name)
    plain._registry = site._registry
    standard = {key(pattern) for pattern in plain.get_urls()}

    def is_django(pattern):
        if key(pattern) not in standard:
            return False
        # A guard around one of Django's views has the same address and name.
        return (
            isinstance(pattern, URLResolver)
            or is_wrapped_by(pattern, SITE_WRAPPERS)
            or pattern.callback == site.login
        )

    return [pattern for pattern in site.get_urls() if not is_django(pattern)]


# Parts of ModelAdmin and AdminSite that nothing of ours leads to.
IGNORED = [
    "popup_response_template",
    "logout_template",
    "password_change_done_template",
]


def ignored_overrides(admin):
    """Names a project overrides that have no effect on our pages."""
    return [name for name in IGNORED if is_overridden(type(admin), name)]


def ignored_templates(models):
    """
    Django's admin templates that a project or package has replaced for every model,
    with the package's name. Those for one app or model bring back Django's page. See
    ``django_page_reasons()``.
    """
    found = []
    for name in replaced_templates(site_wide_templates(models)):
        app = app_of(get_template(name).origin.name)
        found.append((name, app))
    own = [name for name, app in found if not app]
    for package in dict.fromkeys(app for _name, app in found if app):
        theirs = [name for name, app in found if app == package]
        if len(theirs) > 4:  # A theme's would hide the others.
            own.append(f"{len(theirs)} from {package}")
        else:
            own += [f"{name} (from {package})" for name in theirs]
    return own


def site_wide_templates(models):
    names = ["base", "base_site", "index", "app_index", "login", "submit_line"]
    names += ["change_form", "change_list", "delete_confirmation", "object_history"]
    names += ["change_form_object_tools", "change_list_object_tools"]
    names += ["actions", "date_hierarchy", "filter", "pagination", "search_form"]
    names += ["edit_inline/stacked", "edit_inline/tabular", "includes/fieldset"]
    names += [f"{label}/app_index" for label in {m._meta.app_label for m in models}]
    return sorted(f"admin/{name}.html" for name in names)


def app_of(path):
    """The installed app a file belongs to, or None for the project's own folders."""
    parents = Path(path).parents
    for config in apps.get_app_configs():
        if Path(config.path) in parents:
            return config.name
    return None


def replaced_templates(names):
    """Which of these templates exist and aren't Django's own."""
    import django.contrib.admin

    ours = Path(django.contrib.admin.__file__).parent
    found = []
    for name in names:
        try:
            origin = get_template(name).origin.name
        except (TemplateDoesNotExist, TemplateSyntaxError, AttributeError):
            continue
        if ours not in Path(origin).parents:
            found.append(name)
    return found


def complete_list(changelist, request):
    """Adds what a ``ChangeList`` has since Django 5.0."""
    if not hasattr(changelist, "filter_params"):
        changelist.filter_params = {
            name: values
            for name, values in request.GET.lists()
            if name not in (PAGE_VAR, ERROR_FLAG)
        }
        changelist.is_facets_optional = changelist.add_facets = False
    return changelist


def app_list(site, request, app_label=None):
    if django.VERSION >= (4, 1):
        return site.get_app_list(request, app_label)
    found = site.get_app_list(request)
    if app_label:
        found = [app for app in found if app["app_label"] == app_label]
    # New in Django 4.0.
    names = {(m._meta.app_label, m._meta.object_name): m for m in site._registry}
    for app in found:
        for item in app["models"]:
            item.setdefault("model", names.get((app["app_label"], item["object_name"])))
    return found


def formsets_of(model_admin, request, obj=None):
    """
    ``(prefix, formset class, inline)`` for each inline. A second one of the same model gets
    a number in its prefix, as in Django's admin.
    """
    used = {}
    args = [request] if obj is None else [request, obj]
    for formset_class, inline in model_admin.get_formsets_with_inlines(*args):
        prefix = formset_class.get_default_prefix()
        used[prefix] = used.get(prefix, 0) + 1
        if used[prefix] != 1 or not prefix:
            prefix = f"{prefix}-{used[prefix]}"
        yield prefix, formset_class, inline


def formset_kwargs(model_admin, request, obj, inline, prefix):
    if hasattr(model_admin, "get_formset_kwargs"):
        # New in Django 4.0.
        return model_admin.get_formset_kwargs(request, obj, inline, prefix)
    kwargs = {
        "instance": obj,
        "prefix": prefix,
        "queryset": inline.get_queryset(request),
    }
    if request.method == "POST":
        kwargs["data"] = request.POST.copy()
        kwargs["files"] = request.FILES
        kwargs["save_as_new"] = "_saveasnew" in request.POST
    return kwargs


def log_deletion(model_admin, request, obj):
    if hasattr(model_admin, "log_deletions"):
        # New in Django 5.1.
        model_admin.log_deletions(request, [obj])
    else:
        model_admin.log_deletion(request, obj, str(obj))


def last_value(value):
    """A filter gets a list of values since Django 5.0, and the last one before."""
    return value[-1] if isinstance(value, list) else value


def limits_as_params(limits):
    """Turn ``limit_choices_to`` into list page parameters."""
    # A Q object can't be written as parameters. The form still checks it.
    return admin_widgets.url_params_from_lookup_dict(
        limits if isinstance(limits, dict) else {}
    )


def registered_sites():
    return list(all_sites)
