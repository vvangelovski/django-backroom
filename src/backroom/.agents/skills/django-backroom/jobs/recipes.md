# Everyday recipes

Each is a plain attribute on the `ModelAdmin` that's there already, and Django's admin ignores
it. Copy the shape, change the names. Open the guide only for what the recipe doesn't cover.

| Someone wants | Set | Guide |
| --- | --- | --- |
| A status in colour | `status_labels` | `docs/guides/lists.md` |
| To look into a row without leaving the list | `row_details` | `docs/guides/lists.md` |
| To filter by a range, a text, several choices | `list_filter`, with `backroom.filters` | `docs/guides/lists.md` |
| A button for one object | `row_actions`, `object_actions` | `docs/guides/actions.md` |
| A link or button that isn't an action | `get_list_links()`, `get_object_links()`, `get_object_buttons()`, `get_add_buttons()` | `docs/reference/modeladmin.md` |
| One button to stand out, other words on buttons and headings, or none | `@action(primary=True)`, `page_labels` | `docs/guides/apps.md` |
| A long form in tabs | `"tab"` in a fieldset's `classes` | `docs/guides/forms.md` |
| A field that only matters sometimes | `conditional_fields` | `docs/guides/forms.md` |
| Formatted text | `rich_text_fields` | `docs/guides/forms.md` |
| Rows to drag, long or slow inlines | `ordering_field`, `per_page`, `lazy`, `tab` | `docs/guides/inlines.md` |
| Photos as a gallery, cropping, alternative texts | `gallery`, `picture_fields`, `thumbnail` | `docs/guides/pictures.md` |
| Figures and charts on the home page | `BACKROOM["HOME"]` | `docs/guides/home-page.md` |
| Pages that keep up with others | On already. `BACKROOM["LIVE"]` | `docs/guides/live.md` |
| How far an import is | `backroom.progress` | `docs/guides/progress.md` |
| Long work that ends with a file to fetch | A model for the file, `backroom.progress` | `docs/guides/long-jobs.md` |
| A PDF of an object, or of several | An action, with WeasyPrint | `docs/guides/pdf.md` |
| Notes by colleagues on any object | A small app with a mixin | `docs/guides/notes.md` |
| An export with other columns | A resource of django-import-export | `docs/guides/exports.md` |
| To import a supplier's price list | A resource that checks the file | `docs/guides/price-lists.md` |

## Lists

```python
from backroom.filters import DateRangeFilter, MultipleChoiceFilter


class OrderAdmin(admin.ModelAdmin):
    list_display = ["number", "customer", "status", "days_late"]
    # Keys are columns. Values are what's stored, not the label shown for it.
    # Colours: neutral, info, success, warning, danger.
    status_labels = {
        "status": {"open": "info", "shipped": "success", "refunded": "danger"},
        "days_late": lambda days: "warning" if days > 7 else None,
    }
    # Names as in list_display, or an inline class, which becomes a table to read.
    row_details = ["shipper", OrderLineInline]
    list_filter = [("status", MultipleChoiceFilter), ("ordered", DateRangeFilter)]
```

For what a row shows depending on the user, write `get_row_details(self, request, obj)`.
`AutocompleteFilter` needs `search_fields` on the related `ModelAdmin`.

## Buttons for one object

```python
from backroom.actions import action


class OrderAdmin(admin.ModelAdmin):
    row_actions = ["mark_shipped"]  # In the list.
    object_actions = ["mark_shipped", "refund"]  # On the object's page.

    @action(description="Mark as shipped", permissions=["ship"])
    def mark_shipped(self, request, obj):
        obj.status = "shipped"
        obj.save()
        self.log_change(request, obj, "Marked as shipped.")
        self.message_user(request, f"{obj} is marked as shipped.")

    @action(description="Refund", confirm="Refund this order?", danger=True)
    def refund(self, request, obj): ...

    def has_ship_permission(self, request, obj=None):
        is_open = obj is None or obj.status == "open"
        return is_open and self.has_change_permission(request, obj)
```

- **In a test,** the address is `reverse("admin:shop_order_action", args=["row", "mark_shipped", pk])`,
  or `"object"` for the button on the object's page. It takes a `POST`.
- The method gets one object, not a queryset. Bulk `actions` are Django's own.
- Without `permissions`, it needs the change permission. With `obj` in `has_ship_permission()`,
  the button is only there when it makes sense.
- Nothing reaches the history unless you call `log_change()`.
- A button to a page that exists already, such as one that asks first, is a link from
  `get_object_links()`. Call `super()` in it: packages add links there too.

## Forms and inlines

```python
class OrderLineInline(admin.TabularInline):
    model = OrderLine
    extra = 0
    autocomplete_fields = ["product"]
    ordering_field = (
        "position"  # An integer field. Name it in `fields` too, if that's set.
    )


class NoteInline(admin.StackedInline):
    model = Note
    extra = 0
    tab = True
    lazy = (
        True  # Loads when someone opens the tab. The first tab is open from the start.
    )
    per_page = 20  # Not together with ordering_field.


class OrderAdmin(admin.ModelAdmin):
    inlines = [OrderLineInline, NoteInline]
    fieldsets = [
        (None, {"fields": ["number", "customer", "status", "reason"]}),
        ("Delivery", {"classes": ["tab"], "fields": ["shipper", "shipped"]}),
    ]
    # Shows "reason" while the status is one of these. Use the stored values.
    conditional_fields = {"reason": {"status": ["refunded", "cancelled"]}}
    rich_text_fields = ["remarks"]
```

- **An inline of photos:** `gallery = True` shows a grid. `picture_fields = {"photo": {"alt":
  "alt_text", "focus": "focus", "ratios": ["free", "16:9"], "max_size": 2400}}` names the fields for
  the alternative text and for the point that matters (a `CharField` for `object-position`), the
  shapes to crop to, and the longest side. Leave out what the model doesn't have. It needs no
  migration by itself, and replaces upload widgets and sorting packages for this.
- **With `lazy` or `per_page`, the formset doesn't have all rows.** Before you set one, look for a
  `clean()` on the formset, and for totals in `save_related()` or `save_formset()`. Work totals out
  from the database.
- **A tab that's alone is open at once,** so its `lazy` rows load with the page. Give a fieldset
  before it the class `"tab"` too.
- `conditional_fields` holds on the server as well: what's sent for a hidden field is ignored. But it
  doesn't protect a value from being seen. Permissions do that.
- **Clean the HTML of `rich_text_fields`** before a page outside the admin shows it, with `nh3`.

## Home page

```python
# settings.py
BACKROOM = {"HOME": "shop.dashboard.home"}
```

```python
# shop/dashboard.py
from django.urls import reverse

from backroom.dashboard import Chart, Number, Table

from .models import Order


def home(request):
    if not request.user.has_perm("shop.view_order"):
        return []
    orders = reverse("admin:shop_order_changelist", current_app=request.current_app)
    waiting = Order.objects.filter(status="open").count()
    return [
        Number("Open orders", waiting, url=f"{orders}?status__exact=open"),
        Chart("Orders a month", ["May", "June"], {"Orders": [31, 28]}, kind="column"),
        Table(
            "Oldest",
            ["Order"],
            [[str(o)] for o in Order.objects.order_by("ordered")[:5]],
        ),
    ]
```

It runs each time the page opens and every 30 seconds while it's open, so keep it quick or cache
it. **Nothing checks permissions here for you.**

## Live updates

They need no code. After `queryset.update()` or raw SQL, nothing sends a signal, so with
`"LIVE": "stream"` tell open pages yourself: `backroom.live.changed(order)`, or the model for
any of them. With the default, `"poll"`, they find out within ten seconds anyway.

| Wanted | Set |
| --- | --- |
| Off for one model, such as a slow list | `live = False` on the `ModelAdmin` |
| Off everywhere | `BACKROOM = {"LIVE": False}` |
| At once instead of within ten seconds | `"LIVE": "stream"`, with ASGI: `docs/guides/instant-updates.md` |
