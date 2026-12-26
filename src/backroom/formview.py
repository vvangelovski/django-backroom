import json

from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import router, transaction
from django.forms.formsets import all_valid
from django.utils.decorators import method_decorator
from django.utils.text import capfirst
from django.utils.translation import gettext as _
from django.views.decorators.debug import sensitive_post_parameters

from . import (
    actions,
    changes,
    compat,
    conditions,
    conflicts,
    copies,
    later,
    live,
    maps,
    packages,
    pictures,
)
from .display import Value, display_value
from .formpage import RowBuilder, build_inline, plain, split_tabs
from .older import BadRequest
from .replacing import replace_widgets
from .views import ModelView, as_links


def keep_line_breaks(form):
    """
    Text keeps the kind of line breaks it was stored with. Otherwise saving a form
    unchanged would rewrite it, and log that. New text gets what browsers send.
    """
    for name, form_field in form.fields.items():
        key = form.add_prefix(name)
        text = form.data.get(key)
        if not isinstance(form_field.widget, forms.Textarea) or not text:
            continue
        stored = form.get_initial_for_field(form_field, name)
        plain = text.replace("\r\n", "\n")
        is_unix = isinstance(stored, str) and "\n" in stored and "\r\n" not in stored
        wanted = plain if is_unix else plain.replace("\n", "\r\n")
        if wanted != text:
            form.data = form.data.copy()
            form.data[key] = wanted


class FormView(ModelView):
    """Add, change or view one object together with its inlines."""

    http_method_names = ["get", "head", "post", "options"]

    # Any form may hold a password, so keep submitted values out of error reports.
    @method_decorator(sensitive_post_parameters())
    def dispatch(self, request, *args, **kwargs):
        with transaction.atomic(using=router.db_for_write(self.model_admin.model)):
            return super().dispatch(request, *args, **kwargs)

    def load(self, object_id):
        request, model_admin = self.request, self.model_admin
        if object_id is None:
            if not compat.add_view_allowed(model_admin, request):
                raise PermissionDenied
            return None, None
        obj, missing = self.get_object(object_id)
        if not model_admin.has_view_or_change_permission(request, obj):
            raise PermissionDenied
        return obj, missing

    def get(self, request, object_id=None):
        obj, missing = self.load(object_id)
        if missing:
            return missing
        if obj is None:
            initial = self.model_admin.get_changeform_initial_data(request)
            form = self.form_class(obj)(initial=initial)
        else:
            form = self.form_class(obj)(instance=obj)
            if prefix := later.asked_for(request):
                return self.show_inline(prefix, form, obj)
        formsets = self.make_formsets(form, obj)
        if obj is not None:
            sets = [formset for _inline, formset in formsets]
            self.opened = self.snapshot(form, sets)
        return self.show(form, formsets, obj)

    def show_inline(self, prefix, form, obj):
        """The rows of one inline, for a form that's open. See ``later.py``."""
        inline, formset = later.the_one(self.make_formsets(form, obj, only=prefix))
        can_save = self.model_admin.has_change_permission(self.request, obj)
        opened = conflicts.snapshot_rows(self.request.user, formset) if can_save else {}
        return self.render(
            "_inline_rows.html",
            section=build_inline(self, inline, formset, obj, can_save),
            opened=json.dumps(opened) if can_save else "",
            original=obj,
        )

    def digests(self, obj):
        formsets = [f for _inline, f in self.make_formsets(None, obj) if not f.page]
        return self.snapshot(self.form_class(obj)(instance=obj), formsets)

    def snapshot(self, form, sets):
        sets = [formset for formset in sets if not later.is_closed(formset)]
        return conflicts.snapshot(self.request.user, form, sets, self.model_admin)

    def post(self, request, object_id=None):
        # "Save as new" sends an existing object's page to make another.
        self.is_copy = "_saveasnew" in request.POST and self.model_admin.save_as
        obj, missing = self.load(None if self.is_copy else object_id)
        if missing:
            return missing
        model_admin = self.model_admin
        change = obj is not None
        if change and not model_admin.has_change_permission(request, obj):
            raise PermissionDenied
        # Validation assigns the submitted values to obj, so name it first.
        name = str(obj) if change else None
        self.stored_pk = obj.pk if change else None
        if self.is_copy:
            self.has_original = copies.original_of(self, object_id) is not None
            copies.add_files(self, object_id)
        form_class = self.form_class(obj)
        opened = self.sent_opened = conflicts.read(request.POST) if change else None
        form = form_class(request.POST, request.FILES, instance=obj)
        replace_widgets(form, model_admin)
        pictures.check_focus(form, model_admin)
        keep_line_breaks(form)
        conditions.drop_hidden(form, model_admin)
        formsets = self.make_formsets(form, obj)
        sets = [formset for _inline, formset in formsets]
        if change:
            self.opened = self.snapshot(form, sets)
        if refused := self.refused(form):
            return self.show(
                form, formsets, obj, name=name, status=422, refused=refused
            )
        # The same hooks, in the same order, as Django's own change view.
        # Some, such as treebeard's, write to the database in save_form(), and some
        # fields as soon as they're valid. Undo that if the form has to come back.
        using = router.db_for_write(model_admin.model)
        # Renamed after Django 6.1.
        create = getattr(transaction, "savepoint_create", transaction.savepoint)
        savepoint = create(using)
        both = []
        if opened is not None:
            both = conflicts.settle_elsewhere(request.user, form, opened, self.opened)
        form_valid = form.is_valid()
        if form_valid and opened is not None:
            both += conflicts.settle(request.user, form, opened, self.opened)
        if form_valid:
            saved = model_admin.save_form(request, form, change=change)
        if form_valid and self.locks_out(saved) and "_lockout" not in request.POST:
            transaction.savepoint_rollback(savepoint, using)
            return self.show(
                form, formsets, obj, name=name, status=422, confirm_lockout=True
            )
        if not (all_valid(sets) and form_valid):
            transaction.savepoint_rollback(savepoint, using)
            # Still compare with what the user first saw.
            self.opened = opened or self.opened
            return self.show(form, formsets, obj, name=name, status=422)
        if lost := self.lost_with_rows(sets):
            transaction.savepoint_rollback(savepoint, using)
            self.opened = opened or self.opened
            return self.show(
                form, formsets, obj, name=name, status=422, confirm_cascade=lost
            )
        if opened is not None:
            rows = [
                (inline, item, names)
                for inline, formset in formsets
                for item, names in self.settle_rows(formset)
            ]
            if found := self.describe_conflicts(form, both, rows, object_id):
                transaction.savepoint_rollback(savepoint, using)
                return self.show(
                    form, formsets, obj, name=name, status=422, conflicts=found
                )

        model_admin.save_model(request, saved, form, change)
        model_admin.save_related(request, form, sets, change)
        if self.is_copy:
            copies.add_rows(self, object_id, saved)
        if change:
            changes.leave_out_undone(form)
        message = model_admin.construct_change_message(
            request, form, sets, add=not change
        )
        if change:
            message = changes.add_values(message, form, sets, model_admin)
            model_admin.log_change(request, saved, message)
            if opened is not None:
                self.tell_meanwhile(form, sets)
            return model_admin.response_change(request, saved)
        model_admin.log_addition(request, saved, message)
        return model_admin.response_add(request, saved)

    is_copy = False
    has_original = False
    stored_pk = None
    # An earlier version, shown by a package. Those pages come back with 200 when
    # something is wrong, which Turbo doesn't accept, so they load in full.
    is_version = False
    # See conflicts.py.
    opened = None

    # What the form carried about its values when it was opened.
    sent_opened = None

    def settle_rows(self, formset):
        name = f"{formset.prefix}-"
        opened = self.sent_opened.get(name)
        if not isinstance(opened, dict):
            return []
        return conflicts.settle_rows(
            self.request.user,
            formset,
            opened,
            self.opened[name],
            packages.ordering_field(formset.inline),
        )

    def tell_meanwhile(self, form, sets):
        """
        Someone else's changes were kept, or both entered the same. That can matter: the
        order was shipped, or both counted the same delivery.
        """
        found = []
        rows = [(item, formset.inline) for formset in sets for item in formset.forms]
        for item, inline in [(form, None), *rows]:
            names = getattr(item, "meanwhile", ())
            # A blank row may not have a name yet.
            is_row = inline is not None and names
            start = (
                f"{capfirst(inline.verbose_name)} {item.instance}, " if is_row else ""
            )
            for name in names:
                if name not in item.fields or item.fields[name].widget.is_hidden:
                    continue
                if name == "last_login":
                    continue  # Changes by itself, and isn't anybody's work.
                field, value = item.fields[name], item.cleaned_data.get(name)
                known = getattr(item, "from_elsewhere", {}).get(name)
                if isinstance(known, conflicts.Drawn):
                    value = str(known)
                value = changes.as_told(name, field, value, inline or self.model_admin)
                empty = self.model_admin.get_empty_value_display()
                label = plain(item[name].label)
                found.append(f"{start}{label}: {value or empty}")
        if not found:
            return
        more = ["…"] if len(found) > 8 else []
        told = _(
            "Someone else changed this while you had it open. "
            "Your changes were saved, and theirs kept:"
        )
        told = f"{told} {'; '.join(found[:8] + more)}"
        if unknown := self.incomparable(form, sets):
            also = _("Check these too, a change to them can't be noticed:")
            told = f"{told}. {also} {', '.join(unknown)}"
        messages.warning(self.request, told)

    def incomparable(self, form, sets):
        """
        Labels of boxes that only the form has, such as the members of a group. Where it
        gets their values from isn't known, so someone else's change there may be undone.
        """
        labels = []
        for item in [form, *(row for formset in sets for row in formset.forms)]:
            model, places = item._meta.model, packages.tree_fields(item)
            known = getattr(item, "from_elsewhere", ())
            labels += [
                plain(item[name].label)
                for name in item.base_fields
                if name in item.fields
                and name not in places
                and name not in known
                and not conflicts.is_compared(model, name)
                and not item.fields[name].disabled
                and not item.fields[name].widget.is_hidden
                # Empty then and now, such as a box to tick for sending an email.
                and (
                    item.get_initial_for_field(item.fields[name], name)
                    or item.cleaned_data.get(name)
                )
            ]
        return list(dict.fromkeys(labels))

    def describe_conflicts(self, form, fields, rows, object_id):
        """``(label, stored value)`` for whatever this user and someone else changed."""
        if not (fields or rows or self.gone):
            return []
        # The one in the form already holds the submitted values.
        stored, _missing = self.get_object(object_id)
        if stored is None:
            return []
        found = [
            (
                plain(form[name].label)
                if name in form.from_elsewhere
                else compat.label_for_field(name, type(stored), self.model_admin),
                self.stored_value(form, name, stored),
            )
            for name in fields
        ]
        moved = {}
        for inline, row, names in rows:
            ordering = packages.ordering_field(inline)
            if ordering in names:
                moved[inline.verbose_name_plural] = Value(_("in another order"))
            values = [
                f"{row[name].label} "
                + changes.as_told(name, row.fields[name], row.initial.get(name), inline)
                for name in names
                if name != ordering and not row.fields[name].widget.is_hidden
            ]
            if values:
                original = type(row.instance)._base_manager.get(pk=row.stored_key)
                label = f"{capfirst(inline.verbose_name)} {original}"
                found.append((label, Value(", ".join(values))))
        return [*found, *moved.items(), *self.gone]

    def stored_value(self, form, name, stored):
        field = form.fields[name]
        if changes.is_secret(name, field, self.model_admin):
            return Value(changes.HIDDEN)
        if isinstance(field.widget, maps.MapInput):
            return Value(_("another shape"))
        if name in form.from_elsewhere:
            value = conflicts.as_cleaned(field, form.from_elsewhere[name])
            return Value(changes.as_told(name, field, value, self.model_admin))
        return display_value(name, stored, self.model_admin)

    def refused(self, form):
        """
        Names of what this user could change when they opened the form but can't any
        more. Django ignores what they typed there and says that it was saved.
        """
        opened, data = self.sent_opened, self.request.POST
        if opened is None:
            return []
        names = [
            compat.label_for_field(name, form._meta.model, self.model_admin)
            for name in opened
            if name in data and name not in form.base_fields
            if conflicts.has_field(form._meta.model, name)
        ]
        shown = {inline.model for inline in self.locked} | self.inline_models
        for inline_class in compat.inlines_of(
            self.model_admin, self.request, form.instance
        ):
            if inline_class.model in shown:
                continue
            inline = inline_class(self.model_admin.model, self.model_admin.admin_site)
            formset_class = inline.get_formset(self.request, form.instance)
            prefix = formset_class.get_default_prefix()
            later.add_opened(self.request, prefix, opened)
            # Most people never saw it, as they have no permission for it.
            if isinstance(opened.get(f"{prefix}-"), dict):
                names.append(capfirst(inline.verbose_name_plural))
        return names + [capfirst(inline.verbose_name_plural) for inline in self.locked]

    def drop_gone(self, formset_class, inline, formset, kwargs):
        """
        Rows that someone else deleted would be an error nobody can correct, so go on
        without them. Whoever typed something in one is told.
        """
        opened = (self.sent_opened or {}).get(f"{formset.prefix}-")
        if not formset.is_bound or not isinstance(opened, dict):
            return formset
        names = conflicts.row_fields(formset)
        left = {str(row.pk) for row in formset.get_queryset()}
        gone = []
        for index in range(formset.initial_form_count()):
            row = f"{formset.prefix}-{index}"
            key = formset.data.get(f"{row}-{formset.model._meta.pk.name}")
            if not key or key in left or key not in opened:
                continue
            gone.append(index)
            if f"{row}-DELETE" in formset.data:
                continue
            form = formset_class.form(
                formset.data,
                formset.files,
                prefix=row,
                instance=formset.model(pk=key),
                **formset.form_kwargs,
            )
            if not conflicts.is_untouched(self.request.user, form, opened[key], names):
                label = f"{capfirst(inline.verbose_name)} {index + 1}"
                self.gone.append(
                    (label, Value(_("deleted, so what you typed there is left out")))
                )
        if not gone:
            return formset
        kwargs["data"] = conflicts.without_rows(formset.data, formset.prefix, gone)
        kwargs["files"] = conflicts.without_rows(formset.files, formset.prefix, gone)
        return formset_class(**kwargs)

    def lost_with_rows(self, sets):
        """
        ``(row, counts)`` for rows ticked to be deleted that have something of their own,
        such as a chapter with its pages. The form doesn't show those, so ask first.
        """
        if "_cascade" in self.request.POST:
            return []
        found = []
        for formset in sets:
            for form in getattr(formset, "deleted_forms", ()):
                if form.instance.pk is None:
                    continue
                counts = compat.cascaded(form.instance)
                if counts:
                    found.append((str(form.instance), ", ".join(counts)))
        return found

    def locks_out(self, saved):
        """Whether this takes away the user's own access to the admin."""
        user = self.request.user
        if saved.pk != user.pk or saved._meta.concrete_model is not user._meta.model:
            return False
        return any(
            getattr(user, flag, False) and not getattr(saved, flag, True)
            for flag in ("is_active", "is_staff", "is_superuser")
        )

    def form_class(self, obj):
        fieldsets = self.model_admin.get_fieldsets(self.request, obj)
        return self.model_admin.get_form(
            self.request,
            obj,
            change=obj is not None,
            fields=compat.flatten_fieldsets(fieldsets),
        )

    def make_formsets(self, form, obj, only=None):
        """
        Return ``(inline, formset)`` pairs, bound if this is a submission. ``only`` is
        the prefix of the one that's wanted.
        """
        request, model_admin = self.request, self.model_admin
        pairs = []
        used = {}
        # Rows deleted by someone else, and inlines that can't be changed any more.
        self.gone, self.locked, self.inline_models = [], [], set()
        args = [request] if obj is None else [request, obj]
        for formset_class, inline in model_admin.get_formsets_with_inlines(*args):
            prefix = formset_class.get_default_prefix()
            used[prefix] = used.get(prefix, 0) + 1
            if used[prefix] != 1 or not prefix:
                prefix = f"{prefix}-{used[prefix]}"
            if only not in (None, prefix):
                continue
            kwargs = compat.formset_kwargs(
                model_admin,
                request,
                form.instance if obj is None else obj,
                inline,
                prefix,
            )
            if ordering := packages.ordering_field(inline):
                queryset = kwargs["queryset"]
                # Rows without a place of their own yet keep the usual order.
                usual = queryset.query.order_by or queryset.model._meta.ordering
                kwargs["queryset"] = queryset.order_by(ordering, *usual, "pk")
            if formset := self.closed_formset(formset_class, inline, kwargs, obj):
                formset.inline = inline
                formset.page = None
                self.inline_models.add(inline.model)
                pairs.append((inline, formset))
                continue
            page = self.page_of(formset_class, inline, prefix, kwargs)
            formset = formset_class(**kwargs)
            formset.inline = inline
            if pictures.is_gallery(inline) or not inline.has_add_permission(
                request, obj
            ):
                # Pictures are added by choosing them, not by filling in empty rows. And
                # Django has one for a one-to-one relation, whoever may add it.
                formset.extra = 0
            formset = self.drop_gone(formset_class, inline, formset, kwargs)
            formset.page = page
            if self.is_copy and getattr(inline, "per_page", None):
                formset.shown = copies.shown_keys(request.POST, prefix, inline.model)
            formset.inline = inline
            self.inline_models.add(inline.model)
            if formset.is_bound:
                for item in formset.forms:
                    replace_widgets(item, inline)
                    pictures.check_focus(item, inline)
                    keep_line_breaks(item)
                    if not item.empty_permitted or item.has_changed():
                        conditions.drop_hidden(item, inline)
                self.skip_unsent(formset, inline, obj)
            pairs.append((inline, formset))
        return pairs

    def closed_formset(self, formset_class, inline, kwargs, obj):
        """One that waits until someone opens it, or None. See ``later.py``."""
        request, prefix = self.request, kwargs["prefix"]
        if request.method == "POST":
            count = None
            # Only then are there rows that nobody has seen.
            if obj is not None or self.has_original:
                count = later.sent_closed(request, inline, prefix)
            if count is None:
                later.add_opened(request, prefix, self.sent_opened)
                return None
            return later.closed(formset_class, inline, kwargs, count)
        extra = self.extra_context or {}
        # An earlier version isn't there any more when the rows are asked for.
        if self.is_version or extra.get("revert") or extra.get("recover"):
            return None
        if not later.may_wait(request, inline, prefix, obj):
            return None
        return later.closed(formset_class, inline, kwargs)

    def page_of(self, formset_class, inline, prefix, kwargs):
        """
        Show ``per_page`` related objects at a time. Narrows the queryset in
        ``kwargs`` and returns the page, or None if everything fits.
        """
        size = getattr(inline, "per_page", None)
        if not size or kwargs["instance"].pk is None or self.is_copy:
            return None
        foreign_key = getattr(formset_class, "fk", None)
        if foreign_key is None:
            return None
        queryset = kwargs["queryset"].filter(**{foreign_key.name: kwargs["instance"]})
        if not queryset.ordered:
            queryset = queryset.order_by("pk")
        page = Paginator(queryset, size).get_page(
            self.request.GET.get(f"{prefix}-page")
        )
        if self.request.method == "POST":
            # Exactly the rows that were sent, whatever has been added since.
            pk = formset_class.model._meta.pk.name
            count = self.request.POST.get(f"{prefix}-INITIAL_FORMS", "")
            sent = [
                self.request.POST.get(f"{prefix}-{index}-{pk}")
                for index in range(min(int(count) if count.isdecimal() else 0, size))
            ]
            try:
                kwargs["queryset"] = queryset.filter(
                    pk__in=[key for key in sent if key]
                )
            except (TypeError, ValueError, ValidationError) as error:
                raise BadRequest("Invalid row ID.") from error
        else:
            keys = [obj.pk for obj in page.object_list]
            kwargs["queryset"] = queryset.filter(pk__in=keys)
        return page if page.paginator.num_pages > 1 else None

    def skip_unsent(self, formset, inline, obj):
        """
        Rows the user may only view have no inputs, so nothing arrives for them.
        Accept them as they are, unless the user ticked delete.
        """
        request, data = self.request, formset.data
        # A one-to-one relation always has a row to fill in. Without permission, Django
        # leaves out what's in it, which only matters if there's something.
        has_new = any(form.changed_data for form in formset.extra_forms)
        if has_new and not inline.has_add_permission(request, obj):
            self.locked.append(inline)
        if inline.has_change_permission(request, obj):
            return
        can_delete = inline.has_delete_permission(request, obj)
        names = conflicts.row_fields(formset)
        for index, form in enumerate(formset.initial_forms):
            row = f"{formset.prefix}-{index}"
            if inline not in self.locked and any(f"{row}-{n}" in data for n in names):
                self.locked.append(inline)
            if can_delete and f"{row}-DELETE" in data:
                continue
            form._errors = {}
            form.cleaned_data = form.initial

    def show(self, form, formsets, obj, name=None, status=200, **notices):
        request, model_admin = self.request, self.model_admin
        extra = self.extra_context or {}
        has_errors = status != 200 and not notices.keys() & {
            "confirm_cascade",
            "confirm_lockout",
            "conflicts",
            "refused",
        }
        # What django-reversion passes to its two pages.
        if extra.get("revert") or extra.get("recover"):
            self.is_version = True
            notices.setdefault(
                "intro", _("Nothing has changed yet. Save to bring this version back.")
            )
            notices.setdefault("buttons", [("_save", _("Save"))])
        conditions.restore_hidden(form)
        replace_widgets(form, model_admin)
        pictures.prepare(form, model_admin)
        fieldsets = model_admin.get_fieldsets(request, obj)
        can_save = obj is None or model_admin.has_change_permission(request, obj)
        readonly = (
            model_admin.get_readonly_fields(request, obj)
            if can_save
            else compat.flatten_fieldsets(fieldsets)
        )
        prepopulated = (
            model_admin.get_prepopulated_fields(request, obj) if can_save else {}
        )
        builder = RowBuilder(self, form, model_admin, readonly, prepopulated)
        sections = [builder.fieldset(*fieldset) for fieldset in fieldsets]
        media = model_admin.media + form.media
        for inline, formset in formsets:
            section = build_inline(self, inline, formset, obj, can_save)
            sections.append(section)
            if later.is_closed(formset):
                media += formset.closed_media
                continue
            media += inline.media
            # Not formset.media, which can come from a form with Django's widgets.
            if section.blank:
                media += section.blank.form.media
            for item in formset.forms:
                media += item.media
        above, tabs, below = split_tabs(sections)
        form_media, needs_load = compat.third_party_media(media)

        labels = {
            "add": _("Add %s") % self.opts.verbose_name,
            "change": _("Change %s") % self.opts.verbose_name,
            "view": _("View %s") % self.opts.verbose_name,
            "list": capfirst(self.opts.verbose_name_plural),
            "history": _("History"),
            "save": _("Save"),
            "save_and_continue": _("Save and continue editing"),
            "save_and_add_another": _("Save and add another"),
            "delete": _("Delete"),
            **self.labels(obj),
        }
        page = "add" if obj is None else "change" if can_save else "view"
        # Django's switches for the buttons, for an overridden view to pass on.
        shows = {
            name: extra.get(f"show_{name}", True) and labels[name]
            for name in ("save", "save_and_continue", "save_and_add_another", "delete")
        }
        links = {} if self.is_version else self.object_links(obj)
        if not shows["delete"]:
            links["delete_url"] = None
        context = {
            "title": labels[page] or "",
            "labels": labels,
            "object_name": name or (str(obj) if obj is not None else None),
            "intro": compat.add_intro(model_admin) if obj is None else "",
            # "confirm_cascade", "confirm_lockout" or "conflicts": questions rather than mistakes.
            **notices,
        }
        if self.is_version:
            context["object_name"] = None
        elif obj is not None and can_save:
            context["more_buttons"] = model_admin.get_object_buttons(request, obj)
        elif obj is None:
            context["more_buttons"] = model_admin.get_add_buttons(request)
        return self.render(
            "form.html",
            status=200 if self.is_version else status,
            **context,
            is_version=self.is_version,
            live=live.follow_object(self, obj, compat.flatten_fieldsets(fieldsets)),
            original=obj,
            form=form,
            form_media=form_media,
            # Also for the boxes of other files, which can be dropped too.
            has_pictures=any(
                pictures.is_gallery(inline) or formset.is_multipart()
                for inline, formset in formsets
            )
            or form.is_multipart(),
            files_limit=pictures.files_limit(),
            fields_limit=pictures.fields_limit(),
            needs_load=needs_load,
            is_multipart=form.is_multipart()
            or any(formset.is_multipart() for _inline, formset in formsets),
            is_unsaved=status != 200,
            opened=json.dumps(self.opened) if self.opened and can_save else "",
            opened_field=conflicts.FIELD,
            can_list=extra.get("can_list", True)
            and (self.is_version or model_admin.has_view_or_change_permission(request)),
            has_errors=has_errors,
            problems=self.problems(sections),
            stray_errors=self.stray_errors(form, sections),
            above=above,
            tabs=tabs,
            below=below,
            can_save=can_save,
            is_copy=self.is_copy,
            can_copy=obj is not None and can_save and model_admin.save_as,
            offers_save=can_save and shows["save"],
            can_add=shows["save_and_add_another"]
            and bool(compat.add_view_allowed(model_admin, request)),
            can_continue=shows["save_and_continue"]
            and (can_save if obj else model_admin.has_change_permission(request)),
            list_url=self.list_url,
            to_field=self.to_field,
            offers_delete="_deletable" in request.GET,
            popup_var=compat.POPUP_VAR,
            to_field_var=compat.TO_FIELD_VAR,
            source_model_var=compat.SOURCE_MODEL_VAR,
            source_model=request.POST.get(
                compat.SOURCE_MODEL_VAR, request.GET.get(compat.SOURCE_MODEL_VAR)
            ),
            **links,
        )

    @staticmethod
    def problems(sections):
        """Links to each field that needs attention, in page order."""
        found = []
        for section in sections:
            items = section.items if section.kind == "inline" else [section]
            if (
                section.kind == "inline"
                and section.formset.is_bound
                and section.formset.non_form_errors()
            ):
                target = f"{section.formset.prefix}-group"
                found.append((plain(section.label), target))
            for index, item in enumerate(items, start=1):
                if section.kind == "inline" and item.form.non_field_errors():
                    found.append((f"{plain(section.label)} {index}", item.row_id))
                fieldsets = item.fieldsets if section.kind == "inline" else [item]
                for fieldset in fieldsets:
                    for row in (row for line in fieldset.lines for row in line):
                        if row.has_errors or row.lost_file:
                            label = row.label
                            if row.lost_file:
                                label = _("%s (choose the file again)") % plain(label)
                            if section.kind == "inline":
                                label = (
                                    f"{plain(section.label)} {index}: {plain(label)}"
                                )
                            found.append((label, row.target))
        return found

    @staticmethod
    def stray_errors(form, sections):
        """Errors on fields the page doesn't show, which would otherwise be lost."""
        shown = {
            row.name
            for section in sections
            if section.kind == "fieldset"
            for line in section.lines
            for row in line
            if row.bound is not None
        }
        return [
            (form.fields[name].label or name, errors)
            for name, errors in form.errors.items()
            if name in form.fields and name not in shown
        ]

    def key_of(self, obj):
        """The key it's stored under. One that was typed may be another object's."""
        return obj.pk if self.stored_pk is None else self.stored_pk

    def action_buttons(self, obj):
        if self.request.method == "POST":
            # This one holds what was typed, but actions work on what's stored.
            obj = self.model_admin.get_object(self.request, str(self.key_of(obj)))
            if obj is None:
                return []
        return actions.buttons(self, "object", obj)

    def own_links(self, obj):
        """The project's links. Those to its pages for this object bring the list along."""
        start = self.url("changelist") + f"{compat.quote(self.key_of(obj))}/"
        for label, url, *more in self.model_admin.get_object_links(self.request, obj):
            if str(url).startswith(start) and "?" not in str(url):
                url = self.with_list_state(url)
            yield (label, url, *more)

    def object_links(self, obj):
        if obj is None:
            return {}
        key = compat.quote(self.key_of(obj))
        can_delete = self.model_admin.has_delete_permission(self.request, obj)
        return {
            "actions": [] if self.is_popup else self.action_buttons(obj),
            "links": [] if self.is_popup else as_links(self.own_links(obj)),
            "history_url": self.with_list_state(self.url("history", key)),
            "delete_url": self.with_list_state(self.url("delete", key))
            if can_delete
            else None,
            "site_object_url": self.model_admin.get_view_on_site_url(obj),
        }
