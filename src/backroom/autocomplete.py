from django.apps import apps
from django.core.exceptions import FieldDoesNotExist, PermissionDenied
from django.http import Http404, JsonResponse
from django.views import View

from . import compat


class AutocompleteView(View):
    """
    Search the objects a relation can point to, using the related
    ``ModelAdmin``'s own queryset, search fields and view permission.
    """

    http_method_names = ["get", "head", "options"]
    site = None
    page_size = 20

    def get(self, request):
        field, model_admin = self.resolve(request)
        key = getattr(field, "target_field", field.remote_field.model._meta.pk).attname
        if not model_admin.has_view_permission(request):
            raise PermissionDenied
        if not model_admin.to_field_allowed(request, key):
            # A code that's kept out of the admin, for example.
            raise PermissionDenied
        queryset = model_admin.get_queryset(request).complex_filter(
            field.get_limit_choices_to()
        )
        queryset, duplicates = model_admin.get_search_results(
            request, queryset, request.GET.get("term", "")
        )
        if duplicates:
            queryset = queryset.distinct()
        if not queryset.ordered:
            queryset = queryset.order_by("pk")
        page, has_more = self.page(model_admin, queryset)
        if has_more and request.GET.get("page", "1") == "1":
            page = self.put_exact_first(request, model_admin, queryset, page)
        names = [str(model_admin.get_lookup_label(obj)) for obj in page]
        return JsonResponse(
            {
                "results": [
                    {
                        "id": str(getattr(obj, key)),
                        # Two of the same name can't be told apart without it.
                        "text": f"{name} (#{obj.pk})"
                        if names.count(name) > 1
                        else name,
                    }
                    for obj, name in zip(page, names)
                ],
                "pagination": {"more": has_more},
            }
        )

    def put_exact_first(self, request, model_admin, queryset, page):
        """
        "Olives" is what someone wants who types it, however many names contain it. It
        comes again on its usual page.
        """
        term = request.GET.get("term", "").strip()
        field = str(model_admin.get_search_fields(request)[0]).lstrip("^=@")
        if not term or "__" in field or field == "pk":
            return page
        exact = list(queryset.filter(**{f"{field}__iexact": term})[:5])
        return [*exact, *(obj for obj in page if obj not in exact)]

    def page(self, model_admin, queryset):
        """A page of results, without counting all of them as a paginator would."""
        number = self.request.GET.get("page", "")
        paginator = None
        if compat.own_paginator(model_admin):
            paginator = model_admin.get_paginator(
                self.request, queryset, self.page_size
            )
        # One that counts in another way than by page number has no such method.
        if hasattr(paginator, "get_page"):
            page = paginator.get_page(number)
            return list(page), page.has_next()
        # Nobody scrolls that far, and databases refuse numbers with 20 digits.
        number = int(number) if number.isdecimal() and len(number) < 10 else 1
        start = (max(number, 1) - 1) * self.page_size
        query = queryset.query
        if (
            not start
            and query.can_filter()
            and not (query.combinator or query.distinct_fields)
        ):
            # With few matches in a big table, a database may read all of it in order until
            # it has a whole page. So look for them in any order first, and if they fit on
            # one page, only those need sorting.
            keys = list(
                queryset.order_by().values_list("pk", flat=True)[: self.page_size + 1]
            )
            if len(keys) <= self.page_size:
                return list(queryset.filter(pk__in=keys)) if keys else [], False
        found = list(queryset[start : start + self.page_size + 1])
        return found[: self.page_size], len(found) > self.page_size

    def resolve(self, request):
        """Find the relation, refusing anything not reachable from the admin."""
        try:
            source = apps.get_model(request.GET["app_label"], request.GET["model_name"])
            field = source._meta.get_field(request.GET["field_name"])
            related = field.remote_field.model
        except (KeyError, LookupError, FieldDoesNotExist, AttributeError) as error:
            raise PermissionDenied from error
        model_admin = compat.searchable_admin(self.site, related, request)
        if model_admin is None:
            raise Http404
        return field, model_admin
