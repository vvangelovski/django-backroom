# Moving over from django-unfold

[django-unfold](https://unfoldadmin.com/) has classes of its own: your `admin.py` inherits from
`unfold.admin.ModelAdmin`. Backroom uses Django's. So this move has one more step than
[the one from Django's admin](moving-over.md): your classes go back to being Django's, and the
options that Unfold added get another name or go.

We tried this with version 0.110 on Django 6.1. Another version may have options that aren't here.

## The steps

1. Work on a branch. As long as a class inherits from Unfold's, its form stays Unfold's page, with
   Unfold's look, and so does the home page. Lists are Backroom's already, but without what Unfold adds
   to them. So the two can't be compared side by side in one project. Keep the old version
   running somewhere, such as in staging, and compare with that.
2. [Install Backroom](moving-over.md#install).
3. In every `admin.py`, import from Django instead:

   | Unfold | Django |
   | --- | --- |
   | `unfold.admin.ModelAdmin`, `TabularInline`, `StackedInline` | The same names in `django.contrib.admin` |
   | `unfold.admin.GenericTabularInline`, `GenericStackedInline` | The same names in `django.contrib.contenttypes.admin` |
   | `unfold.decorators.display` | `django.contrib.admin.display` |
   | `unfold.decorators.action`, for bulk actions | `django.contrib.admin.action` |

   Most projects register `User` and `Group` again, for Unfold's forms. Delete that part, unless the
   class does something else as well.
4. Replace the options, with the tables below.
5. Remove `"unfold"` and everything that starts with `"unfold."` from `INSTALLED_APPS`. With it there,
   `admin.site` is Unfold's, and so is the home page.
6. [Switch](moving-over.md#switch) `admin.site.urls` to `site_urls(admin.site)`, and run
   `python manage.py check`.
7. Search the project for `unfold`. What's left is usually a template or a page of your own.

There's nothing to change in the database. Before you deploy, go through
[what else is different](moving-over.md#what-doesnt).

## Lists

| Unfold | Backroom |
| --- | --- |
| `@display(label={"paid": "success"})` | [`status_labels`](lists.md#coloured-labels) on the class, by the name of the column. The colours have the same names, but for `"primary"` |
| `@display(header=True)`, `@display(dropdown=True)` | A method that returns HTML with {func}`~django.utils.html.format_html` |
| `list_sections`, `TableSection` | [`row_details`](lists.md#rows-that-open), which takes an inline class for a table |
| `list_filter_submit`, `list_filter_sheet`, `list_fullwidth` | Delete them |
| `ordering_field` on a `ModelAdmin`, to drag the rows of a list | Nothing, except for [trees](lists.md#trees). `list_editable` with the number |
| `RangeDateFilter`, `RangeDateTimeFilter` | [`DateRangeFilter`](lists.md#filters) |
| `RangeNumericFilter`, `SliderNumericFilter` | `NumberRangeFilter` |
| `FieldTextFilter` | `TextFilter` |
| `AutocompleteSelectFilter` | `AutocompleteFilter` |
| `ChoicesCheckboxFilter`, `MultipleChoicesDropdownFilter`, `RelatedCheckboxFilter` and others that take several | `MultipleChoiceFilter` |
| `ChoicesDropdownFilter`, `RelatedDropdownFilter`, `ChoicesRadioFilter` and others that take one | Only the name of the field: all filters are dropdowns |
| A subclass of `TextFilter`, `DropdownFilter` or `RadioFilter` | A `SimpleListFilter` of Django's, or [a filter of your own](lists.md#a-filter-of-your-own) for text |

The parameters of these filters differ, so bookmarks of a filtered list stop working.

## Forms and inlines

| Unfold | Backroom |
| --- | --- |
| `"tab"` in a fieldset's `classes`, `tab = True` on an inline | The same |
| `conditional_fields = {"reason": "status == 'paid'"}` | [A dictionary](forms.md#fields-that-appear-when-needed) instead of a script: `{"reason": {"status": "paid"}}`. It counts on the server too: what's hidden isn't saved |
| `WysiwygWidget` | [`rich_text_fields`](forms.md#rich-text). Look at a few stored texts before you save them |
| `ordering_field` on an inline | [The same](inlines.md#rows-that-can-be-dragged). Delete `hide_ordering_field`: the number isn't shown |
| `per_page` on an inline | [The same](inlines.md#many-rows), but not together with `ordering_field` |
| `collapsible`, `show_title`, `show_count` | Delete them. The number of rows is shown |
| `compressed_fields`, `warn_unsaved_form` | Delete them. It always asks before unsaved changes are lost |
| `readonly_preprocess_fields` | A method in `readonly_fields` |
| Other widgets from `unfold.widgets` and `unfold.contrib.forms` | Delete them. Django's get Backroom's look |
| Inlines inside inlines, inlines without a relation, datasets | Nothing |

## Buttons

Unfold's actions get the ID of the object and have an address of their own. Backroom's get the object,
and only run when a button is pressed, never by opening a link.

| Unfold | Backroom |
| --- | --- |
| `actions_row` | [`row_actions`](actions.md) |
| `actions_detail` | [`object_actions`](actions.md) |
| `actions_submit_line` | [`get_object_buttons()` and `response_change()`](../reference/modeladmin.md#links-and-buttons) |
| `actions_list` | [`get_list_links()`](../reference/modeladmin.md#links-and-buttons) with a page from `get_urls()` |
| `dialog` | `confirm="…"`, or [an action that answers with a form](actions.md#what-happens-next) |

```python
# Unfold
actions_detail = ["ship"]


@action(description="Ship", url_path="ship", permissions=["change"])
def ship(self, request, object_id):
    Order.objects.get(pk=object_id).ship()
    return redirect("admin:shop_order_change", object_id)


# Backroom
object_actions = ["ship"]


@action(description="Ship", permissions=["change"])  # from backroom.actions
def ship(self, request, obj):
    obj.ship()
```

**Look at each `permissions`.** Unfold only checks what's named there. Without any, Backroom asks for the
change permission. A name with a dot in it, such as `"shop.ship_order"`, is `"ship"` here.
[Who may use it](actions.md#who-may-use-it)

## Settings

| `UNFOLD` | Instead |
| --- | --- |
| `SITE_TITLE`, `SITE_HEADER`, `SITE_URL` | `admin.site.site_title`, `site_header` and `site_url` |
| `SITE_LOGO`, `SITE_ICON` | [`LOGO`](../reference/settings.md#logo), one for light and dark |
| `COLORS` | [`ACCENT`](../reference/settings.md#accent), one colour. For more, [variables](styling.md#variables) |
| `STYLES`, `SCRIPTS` | [`STYLES`](../reference/settings.md#styles). A script goes in [a template](templates.md#every-page) |
| `SIDEBAR["navigation"]` | [`SIDEBAR`](../reference/settings.md#sidebar). `link` is `url`, and `permission` takes a permission or the path of a function |
| `DASHBOARD_CALLBACK` and `templates/admin/index.html` | [`HOME`](home-page.md): a function that returns the parts of the page |
| `ENVIRONMENT` | [`ENVIRONMENT`](../reference/settings.md#environment), which is the text and not a function |
| `COMMAND` | Nothing to set. Ctrl K [searches](search.md) every model with `search_fields` |
| `TABS`, `SHOW_LANGUAGES`, `SITE_DROPDOWN` | Nothing. Put the pages in the menu |

Icons have [other names](look.md#icons): Unfold's are Material Symbols, Backroom's are Lucide.

## Templates and pages of your own

- Templates in `templates/admin/` that extend Unfold's aren't used any more.
  [How to extend ours](templates.md)
- A page with `UnfoldModelAdminViewMixin` becomes an ordinary view in `get_urls()`, with a template that
  extends [`backroom/base.html`](templates-and-scripts.md#pages-of-your-own).
- Unfold's `{% component %}` tags don't exist here. Tables, figures and charts are
  [parts of a home page](home-page.md).

Packages such as django-import-export need no classes of Unfold's any more: use the package's own.
[Which ones Backroom has pages for](packages.md)
