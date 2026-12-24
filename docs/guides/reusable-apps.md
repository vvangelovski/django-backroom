# Reusable apps

One `admin.py` can serve both admins. Options such as `row_actions` and
`conditional_fields` are plain attributes that Django's admin ignores. Filters from
`backroom.filters` also work there through the address, but have no box to type in, so
its sidebar only shows "All".

Those filters have to be imported. If your app should also work where Backroom isn't
used, ask first:

```python
from django.apps import apps

if apps.is_installed("backroom"):
    from backroom.filters import DateRangeFilter

    created = ("created", DateRangeFilter)
else:
    created = "created"


class TicketAdmin(admin.ModelAdmin):
    list_filter = ["status", created]
```

The same goes for the app's tests: `site_urls()` raises
{exc}`~django.core.exceptions.ImproperlyConfigured` where `"backroom"` isn't installed.

`try: import` isn't enough, because it also succeeds where the package is installed but
not in `INSTALLED_APPS`. For `row_actions`, use Django's `@admin.action`. Only
`confirm` and `danger` need [Backroom's](actions.md).
