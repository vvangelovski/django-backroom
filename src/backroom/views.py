import re
from urllib.parse import parse_qs

from django.contrib import messages
from django.core.exceptions import (
    PermissionDenied,
    ValidationError,
)
from django.db import models, router, transaction
from django.forms.utils import flatatt
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import render
from django.template.response import TemplateResponse
from django.utils.html import format_html
from django.utils.http import escape_leading_slashes, urlencode
from django.utils.text import capfirst
from django.utils.translation import gettext as _
from django.utils.translation import ngettext
from django.views import View

from . import actions, changes, compat, conflicts, details, live, packages, treeview
from .listing import ListPage
from .older import BadRequest
from .replacing import keep_line_breaks, keep_unoffered, replace_widgets


def known_effects(model_admin, method, objects):
    """
    What to say about a deletion. A project's own may hand on what belongs to the
    objects, or keep them in a trash. Then our page can't know what will happen.
    """
    model = model_admin.model
    is_djangos = (
        not compat.is_overridden(type(model_admin), method)
        and type(model._default_manager.all()).delete is models.QuerySet.delete
    )
    return {
        "is_final": is_djangos and model.delete is models.Model.delete,
        "emptied": emptied_relations(objects) if is_djangos else [],
    }


def emptied_relations(objects):
    """What refers to these objects and will survive them, with an empty field."""
    emptied = []
    if not objects:
        return emptied
    for relation in objects[0]._meta.related_objects:
        if relation.on_delete not in (models.SET_NULL, models.SET_DEFAULT):
            continue
        count = relation.related_model._base_manager.filter(
            **{f"{relation.field.name}__in": objects}
        ).count()
        if count:
            opts = relation.related_model._meta
            name = opts.verbose_name if count == 1 else opts.verbose_name_plural
            emptied.append((count, name, relation.field.verbose_name))
    return emptied


def deleted_accounts(request, objects):
    """What deleting user accounts does that Django's page doesn't mention."""
    user = request.user
    if not objects or objects[0]._meta.concrete_model is not user._meta.concrete_model:
        return {}
    return {
        "erased_changes": compat.count_log_entries(objects),
        "deletes_self": any(obj.pk == user.pk for obj in objects),
        "has_active": hasattr(user, "is_active"),
    }


def blockers(view, objects):
    """
    What stops these objects from being deleted. Parts of something else, such
    as the lines of an order, are named along with the order they belong to.
    """
    registered = dict(compat.model_admins(view.framework.site))

    def describe(obj):
        name = f"{capfirst(obj._meta.verbose_name)}: {obj}"
        if url := view.framework.change_url(view.request, obj):
            return format_html('<a href="{}">{}</a>', url, name)
        if type(obj) in registered:
            return name
        for field in obj._meta.fields:
            if (
                field.many_to_one
                and field.remote_field.on_delete is models.CASCADE
                and field.related_model in registered
                and (owner := getattr(obj, field.name)) is not None
                # Its name is only for people who may see it.
                and view.framework.change_url(view.request, owner)
            ):
                return format_html("{} ({})", describe(owner), name)
        return name

    found = sorted(
        compat.protected_objects(objects), key=lambda o: (str(o._meta), o.pk)
    )
    shown = [describe(obj) for obj in found[:100]]
    if len(found) > 100:
        shown.append(_("and %s more") % (len(found) - 100))
    return shown


def without_links(tree, model):
    """
    Drop the hidden rows that join two objects, such as a product and its tag.
    Django lists them as "Product_tags object (6)".
    """
    joins = [
        getattr(getattr(field, "remote_field", None), "through", None)
        or getattr(field, "through", None)
        for field in model._meta.get_fields(include_hidden=True)
    ]
    prefixes = tuple(
        f"{capfirst(join._meta.verbose_name)}: "
        for join in joins
        if join and join._meta.auto_created
    )

    def clean(items):
        kept = []
        for item in items:
            if isinstance(item, (list, tuple)):
                if inner := clean(item):
                    kept.append(inner)
            elif not (prefixes and str(item).startswith(prefixes)):
                kept.append(item)
        return kept

    return clean(tree)


def is_popup(request):
    return compat.POPUP_VAR in request.GET or compat.POPUP_VAR in request.POST


class ModelView(View):
    framework = None
    model_admin = None
    # What an overridden ModelAdmin view passed on. Ours comes first, apart from
    # the title, because Django's names mean other things in our templates.
    extra_context = None

    @property
    def opts(self):
        return self.model_admin.opts

    def url(self, action, *args):
        opts = self.opts
        return self.framework.reverse(
            f"{opts.app_label}_{opts.model_name}_{action}", *args
        )

    @property
    def is_popup(self):
        """Whether this page is open inside another form, to pick or edit there."""
        return is_popup(self.request)

    @property
    def to_field(self):
        """The field a relation points to, when a pop-up is opened for one."""
        name = self.request.POST.get(
            compat.TO_FIELD_VAR, self.request.GET.get(compat.TO_FIELD_VAR)
        )
        if name and not self.model_admin.to_field_allowed(self.request, name):
            raise compat.DisallowedModelAdminToField(
                f"The field {name} cannot be referenced."
            )
        return name

    def with_list_state(self, url):
        """Carry the list's page and filters along, so saving returns to them."""
        state = self.model_admin.get_preserved_filters(self.request)
        if self.is_popup:
            popup = {compat.POPUP_VAR: 1}
            if self.to_field:
                popup[compat.TO_FIELD_VAR] = self.to_field
            state = "&".join(filter(None, [state, urlencode(popup)]))
        return f"{url}?{state}" if state else url

    def related_url(self, obj):
        """The page of an object shown on this one, if the user may open it."""
        site = self.model_admin.admin_site
        model_admin = compat.admin_for(site, type(obj))
        if not model_admin or not model_admin.has_view_or_change_permission(
            self.request, obj
        ):
            return None
        opts = obj._meta
        return self.framework.reverse(
            f"{opts.app_label}_{opts.model_name}_change", compat.quote(obj.pk)
        )

    @property
    def list_url(self):
        """The list as the user left it."""
        state = parse_qs(self.model_admin.get_preserved_filters(self.request))
        query = "".join(state.get("_changelist_filters", []))
        url = self.url("changelist")
        return f"{url}?{query}" if query else url

    def get_object(self, object_id):
        """Return ``(obj, None)``, or ``(None, response)`` if it's gone."""
        key = compat.unquote(object_id)
        obj = self.model_admin.get_object(self.request, key, self.to_field)
        if obj is not None:
            return obj, None
        messages.warning(
            self.request,
            _("%(name)s with ID “%(key)s” doesn’t exist. Perhaps it was deleted?")
            % {"name": self.opts.verbose_name, "key": key},
        )
        return None, HttpResponseRedirect(self.framework.reverse("index"))

    def labels(self, obj=None):
        """A project's own words for ``conf.PAGE_LABELS``. ``None`` leaves it out."""
        return dict(self.model_admin.get_page_labels(self.request, obj))

    def render(self, template, status=200, **context):
        extra = self.extra_context or {}
        if "title" in extra:
            context["title"] = extra["title"]
        if "object_name" in context and extra.keys() & {"title", "subtitle"}:
            # As in Django: the name is a line of its own then, unless they say otherwise.
            # Its page to delete something has none.
            name = None if template == "delete.html" else context["object_name"]
            context["subtitle"] = extra.get("subtitle", name)
            context["object_name"] = ""
        context = {**extra, **context}
        return TemplateResponse(
            self.request,
            compat.template_names(template, self.opts),
            self.framework.context(
                self.request, opts=self.opts, is_popup=self.is_popup, **context
            ),
            status=status,
        )


class ListView(ModelView):
    http_method_names = ["get", "head", "post", "options"]

    def dispatch(self, request, *args, **kwargs):
        if not self.model_admin.has_view_or_change_permission(request):
            raise PermissionDenied
        self.tree = treeview.find(self)
        if self.tree and (answer := self.tree.answer()):
            return answer
        # What's ticked for an action can be anywhere in it.
        is_tree = self.tree and not self.tree.is_flat and request.method != "POST"
        try:
            self.changelist = compat.open_list(
                self.model_admin, request, self.tree.narrow if is_tree else None
            )
        except compat.IncorrectLookupParameters:
            return self.bad_lookup()
        return super().dispatch(request, *args, **kwargs)

    def bad_lookup(self):
        query = self.request.GET.copy()
        if query.pop(compat.PAGE_VAR, None):
            # Most likely the list got shorter. Keep the filters.
            messages.info(self.request, _("That page doesn’t exist any more."))
            url = f"{escape_leading_slashes(self.request.path)}?{query.urlencode()}"
            return HttpResponseRedirect(url)
        if compat.ERROR_FLAG not in query:
            messages.warning(
                self.request,
                _("The filters in that address don’t work, so everything is shown."),
            )
            return HttpResponseRedirect(
                f"{escape_leading_slashes(self.request.path)}?{compat.ERROR_FLAG}=1"
            )
        return self.render(
            "message.html",
            status=400,
            title=_("Database error"),
            message=_(
                "Something’s wrong with your database installation. Make sure the "
                "appropriate database tables have been created, and make sure the "
                "database is readable by the appropriate user."
            ),
        )

    @property
    def can_edit(self):
        return bool(
            self.changelist.list_editable
            and self.model_admin.has_change_permission(self.request)
        )

    def get(self, request):
        formset = None
        if self.can_edit:
            formset = self.make_formset(queryset=self.changelist.result_list)
        return self.show(formset)

    def post(self, request):
        if "_save" in request.POST:
            return self.save_edits()
        return self.run_action()

    def run_action(self):
        request, model_admin = self.request, self.model_admin
        if self.deletes_self() and "_lockout" not in request.POST:
            # Without this, Django's action shows its question again.
            request.POST = request.POST.copy()
            del request.POST["post"]
        response = None
        if model_admin.get_actions(request):
            response = model_admin.response_action(
                request, queryset=self.changelist.get_queryset(request)
            )
        if response is None:
            # Redirect so that reloading the page can't submit it again.
            return HttpResponseRedirect(escape_leading_slashes(request.get_full_path()))
        if isinstance(response, TemplateResponse) and not response.is_rendered:
            # A confirmation page.
            self.describe_deletion(response)
        return response

    def deletes_self(self):
        """Whether someone confirmed deleting their own account, among others."""
        request = self.request
        return (
            request.POST.get("action") == "delete_selected"
            and "post" in request.POST
            and self.opts.concrete_model is request.user._meta.concrete_model
            and (
                str(request.user.pk)
                in request.POST.getlist(compat.ACTION_CHECKBOX_NAME)
                or request.POST.get("select_across") == "1"
            )
        )

    def describe_deletion(self, response):
        """Say more than Django does about what a deletion will change."""
        context = response.context_data or {}
        if "deletable_objects" not in context or "queryset" not in context:
            return
        context["deletable_objects"] = without_links(
            context["deletable_objects"], self.model_admin.model
        )
        if context.get("protected"):
            context["protected"] = (
                blockers(self, list(context["queryset"])) or context["protected"]
            )
        objects = list(context["queryset"])
        context.update(known_effects(self.model_admin, "delete_queryset", objects))
        context.update(deleted_accounts(self.request, objects))

    def make_formset(self, *args, **kwargs):
        """Build the inline-edit formset, leaving out rows the user can't change."""
        formset = self.model_admin.get_changelist_formset(self.request)(*args, **kwargs)
        for form in formset.forms:
            replace_widgets(form)
            keep_line_breaks(form)
            keep_unoffered(form, self.request, self.model_admin.admin_site)
            if not self.model_admin.has_change_permission(self.request, form.instance):
                self.refuse_changes(form)
                for name in self.changelist.list_editable:
                    form.fields.pop(name, None)
            # Before validation puts what was sent on the object.
            form.opened = conflicts.fields_of(self.request.user, form, self.model_admin)
        return formset

    @staticmethod
    def refuse_changes(form):
        """
        The page has no inputs for a row that the user can't change, so if some arrive
        with something new in them, nothing on the page is saved.
        """
        if not form.is_bound:
            return
        for name in form.changed_data:
            prefix = form.add_prefix(name)
            # A box without a tick sends nothing, so it always looks changed here.
            if any(key == prefix or key.startswith(f"{prefix}_") for key in form.data):
                raise PermissionDenied
        del form.changed_data  # Kept by Django, and the fields are about to go.

    def save_edits(self):
        request, model_admin = self.request, self.model_admin
        if not self.can_edit:
            raise PermissionDenied
        rows = self.submitted_rows()
        formset = self.make_formset(
            self.without_gone(rows), request.FILES, queryset=rows
        )
        if not formset.is_valid():
            # Still compare with what the user first saw.
            for form in formset.forms:
                form.opened = self.sent_opened(formset, form) or form.opened
            return self.show(formset, status=422)
        if self.find_conflicts(formset):
            return self.show(formset, status=422)

        count = 0
        with transaction.atomic(using=router.db_for_write(model_admin.model)):
            for form in formset.forms:
                if not form.has_changed():
                    continue
                if form.instance._state.adding:
                    raise BadRequest("Rows can't be added from the list.")
                obj = model_admin.save_form(request, form, change=True)
                model_admin.save_model(request, obj, form, change=True)
                model_admin.save_related(request, form, formsets=[], change=True)
                message = model_admin.construct_change_message(request, form, None)
                message = changes.add_values(message, form, [], model_admin)
                model_admin.log_change(request, obj, message)
                count += 1
        if count:
            name = (
                self.opts.verbose_name if count == 1 else self.opts.verbose_name_plural
            )
            message = ngettext(
                "%(count)s %(name)s was changed successfully.",
                "%(count)s %(name)s were changed successfully.",
                count,
            )
            model_admin.message_user(
                request, message % {"count": count, "name": name}, messages.SUCCESS
            )
        return HttpResponseRedirect(escape_leading_slashes(request.get_full_path()))

    @staticmethod
    def sent_opened(formset, form):
        """What a row carried about its values when the list was opened."""
        # Not from the request: see without_gone().
        return conflicts.read(formset.data, f"{form.prefix}-{conflicts.FIELD}")

    def find_conflicts(self, formset):
        """
        Mark what someone else changed since the list was opened, if saving would
        change it again. The page that comes back carries the new values, so saving
        a second time goes ahead.
        """
        found = False
        for form in formset.forms:
            opened = self.sent_opened(formset, form)
            if not opened:
                continue
            for name in conflicts.settle(self.request.user, form, opened, form.opened):
                found = True
                stored = changes.as_told(
                    name, form.fields[name], form.initial.get(name), self.model_admin
                )
                form.add_error(
                    name,
                    _(
                        "Someone changed this to “%s” while you had it open. Save "
                        "again to replace that."
                    )
                    % stored,
                )
        return found

    def submitted_rows(self):
        """
        The rows that were on the page when it was sent. The list may have
        moved on since, so the current page's rows could be different ones.
        """
        prefix = self.model_admin.get_changelist_formset(
            self.request
        ).get_default_prefix()
        pattern = re.compile(rf"{re.escape(prefix)}-\d+-{re.escape(self.opts.pk.name)}")
        keys = [v for k, v in self.request.POST.items() if pattern.fullmatch(k)]
        queryset = self.model_admin.get_queryset(self.request)
        try:
            return queryset.filter(pk__in=keys)
        except (TypeError, ValueError, ValidationError) as error:
            raise BadRequest("Invalid row ID.") from error

    def without_gone(self, rows):
        """What was sent, without the rows that someone else has deleted since."""
        request, name = self.request, self.opts.pk.name
        prefix = self.model_admin.get_changelist_formset(request).get_default_prefix()
        left = {str(row.pk) for row in rows}
        gone = [
            index
            for index in range(len(request.POST))
            if (key := request.POST.get(f"{prefix}-{index}-{name}")) and key not in left
        ]
        for index in gone:
            self.model_admin.message_user(
                request,
                f"{capfirst(self.opts.verbose_name)} {index + 1}: "
                + _("deleted, so what you typed there is left out"),
                messages.WARNING,
            )
        return (
            conflicts.without_rows(request.POST, prefix, gone) if gone else request.POST
        )

    def show(self, formset, status=200):
        model_admin, request = self.model_admin, self.request
        if self.tree and not self.tree.is_flat:
            # For the date links, which are for the whole tree.
            self.changelist.queryset = self.tree.all_rows
        page = ListPage(self, self.changelist, formset)
        if self.tree:
            page.set_tree(self.tree)
        action_form = compat.action_form(model_admin, request) if page.rows else None
        media = model_admin.media
        for form in (formset, action_form):
            if form is not None:
                media += form.media
        name = {"name": self.opts.verbose_name}
        labels = {"add": _("Add %(name)s") % name, **self.labels()}
        can_add = labels["add"] and compat.add_view_allowed(model_admin, request)
        form_media, needs_load = compat.third_party_media(media)
        return self.render(
            "list.html",
            status=status,
            title=capfirst(self.opts.verbose_name_plural),
            list=page,
            cl=self.changelist,
            formset=formset,
            action_form=action_form,
            action_checkbox_name=compat.ACTION_CHECKBOX_NAME,
            opened_field=conflicts.FIELD,
            form_media=form_media,
            shows_count=getattr(self.model_admin, "show_result_count", True)
            and page.total is not None,
            needs_load=needs_load,
            links=[]
            if self.is_popup
            else as_links(self.model_admin.get_list_links(self.request), "br-button"),
            # Not for one that came back with what someone typed.
            live=live.follow_list(self, page, action_form is not None)
            if status == 200
            else None,
            add_url=self.with_list_state(self.url("add")) if can_add else None,
            add_label=labels["add"],
        )


def as_links(found, css=""):
    """
    ``(label, address, attributes)`` for the template, from what a project returns.
    """
    links = []
    for label, url, *more in found:
        attributes = dict(more[0]) if more else {}
        if classes := f"{css} {attributes.pop('class', '')}".strip():
            attributes["class"] = classes
        links.append((label, url, flatatt(attributes)))
    return links


class DeleteView(ModelView):
    http_method_names = ["get", "head", "post", "options"]

    def dispatch(self, request, object_id):
        with transaction.atomic(using=router.db_for_write(self.model_admin.model)):
            return super().dispatch(request, object_id)

    def setup_deletion(self, object_id):
        obj, missing = self.get_object(object_id)
        if not self.model_admin.has_delete_permission(self.request, obj):
            raise PermissionDenied
        if missing:
            return missing
        self.obj = obj
        self.related, counts, self.lacking, self.protected = (
            self.model_admin.get_deleted_objects([obj], self.request)
        )
        if self.protected:
            # A project's own get_deleted_objects() may know of more than Django.
            self.protected = blockers(self, [obj]) or self.protected
        self.counts = dict(counts).items()
        return None

    def get(self, request, object_id):
        return self.setup_deletion(object_id) or self.confirm()

    def confirm(self, status=200):
        blocked = self.lacking or self.protected
        title = _("Cannot delete %(name)s") if blocked else _("Delete %(name)s")
        label = self.labels(self.obj).get("delete")
        if label and not blocked:
            title = "%(label)s"
        return self.render(
            "delete.html",
            status=status,
            title=title % {"name": self.opts.verbose_name, "label": label},
            delete_label=label or _("Yes, delete"),
            object=self.obj,
            object_name=str(self.obj),
            deletable_objects=without_links([self.related], type(self.obj)),
            **known_effects(self.model_admin, "delete_model", [self.obj]),
            model_count=self.counts,
            perms_lacking=self.lacking,
            **deleted_accounts(self.request, [self.obj]),
            protected=self.protected,
            to_field=self.to_field,
            back_url=self.with_list_state(
                self.url("change", compat.quote(self.obj.pk))
            ),
        )

    def post(self, request, object_id):
        if missing := self.setup_deletion(object_id):
            return missing
        if self.protected:
            return self.confirm(status=422)
        if self.lacking:
            raise PermissionDenied
        if not request.POST:
            return self.confirm()  # As Django does. The page always sends something.
        accounts = deleted_accounts(request, [self.obj])
        if accounts.get("deletes_self") and "_lockout" not in request.POST:
            return self.confirm(status=422)
        obj, model_admin = self.obj, self.model_admin
        name = str(obj)
        key = obj.serializable_value(self.to_field or self.opts.pk.attname)
        compat.log_deletion(model_admin, request, obj)
        model_admin.delete_model(request, obj)
        return model_admin.response_delete(request, name, key)


class HistoryView(ModelView):
    http_method_names = ["get", "head", "options"]

    def get(self, request, object_id):
        obj, missing = self.get_object(object_id)
        if missing:
            return missing
        if not self.model_admin.has_view_or_change_permission(request, obj):
            raise PermissionDenied
        visible = changes.Visible(self.model_admin, request, obj)
        entries = compat.history(self.model_admin.model, compat.unquote(object_id))
        page = self.model_admin.get_paginator(request, entries, 50).get_page(
            request.GET.get(compat.PAGE_VAR)
        )
        for entry in page.object_list:
            entry.values = changes.values(entry, visible)
        own = str(self.model_admin.object_history_template or "")
        return self.render(
            own.partition("backroom/")[2]
            if own.startswith(packages.FOLDER)
            else "history.html",
            title=_("Change history: %s") % obj,
            page=page,
            back_url=self.url("change", compat.quote(obj.pk)),
        )


class DetailsView(ModelView):
    """What a row of the list shows when it's opened. See ``details.py``."""

    http_method_names = ["get", "head", "options"]

    def get(self, request, object_id):
        if self.framework.refusal(request, self.model_admin, "changelist"):
            raise PermissionDenied
        obj = self.model_admin.get_object(request, compat.unquote(object_id))
        if obj is None or not details.are_offered(self.model_admin):
            raise Http404
        if not self.model_admin.has_view_or_change_permission(request, obj):
            raise PermissionDenied
        return render(
            request,
            "backroom/details.html",
            {"object": obj, "details": details.draw(self, obj)},
        )


class ActionView(ModelView):
    """Runs a row or object action. See ``actions.py``."""

    http_method_names = ["post", "options"]

    def dispatch(self, request, *args, **kwargs):
        response = super().dispatch(request, *args, **kwargs)
        # The page can't see that a file arrived. This tells it the action is done.
        response.set_cookie("backroom_done", "1", max_age=60, samesite="Lax")
        return response

    def post(self, request, place, action, object_id):
        if place not in ("row", "object") or action not in actions.names(
            self.model_admin, place
        ):
            raise Http404
        page = ["changelist"] if place == "row" else ["change", object_id]
        if refused := self.framework.refusal(request, self.model_admin, *page):
            return refused
        obj, missing = self.get_object(object_id)
        if missing:
            return missing
        function = getattr(self.model_admin, action)
        if not self.model_admin.has_view_or_change_permission(request, obj):
            raise PermissionDenied
        if not actions.is_allowed(self.model_admin, request, function, obj):
            if not actions.is_allowed(self.model_admin, request, function, None):
                raise PermissionDenied
            # Someone else got there first, or this was a second click.
            messages.warning(
                request,
                _("“%(action)s” isn’t possible for %(object)s any more.")
                % {"action": actions.label(function), "object": obj},
            )
            return self.go_back(place, obj)
        if self.is_outdated(place, obj):
            messages.warning(
                request,
                _(
                    "%s was changed since you opened this page, so nothing was done. "
                    "Look at it, then try again."
                )
                % obj,
            )
            return self.go_back(place, obj)
        with transaction.atomic(
            using=router.db_for_write(self.model_admin.model)
        ), packages.recording(self.model_admin, request):
            response = function(request, obj)
        if response is None:
            return self.go_back(place, obj)
        return response

    def is_outdated(self, place, obj):
        """Whether someone else changed the object since the button was shown."""
        if place == "row":
            seen = self.request.GET.get(actions.SEEN)
            return bool(seen) and conflicts.is_outdated(
                seen, self.request.user, obj, actions.visible_fields(self)
            )
        opened = conflicts.read(self.request.POST)
        if not opened:
            return False
        current = self.framework.digests(self.model_admin, self.request, obj)
        return any(opened.get(name, now) != now for name, now in current.items())

    def go_back(self, place, obj):
        url = self.list_url
        if place == "object" and self.model_admin.get_object(self.request, obj.pk):
            url = self.with_list_state(self.url("change", compat.quote(obj.pk)))
        return HttpResponseRedirect(url)
