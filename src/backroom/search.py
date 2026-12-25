"""The search box that covers every page and record."""

import json
import logging
from contextlib import nullcontext
from time import monotonic

from django.core.exceptions import PermissionDenied
from django.db import connections, transaction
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
        best, found = [], []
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
                shown, has_more = self.find(model_admin, term)
            except Exception:
                # Such as a foreign key in search_fields, or a database that's down. Its
                # own list fails as well, but the other models can still be searched.
                logger.exception("Can't search %s.", opts.label)
                found.append(self.failed(opts, group))
                continue
            finally:
                if monotonic() - before > SLOW:
                    slow[opts.label_lower] = before
            exact = [link for link in shown if link[0].lower() == term.lower()]
            others = [link for link in shown if link not in exact]
            results = [self.result(text, url, group) for text, url in exact + others]
            if has_more:
                results.append(self.more(opts, term, group))
            # What someone typed in full is most likely what they look for.
            if exact:
                best += results
            else:
                found += results
        return best + found

    def find(self, model_admin, term):
        """The names and addresses of the first records, and whether there are more."""
        request = self.request
        queryset = model_admin.get_queryset(request)
        connection = connections[queryset.db]
        # A query that fails would spoil the rest of a transaction, such as the one that
        # ATOMIC_REQUESTS opens.
        is_inside = connection.in_atomic_block
        with transaction.atomic(using=queryset.db) if is_inside else nullcontext():
            queryset, has_duplicates = model_admin.get_search_results(
                request, queryset, term
            )
            if has_duplicates:
                queryset = queryset.distinct()
            objects = list(queryset[: PER_MODEL + 1])
            shown = [
                obj
                for obj in objects[:PER_MODEL]
                if not changes.tells_secret(obj, model_admin)
            ]
            links = [
                (str(obj), self.framework.change_url(request, obj)) for obj in shown
            ]
        return [link for link in links if link[1]], len(objects) > len(shown)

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

    def failed(self, opts, group):
        """Instead of nothing, which would mean that there's no such record."""
        url = self.framework.reverse(f"{opts.app_label}_{opts.model_name}_changelist")
        text = _("The search failed here. Open the list")
        return self.result(text, url, group)

    def more(self, opts, term, group):
        url = self.framework.reverse(f"{opts.app_label}_{opts.model_name}_changelist")
        query = urlencode({compat.SEARCH_VAR: term})
        text = _("All %(name)s that match") % {"name": opts.verbose_name_plural}
        return self.result(text, f"{url}?{query}", group)
