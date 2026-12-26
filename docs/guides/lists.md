# Lists

People spend most of their day in a list: finding the order that's late, checking what's in
it, marking it as shipped. In Django's admin that means opening each one. Here a list can
answer more by itself:

- [Labels in colour](#coloured-labels) show at a glance what needs attention.
- [A row opens in place](#rows-that-open), to look at an order's lines and go on.
- [Filters](#filters) sit above the table, say what they're set to, and can take a range, several
  choices or a search.
- [A button on the row](actions.md) does the usual next step.
- Rows [change by themselves](live.md) when a colleague changes them.

What you have already works without a change. A list page comes from the options you know:
{attr}`~django.contrib.admin.ModelAdmin.list_display`,
{attr}`~django.contrib.admin.ModelAdmin.search_fields`,
{attr}`~django.contrib.admin.ModelAdmin.list_filter`,
{attr}`~django.contrib.admin.ModelAdmin.date_hierarchy` and so on. The
[reference](../reference/modeladmin.md#lists) has all of them.

![A list of products with a search box, filters and sorted columns](../_static/screenshots/list.webp)

## Columns

Columns show values the way Django's admin does, with these differences:

- A column of links or images you built with {func}`~django.utils.html.format_html`
  stays as you wrote it.
- Boolean columns have a tick or a cross, and also the word for screen readers.
- A table that's too wide scrolls sideways in its own frame. The buttons of
  [row actions](actions.md) stay in sight. On a phone they do if there's only one.

Keep the queries down as you would anywhere. Relations in `list_display` are fetched
along with the rows. For methods that reach further, set
{attr}`~django.contrib.admin.ModelAdmin.list_select_related` or override
{meth}`~django.contrib.admin.ModelAdmin.get_queryset`.

### A picture in a row

A small picture says faster than a name which house or product it is. It's a method, as in Django's
admin:

```python
from django.utils.html import format_html


class HomeAdmin(admin.ModelAdmin):
    list_display = ["photo", "name", "city"]
    list_display_links = ["name"]

    @admin.display(description="Picture")
    def photo(self, home):
        if not home.picture:
            return None
        return format_html(
            '<img src="{}" alt="" width="60" height="40" loading="lazy">',
            home.picture.url,
        )
```

The empty `alt` is right here: the name is beside it, and a screen reader would say it twice. So that
tall and wide pictures get the same shape, add this to [a stylesheet of yours](styling.md):

```css
.br-table .field-photo img {
  object-fit: cover;
  border-radius: 4px;
}
```

A `style` attribute in the HTML would do the same, but a strict
[content security policy](deploying.md#content-security-policy) blocks it. If people upload photos straight from a camera,
have [small versions](pictures.md#small-versions) made, or the list loads megabytes for each row.

![A list of holiday homes with a picture, the price and the colour of each](../_static/screenshots/rentals.webp)

For tables with a million rows, see [what makes lists slow](../project/speed.md).

## Coloured labels

`status_labels` says which colour a value has. The value is then shown as a label: in the list,
in [an opened row](#rows-that-open), and on the object's page if it's read-only there:

```python
class OrderAdmin(admin.ModelAdmin):
    list_display = ["number", "customer", "status", "days_late"]
    status_labels = {
        "status": {"paid": "success", "packed": "info", "overdue": "danger"},
        "days_late": lambda days: "warning" if days > 7 else None,
    }
```

Keys are names from `list_display`, methods included. Values are what's stored or what the
method returns, not what the list shows for it. With a dictionary, every value is a label, and
those it doesn't mention are `"neutral"`. A function gets the value and returns a colour, or
`None` for plain text.

The colours are `"neutral"`, `"info"`, `"success"`, `"warning"` and `"danger"`. They suit the
light and the dark theme, and [`--br-success` and others](styling.md#variables) change them. The
text stays, so nobody depends on the colour.

(rows-that-open)=
## Rows that open

`row_details` gives each row an arrow that opens it, to look at an order's lines without
leaving the list:

```python
class OrderAdmin(admin.ModelAdmin):
    inlines = [OrderLineInline]
    row_details = ["shipper", "note", OrderLineInline]
```

![A list of orders with coloured labels. One order is open and shows its lines](../_static/screenshots/list-details.webp)

- A **name** is a field or method, as in `list_display`.
- An **inline** becomes a table to read, with the first 20 rows and a link to the others. It
  doesn't have to be one of `inlines`. Its ordering field, and fields with
  [secrets](access.md#secrets), are left out.
- A method that returns a [part of a home page](home-page.md), such as a `Table` or a chart,
  is drawn as that.

People only see inlines they may view, and links to objects they may view. Rows are fetched
when they're opened, so the list doesn't get slower. For what depends on the object or the
user, write `get_row_details(self, request, obj)`, which returns such a list.

An open row [stays up to date](live.md) like the rest of the list.

## Editing in the list

{attr}`~django.contrib.admin.ModelAdmin.list_editable` works as in Django. Rows a user
may not change show plain values. Enter saves. With unsaved changes, you're asked before you
leave, sort, filter or run an action. If someone else changed the same value in the meantime,
the row says what's stored now, and saving again replaces it.

![A list of shippers whose phone numbers can be edited in place](../_static/screenshots/list-editable.webp)

## Filters

Every entry in `list_filter` becomes a dropdown above the list. Long ones get a box to
narrow down the choices. What's in use shows on the button and can be cleared from it.

![The filter for unit price is open, with boxes for the lowest and highest price](../_static/screenshots/list-filter.webp)

Your own `SimpleListFilter` classes work. If one already filters
before anyone has chosen something, such as "Active only", it's marked as being in use.

A filter with a `template` of its own is drawn with it if there's nothing to choose but "All", or if its
`choices()` aren't ordinary links, each with a `display` and a `query_string`. Those that are become a list in
Backroom's look. If the template adds something to them, such as a second link to leave a choice out, it's
missing: [check I001](../reference/checks.md#notes) names these filters. Scripts in such a
template work without `django.jQuery`, or not at all.

Many projects have such a filter with a box for text. It keeps working, and
[`TextFilter`](#a-box-for-text) does the same without a template.

To hide a filter, return `False` from its `has_output()`.

Where a dropdown doesn't fit, such as for a price, put one of these beside the name of the field:

```python
from backroom.filters import (
    AutocompleteFilter,
    DateRangeFilter,
    MultipleChoiceFilter,
    NumberRangeFilter,
    TextFilter,
)


class ProductAdmin(admin.ModelAdmin):
    list_filter = [
        ("status", MultipleChoiceFilter),
        ("supplier", AutocompleteFilter),
        ("unit_price", NumberRangeFilter),
        ("available_from", DateRangeFilter),
        ("description", TextFilter),
    ]
```

`AutocompleteFilter`
: Searches for a related object. The related `ModelAdmin` needs `search_fields`.
  Without them it's an ordinary dropdown. Only people who may view those objects can
  search them. An ordinary dropdown lists them for everyone, so keep that if people
  filter by something they may not view, such as users.

`MultipleChoiceFilter`
: Takes several choices, such as "open or packed". For fields with `choices`, relations,
  booleans and others whose values are few. Existing links such as `?status__exact=open`
  still work.

`NumberRangeFilter`, `DateRangeFilter`
: From, to, or both. The ends are included, and the last day counts in full for a field
  that also stores a time. A number has to fit the field, so "1.250" is refused for a
  price with two decimals.

`TextFilter`
: Finds text anywhere in the field, ignoring case. In a
  [rich text field](forms.md#rich-text) it looks at the text and not at the HTML tags.

(a-box-for-text)=
### A box for text

A `SimpleListFilter` with `template = "admin/input_filter.html"`, as in many recipes, becomes one line. Put it
beside the field:

```python
list_filter = [("customer__email", TextFilter)]
```

To name it differently, or to search exactly, subclass it:

```python
from django import forms


class NumberFilter(TextFilter):
    inputs = {"exact": lambda: forms.CharField(label="Number", required=False)}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.title = "invoice number"


class OrderAdmin(admin.ModelAdmin):
    list_filter = [("invoice__number", NumberFilter)]
```

The address changes with it, from `?email=ana` to `?customer__email__icontains=ana`. Links that people
have saved lead to the whole list.

### A filter of your own

Subclass `FormFilter` and map lookups to form fields:

```python
from django import forms

from backroom.filters import FormFilter


class StartsWithFilter(FormFilter):
    inputs = {
        "istartswith": lambda: forms.CharField(label="Starts with", required=False)
    }
```

Override `apply(queryset, values)` for a query that isn't simply those lookups, and
`summary()` for what the button says. `values` maps each lookup that was filled in to
its cleaned value.

## Bulk actions

Tick some rows and the actions appear. Actions are ordinary
[Django admin actions](inv:django:std:doc#ref/contrib/admin/actions), including those
that return a page of their own.

![Three ticked products, and a bar at the bottom that offers to publish them](../_static/screenshots/list-actions.webp)

:::{warning}
An action runs for everyone who can see the list, unless it names a permission. See
[](access.md#bulk-actions).
:::

For one object at a time, use a [row action](actions.md).

(trees)=
## Trees

A model whose rows are inside each other, with
[django-treebeard](https://django-treebeard.readthedocs.io/) or
[django-mptt](https://django-mptt.readthedocs.io/), gets a list that's a tree. There's nothing
to set: it's what `TreeAdmin`, `DraggableMPTTAdmin` and `MPTTModelAdmin` show in Backroom.

![An area is dragged from one park into another, and Undo brings it back](../_static/screenshots/tree-moving.webp)

- **Branches** load when they're opened, 100 rows at a time. The open ones stay open for as long
  as the browser's tab does.
- **To move a row,** drag it by its handle: between two rows, or onto one to put it inside. A
  closed branch opens when a row is held over it. With the keyboard, on a phone, or to go far,
  press the handle and choose the place.
- **It's saved at once,** with *Undo* in the message. A move goes into the history, and is
  refused if someone else has moved one of the rows since the page was drawn.
- **Searching, filtering or sorting** finds rows in the whole tree, and shows each with what
  it's inside of.

A tree with `node_order_by` (treebeard) or `order_insertion_by` (mptt) sorts itself. There, a row
can only go inside another one or to the top level. `MPTTModelAdmin` shows the tree without
handles, as in Django's admin. Use `DraggableMPTTAdmin` to move rows.

To move a row, someone needs the permission to change it and the row it goes into. If
`get_queryset()` hides a row, those inside it are shown at the top level, and nothing can be put next
to them.

If someone may change a row but not move it, say so with `has_move_permission()`. Making the parent
read-only in the form isn't enough, because dragging doesn't go through the form. The method can only
take the right away:

```python
class PlaceAdmin(TreeAdmin):
    def has_move_permission(self, request, obj=None):
        return request.user.has_perm("guide.add_place")
```

Moves go through the package: `move()` for treebeard, and the class's own `move_node()` for
mptt. A treebeard class with a `move_node()` or `try_to_move_node()` of its own keeps
[Django's list](packages.md#lists-that-stay-with-django), because Backroom doesn't call those.

## Counts

Django counts all objects as well as the ones that match. On a very large table, set
{attr}`~django.contrib.admin.ModelAdmin.show_full_result_count` to `False`, and give
the `ModelAdmin` a {attr}`~django.contrib.admin.ModelAdmin.paginator` that estimates.
But the page shows an estimate as if it were exact. To show no number at all, set
`show_result_count = False`.

Counts next to filter choices are off until someone turns them on. See
{attr}`~django.contrib.admin.ModelAdmin.show_facets`.
