"""
Pages for packages that extend Django's admin, such as django-import-export and
django-constance.

Each has a class to inherit from, or registers one, which names Django templates of its
own. For those classes we swap in our templates and add the package's links, so a
project changes nothing. Whatever the project itself has replaced stays as it is.

No package is imported here unless a ``ModelAdmin`` already uses it.
"""

import inspect
from contextlib import nullcontext
from functools import lru_cache
from urllib.parse import urlencode

from django import forms
from django.apps import apps
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.shortcuts import render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.translation import get_language_info, gettext_lazy, pgettext
from django.utils.translation import gettext as _

from .replacing import raw_id, replace_widgets
from .widgets import RawIdListInput

FOLDER = "backroom/packages/"


def owner_of(cls, name):
    """The class that defines this attribute, other than those below."""
    return next(
        (
            base
            for base in inspect.getmro(cls)
            if name in vars(base) and base.__module__ != __name__
        ),
        None,
    )


def own_moves(cls):
    """
    Rules of a project's own for moving a row of a django-treebeard tree. They read what
    that package's script sends, which ours can't.
    """
    return [
        name
        for name in ("move_node", "try_to_move_node")
        if hasattr(cls, name) and package_of(owner_of(cls, name)) != "treebeard"
    ]


def is_handle(model_admin, name):
    """Whether this column is the one with django-mptt's handles."""
    return is_from_mptt(model_admin, name, "tree_actions")


def is_indented(model_admin, name):
    """Whether this column is django-mptt's indented name of the row."""
    return is_from_mptt(model_admin, name, "indented_title")


def is_from_mptt(model_admin, name, column):
    if name != column or not hasattr(type(model_admin), column):
        return False
    return package_of(owner_of(type(model_admin), column)) == "mptt"


def tree_reasons(model_admin):
    """What about a tree only the package's own list can show or do."""
    from .trees import kind_of

    cls = type(model_admin)
    used = {package_of(base) for base in inspect.getmro(cls)}
    if not used & {"mptt", "treebeard"}:
        return []
    found = own_moves(cls) if "treebeard" in used else []
    if getattr(model_admin, "list_editable", None):
        found.append("list_editable")
    if kind_of(cls, model_admin.model) is None:
        # Such as treebeard's LT_Node.
        found.append(f"the tree of {model_admin.model.__name__}")
    return found


def is_theirs(cls, name):
    """Whether a package we know, rather than the project, defines this."""
    owner = owner_of(cls, name)
    if owner is None or (package_of(owner), name) in LISTS_OF_THEIR_OWN:
        return False
    return package_of(owner) in PACKAGES


def package_of(cls):
    return cls.__module__.partition(".")[0]


def packages_of(cls):
    """The known packages a ``ModelAdmin`` class builds on."""
    found = {package_of(base) for base in inspect.getmro(cls)}
    return [extra for name, extra in PACKAGES.items() if name in found]


def pages_for(cls):
    """The classes to put before the project's, and what it has replaced in them."""
    extras = packages_of(cls)
    kept = {
        name: getattr(cls, name)
        for extra in extras
        for name, value in vars(extra).items()
        # Methods of ours lead on to the project's. Names of templates can't.
        if not name.startswith("__") and not callable(value)
        if getattr(cls, name, None) and not is_theirs(cls, name)
    }
    return extras, kept


def recording(model_admin, request):
    """What django-reversion puts around its own views, for ours."""
    if hasattr(model_admin, "create_revision"):
        return model_admin.create_revision(request)
    return nullcontext()


def with_our_widgets(form_class, admin=None):
    """For a form that a package makes itself. It has to read what our page sends."""

    def __init__(self, *args, **kwargs):
        super(ours, self).__init__(*args, **kwargs)
        replace_widgets(self, admin)

    ours = type(form_class)(form_class.__name__, (form_class,), {"__init__": __init__})
    return ours


class PackagePages:
    """
    Goes before a project's class. ``get_list_links()`` and the like are hooks that
    projects can use too. See ``ModelPages``.
    """

    def package_url(self, name, *args):
        opts = self.opts
        return reverse(
            f"admin:{opts.app_label}_{opts.model_name}_{name}",
            args=args,
            current_app=self.admin_site.name,
        )


class ImportExportPages(PackagePages):
    import_template_name = f"{FOLDER}import.html"
    export_template_name = f"{FOLDER}export.html"

    def get_list_links(self, request):
        links = list(super().get_list_links(request))
        # Either mixin may be used without the other.
        query = f"?{request.GET.urlencode()}" if request.GET else ""
        for name, label, suffix in [
            ("import", pgettext("backroom", "Import"), ""),
            ("export", pgettext("backroom", "Export"), query),
        ]:
            check = getattr(self, f"has_{name}_permission", None)
            if check and check(request):
                links.append((label, self.package_url(name) + suffix))
        return links

    def get_object_buttons(self, request, obj):
        buttons = list(super().get_object_buttons(request, obj))
        # Handled by the package's response_change().
        if getattr(
            self, "show_change_form_export", False
        ) and self.has_export_permission(request):
            buttons.append(("_export-item", _("Save and export")))
        return buttons

    def export_admin_action(self, request, queryset):
        """
        The package's own action always answers with its own template. This is the
        same page in ours, for the action and for the button on the form.
        """
        if (
            not is_theirs(type(self), "export_admin_action")
            # Before version 4, the kind of file is chosen in the list instead.
            or not hasattr(self, "is_skip_export_form_from_action_enabled")
            or self.is_skip_export_form_from_action_enabled()
        ):
            return super().export_admin_action(request, queryset)
        keys = list(queryset.values_list("pk", flat=True))
        form = self.get_export_form_class()(
            formats=self.get_export_formats(),
            resources=self.get_export_resource_classes(request),
            initial={"export_items": keys},
        )
        form.fields["export_items"] = forms.MultipleChoiceField(
            widget=forms.MultipleHiddenInput, required=False, choices=keys
        )
        context = self.init_request_context_data(request, form)
        query = f"?{urlencode(request.GET)}" if request.GET else ""
        context["export_url"] = self.package_url("export") + query
        return render(request, self.export_template_name, context)

    # The package translates this one.
    export_admin_action.short_description = gettext_lazy(
        "Export selected %(verbose_name_plural)s"
    )


class SimpleHistoryPages(PackagePages):
    object_history_template = f"{FOLDER}simple_history.html"
    object_history_list_template = f"{FOLDER}simple_history_list.html"

    def history_form_view(self, request, *args, **kwargs):
        request.is_backroom_version = is_theirs(
            type(self), "object_history_form_template"
        )
        return super().history_form_view(request, *args, **kwargs)

    def get_form(self, request, *args, **kwargs):
        form_class = super().get_form(request, *args, **kwargs)
        if getattr(request, "is_backroom_version", False):
            return with_our_widgets(form_class, self)
        return form_class

    def render_history_view(self, request, template, context, **kwargs):
        if not getattr(request, "is_backroom_version", False):
            if "page_obj" not in context:
                context.setdefault(
                    "object_history_list_template", self.object_history_list_template
                )
                # Older versions have all of them on one page.
                records = context.get("action_list", [])
                records = context.get("historical_records", records)
                context["page_obj"] = Paginator(records, len(records) or 1).page(1)
            return super().render_history_view(request, template, context, **kwargs)
        # The page for one version, which has the fields of the form.
        buttons = []
        if not context["revert_disabled"]:
            buttons.append(("_save", pgettext("backroom", "Revert")))
        if context["change_history"]:
            buttons.append(("_change_history", _("Change history")))
        return self.admin_site.backroom.show_version(
            self,
            request,
            context["adminform"].form,
            context["original"],
            title=context["title"],
            buttons=buttons,
            back=(_("History"), context["history_url"]),
        )


class ReversionPages(PackagePages):
    @property
    def revision_form_template(self):
        from .compat import is_left_to_django, template_names

        if is_left_to_django(self, "form"):
            return None  # It's a part of Django's page, which has the package's own.
        # As for the form itself. A project can have one for an app or a model.
        return template_names("form.html", self.opts)

    recover_form_template = revision_form_template
    recover_list_template = f"{FOLDER}recover_list.html"
    object_history_template = f"{FOLDER}reversion_history.html"

    def uses_list_of_reversion(self):
        """
        "Recover deleted" is in the package's template for the list. A project that has
        another one, perhaps for objects that are only marked as deleted, doesn't show it.
        """
        owner = owner_of(type(self), "change_list_template")
        around = owner_of(type(self), "import_export_change_list_template")
        return package_of(owner) == "reversion" and (
            around is None or package_of(around) == "import_export"
        )

    def get_list_links(self, request):
        links = list(super().get_list_links(request))
        if (
            self.uses_list_of_reversion()
            and self.has_add_permission(request)
            and self.has_change_permission(request)
        ):
            links.append((_("Recover deleted"), self.package_url("recoverlist")))
        return links


class GuardianPages(PackagePages):
    obj_perms_manage_template = f"{FOLDER}permissions.html"
    obj_perms_manage_user_template = f"{FOLDER}permissions_edit.html"
    obj_perms_manage_group_template = f"{FOLDER}permissions_edit.html"

    def get_object_links(self, request, obj):
        links = list(super().get_object_links(request, obj))
        if self.include_object_permissions_urls and self.has_change_permission(request):
            url = self.package_url("permissions", obj.pk)
            links.append((_("Object permissions"), url))
        return links

    def get_obj_perms_manage_user_form(self, request):
        return with_our_widgets(super().get_obj_perms_manage_user_form(request))

    def get_obj_perms_manage_group_form(self, request):
        return with_our_widgets(super().get_obj_perms_manage_group_form(request))


class SortablePages(PackagePages):
    """
    Its inlines say how to order the rows, which ours do too. Its list stays Django's:
    see ``LISTS_OF_THEIR_OWN``.
    """


class ConstancePages(PackagePages):
    """
    The settings of django-constance: one form, on the address of a list. Its model isn't
    a real one, so nothing here may ask for its fields.
    """

    change_list_template = f"{FOLDER}constance.html"

    def get_changelist_form(self, request):
        return with_our_widgets(super().get_changelist_form(request), self)

    def changelist_view(self, request, extra_context=None):
        response = super().changelist_view(request, extra_context)
        context = getattr(response, "context_data", None)
        if not context or not is_theirs(type(self), "change_list_template"):
            return response
        form = context["form"]
        context["can_save"] = self.has_change_permission(request)
        # Older versions don't keep any.
        context["has_history"] = "history" in {
            getattr(url, "name", "").rpartition("_")[2] for url in self.get_urls()
        }
        # Each field once more with its default, to put in its place.
        settings = [*context["config_values"]]
        for group in context.get("fieldsets", []):
            settings += group["config_values"]
            group["has_errors"] = any(
                item["form_field"].errors for item in group["config_values"]
            )
        initial = {item["name"]: item["raw_default"] for item in settings}
        defaults = self.get_changelist_form(request)(initial=initial)
        for item in settings:
            item["default_field"] = defaults[item["name"]]
        if form.errors:
            response.status_code = 422  # Turbo only shows a failed form with this.
        return response

    def history_view(self, request, *args, **kwargs):
        response = super().history_view(request, *args, **kwargs)
        if getattr(response, "template_name", "") == (
            "admin/constance/config_history.html"
        ):
            response.template_name = f"{FOLDER}constance_history.html"
        return response


class CeleryBeatPages(PackagePages):
    change_form_template = None

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        """
        Say in words when a crontab runs. The package's own page does that below the
        box, with a script.
        """
        field = super().formfield_for_foreignkey(db_field, request, **kwargs)
        # Older versions can't say it.
        if (
            db_field.name == "crontab"
            and field is not None
            and hasattr(db_field.related_model, "human_readable")
        ):
            field.label_from_instance = lambda crontab: (
                f"{crontab.human_readable} ({crontab.minute} {crontab.hour} "
                f"{crontab.day_of_month} {crontab.month_of_year} {crontab.day_of_week})"
            )
        return field

    def get_fieldsets(self, request, obj=None):
        # What it's a readonly field for. The package's page hides it too.
        return [
            (
                title,
                {
                    **options,
                    "fields": [
                        name
                        for name in options["fields"]
                        if name != "crontab_translation"
                    ],
                },
            )
            for title, options in super().get_fieldsets(request, obj)
        ]


class HijackPages(PackagePages):
    def hijack_button(self, request, obj):
        """The package's button needs its script, which doesn't know about Turbo."""
        if not is_theirs(type(self), "hijack_button"):
            return super().hijack_button(request, obj)
        user = self.get_hijack_user(obj)
        context = {
            "another_user": user,
            "is_user_admin": self.model is type(user),
            "next": self.get_hijack_success_url(request, obj),
        }
        return render_to_string(f"{FOLDER}hijack_button.html", context, request)


class OtpPages(PackagePages):
    """
    For the site of django-otp, which asks for a second step, and its devices. Who gets
    in is up to its ``has_permission()``, which every page of ours asks.
    """

    login_template = None  # Ours has the second step too. See login().

    def config_view(self, request, *args, **kwargs):
        response = super().config_view(request, *args, **kwargs)
        name = getattr(response, "template_name", "")
        if name in ("otp_totp/admin/config.html", "otp_hotp/admin/config.html"):
            response.template_name = f"{FOLDER}otp_device.html"
            response.context_data["title"] = str(response.context_data["device"])
            response.context_data["opts"] = self.opts
        return response


class SoloPages(PackagePages):
    # The package's only change what's above the form.
    change_form_template = None
    object_history_template = None

    def change_view(self, request, object_id, form_url="", extra_context=None):
        # The page of a model with one object is also its list.
        extra_context = {"can_list": False, **(extra_context or {})}
        return super().change_view(request, object_id, form_url, extra_context)


class TranslationPages(PackagePages):
    """
    django-modeltranslation. Its class with tabs has a tab for each language of each
    field. Ours is one tab for each language, with all of its fields.
    """

    @property
    def tabs_by_language(self):
        from modeltranslation import admin

        return isinstance(
            self,
            (
                admin.TabbedDjangoJqueryTranslationAdmin,
                admin.TabbedExternalJqueryTranslationAdmin,
            ),
        )

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if not self.tabs_by_language:
            return fieldsets
        languages = {field.name: field for field in self.opts.get_fields()}
        languages = {
            name: field.language
            for name, field in languages.items()
            if hasattr(field, "translated_field")
        }
        kept, by_language, place = [], {}, None
        for title, options in fieldsets:
            lines = []
            for line in options["fields"]:
                names = [line] if isinstance(line, str) or callable(line) else line
                for name in names:
                    if name in languages:
                        by_language.setdefault(languages[name], []).append(name)
                        place = len(kept) if place is None else place
                rest = [name for name in names if name not in languages]
                if rest:
                    lines.append(line if len(rest) == len(names) else tuple(rest))
            if lines:
                kept.append((title, {**options, "fields": lines}))
        if place is None:
            return fieldsets
        # Below what was next to them.
        place = min(place + 1, len(kept))
        kept[place:place] = [
            (language_name(code), {"fields": names, "classes": ["tab"]})
            for code, names in by_language.items()
        ]
        return kept


def language_name(code):
    try:
        return get_language_info(code)["name_translated"].capitalize()
    except KeyError:  # One of the project's own.
        return code


class WafflePages(PackagePages):
    def formfield_for_dbfield(self, db_field, **kwargs):
        field = super().formfield_for_dbfield(db_field, **kwargs)
        # The package's box names people as well, but with Django's template.
        if field and package_of(type(field.widget)) == "waffle":
            field.widget = raw_id(RawIdListInput)(field.widget)
        return field


@lru_cache(maxsize=None)
def scripts_we_replace():
    """Those of django-modeltranslation, some of which come from other domains."""
    if not apps.is_installed("modeltranslation"):
        return set()
    from modeltranslation import admin, widgets

    media = [
        admin.TabbedDjangoJqueryTranslationAdmin.Media,
        admin.TabbedExternalJqueryTranslationAdmin.Media,
        widgets.ClearableWidgetWrapper.Media,
    ]
    styles = [getattr(m, "css", {}) for m in media]
    return {path for m in media for path in m.js} | {
        path for css in styles for paths in css.values() for path in paths
    }


def searched_field(spec, cl, request):
    """
    What a filter of django-admin-autocomplete-filter looks up, for our search box, with
    the choice that's made. Its own box needs Django's scripts. None for other filters.
    """
    if not is_autocomplete_filter(type(spec)):
        return None
    model = spec.rel_model or cl.model
    search = {
        "name": spec.parameter_name,
        "app_label": model._meta.app_label,
        "model_name": model._meta.model_name,
        "field_name": spec.field_name,
        "url": spec.get_autocomplete_url(request, cl.model_admin),
    }
    chosen = []
    if value := spec.value():
        found = spec.get_queryset_for_field(model, spec.field_name)
        field = spec.get_form_field()(queryset=found, required=False)
        try:
            label = field.label_from_instance(found.get(pk=value))
        except (found.model.DoesNotExist, TypeError, ValueError, ValidationError):
            label = value
        chosen.append(
            {"selected": True, "query_string": cl.get_query_string(), "display": label}
        )
    return search, chosen


# What django-treebeard's form adds to a node's fields: where it goes, and next to which.
TREE_FIELDS = [
    ("treebeard_position", "treebeard_ref_node"),
    ("_position", "_ref_node_id"),
]


def tree_fields(form):
    """Those in this form, or nothing if it isn't one for a tree."""
    for names in TREE_FIELDS:
        if all(name in form.fields for name in names):
            return names
    return ()


def tree_place(form, is_sent=False):
    """Where the node is now or, if the form was sent, where it said it should be."""
    found = []
    for name in tree_fields(form):
        if is_sent:
            value = form.data.get(form.add_prefix(name))
        else:
            value = form.fields[name].prepare_value(form.initial.get(name))
        found.append("" if str(value) in ("None", "0") else str(value))
    return "|".join(found)


def is_autocomplete_filter(cls):
    return any(base.__module__ == "admin_auto_filters.filters" for base in cls.__mro__)


def ordering_field(inline):
    """The field that stores the place of an inline's rows, if they can be dragged."""
    if name := getattr(inline, "ordering_field", None):
        return name
    # As django-admin-sortable2 has it. It also counts down, which we don't.
    if getattr(inline, "default_order_direction", "-") != "-":
        return inline.default_order_field
    return ""


class MpttPages(PackagePages):
    """Its list is ours. See ``trees.py``."""


class TreebeardPages(PackagePages):
    """Its list is ours. See ``trees.py``."""


def with_descendants(model_admin, objs):
    """
    What goes when these are deleted. django-treebeard deletes what's inside a row as
    well, which Django doesn't see. So those count for what else goes, for who may do it,
    and for what forbids it.
    """
    if not isinstance(model_admin, TreebeardPages):
        return objs
    objs, model = list(objs), model_admin.model
    manager, known, more = model.objects, {obj.pk for obj in objs}, []
    for obj in objs:
        inside = (
            manager.get_descendants(obj)
            if hasattr(manager, "get_descendants")
            else obj.get_descendants()
        )
        more += [node.pk for node in inside if node.pk not in known]
        known.update(more)
    # Of this model, which may inherit its tree from another one.
    for start in range(0, len(more), 500):
        objs += model._base_manager.filter(pk__in=more[start : start + 500])
    return objs


# Lists that a package draws with its own scripts, which need Django's page. Its
# method or template tells us.
LISTS_OF_THEIR_OWN = {
    ("adminsortable2", "change_list_template"),
}

# Named after a model, so they look like a project's own change to Django's page.
TEMPLATES_WE_REPLACE = {"admin/constance/change_list.html"}

PACKAGES = {
    "adminsortable2": SortablePages,
    "constance": ConstancePages,
    "django_celery_beat": CeleryBeatPages,
    "django_otp": OtpPages,
    "hijack": HijackPages,
    "import_export": ImportExportPages,
    "modeltranslation": TranslationPages,
    "mptt": MpttPages,
    "simple_history": SimpleHistoryPages,
    "reversion": ReversionPages,
    "guardian": GuardianPages,
    "solo": SoloPages,
    "treebeard": TreebeardPages,
    "waffle": WafflePages,
}
