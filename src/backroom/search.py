"""The search box that covers every page and record."""

import json
import logging
from time import monotonic

from django.core.exceptions import FieldError, PermissionDenied, ValidationError
from django.http import Http404, JsonResponse
from django.utils.http import urlencode
from django.utils.text import capfirst
from django.utils.translation import gettext as _
from django.views import View

from . import changes, compat, conf

PER_MODEL = 5

# Seconds. Without the SEARCH setting, a table that took longer than SLOW is left out for
# a while, and a search stops when it has taken ENOUGH. There's a link to the list instead.
SLOW = 0.7
ENOUGH = 1.5
WHILE = 1800
# When each model was slow, in this process.
slow = {}
logger = logging.getLogger("backroom")


class SearchView(View):
    framework = None
    http_method_names = ["get", "head", "options"]

    def get(self, request):
        term = request.GET.get("term", "").strip()
        results = self.pages(term)
        # One letter matches nearly everything, and is slow to look up.
        if len(term) > 1:
            results += self.records(term)
        response = JsonResponse({"results": results})
        response["Cache-Control"] = "private, no-store"
        return response

    @staticmethod
    def result(text, url, group, outside=False):
        target = json.dumps({"url": str(url), "outside": outside})
        return {"id": target, "text": str(text), "group": str(group)}

    def pages(self, term):
        context = self.framework.context(self.request)
        return [
            self.result(
                item["label"], item["url"], section["title"], item.get("outside", False)
            )
            for section in context["sidebar"]
            for item in section["items"]
            if term.lower() in str(item["label"]).lower()
        ]

    def records(self, term):
        request = self.request
        wanted = conf.get("SEARCH")
        labels = None if wanted is None else {label.lower() for label in wanted}
        found = []
        started = monotonic()
        for model, model_admin in compat.model_admins(self.framework.site):
            opts = model._meta
            if (
                (labels is not None and opts.label_lower not in labels)
                or not model_admin.get_search_fields(request)
                or not model_admin.has_view_or_change_permission(request)
            ):
                continue
            group = capfirst(opts.verbose_name_plural)
            before = monotonic()
            if labels is None and (
                before - started > ENOUGH
                or before - slow.get(opts.label_lower, -WHILE) < WHILE
            ):
                found.append(self.more(opts, term, group))
                continue
            if self.is_refused(model_admin):
                continue
            try:
                queryset, has_duplicates = model_admin.get_search_results(
                    request, model_admin.get_queryset(request), term
                )
                if has_duplicates:
                    queryset = queryset.distinct()
                objects = list(queryset[: PER_MODEL + 1])
            except (FieldError, TypeError, ValueError, ValidationError):
                # Such as a foreign key in search_fields. Its own list fails as well, but
                # the other models can still be searched.
                logger.exception("Can't search %s. Look at search_fields.", opts.label)
                continue
            if monotonic() - before > SLOW:
                slow[opts.label_lower] = before
            shown = [
                obj
                for obj in objects[:PER_MODEL]
                if not changes.tells_secret(obj, model_admin)
            ]
            for obj in shown:
                if url := self.framework.change_url(request, obj):
                    found.append(self.result(obj, url, group))
            if len(objects) > len(shown):
                found.append(self.more(opts, term, group))
        return found

    def is_refused(self, model_admin):
        """Whether the project keeps this user out of the list with a check of its own."""
        try:
            return bool(
                self.framework.refusal(
                    self.request, model_admin, "changelist", quietly=True
                )
            )
        except (Http404, PermissionDenied):
            return True
        except Exception:
            # It may need something that only its own page sends.
            logger.exception("Can't search %s.", model_admin.opts.label)
            return True

    def more(self, opts, term, group):
        url = self.framework.reverse(f"{opts.app_label}_{opts.model_name}_changelist")
        query = urlencode({compat.SEARCH_VAR: term})
        text = _("All %(name)s that match") % {"name": opts.verbose_name_plural}
        return self.result(text, f"{url}?{query}", group)
