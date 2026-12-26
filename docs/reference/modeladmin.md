# `ModelAdmin` options

Everything in Django's documentation of {class}`~django.contrib.admin.ModelAdmin`
works, unless this page says otherwise.

## Added by Backroom

These are plain attributes. Django's admin ignores them.

`conditional_fields`
: `{field: {other_field: value or [values]}}`. Shows a field while others have certain
  values. Also on inlines. [Guide](../guides/forms.md#fields-that-appear-when-needed)

`rich_text_fields`
: Names of text fields that get an editor and store HTML. Also on inlines.
  [Guide](../guides/forms.md#rich-text)

`row_actions`, `object_actions`
: Names of methods to offer as buttons for one object, in the list or on its page.
  [Guide](../guides/actions.md)

`page_labels`, `get_page_labels(request, obj=None)`
: Other words for the heading, buttons and links of the list and the form, or `None` to leave one out.
  [Guide](../guides/apps.md#words)

`status_labels`
: Colours for values, by column. [Guide](../guides/lists.md#coloured-labels)

`row_details`, `get_row_details(request, obj)`
: What a row of the list shows when it's opened. [Guide](../guides/lists.md#rows-that-open)

`icon`
: The name of an icon for the sidebar and the home page. [Guide](../guides/look.md#icons)

`"tab"` in a fieldset's `classes`
: Puts it in a tab. [Guide](../guides/forms.md#tabs-and-folded-sections)

`ordering_field`
: Inlines only. An integer field that stores each row's place, so rows can be dragged.
  [Guide](../guides/inlines.md#rows-that-can-be-dragged)

`per_page`
: Inlines only. How many rows to show at a time.
  [Guide](../guides/inlines.md#many-rows)

`lazy`
: Inlines only. `True` loads the rows when someone opens the inline.
  [Guide](../guides/inlines.md#rows-that-load-when-opened)

`tab`
: Inlines only. `True` puts the inline in a tab.

`gallery`
: Inlines only. `True` shows them as a grid of pictures. [Guide](../guides/pictures.md#a-gallery)

`picture_fields`
: `{field: {option: value}}`, with any of `alt`, `focus`, `ratios`, `max_size` and `edit`: what the
  editor offers for a picture. Also on inlines.
  [Guide](../guides/pictures.md#what-the-editor-offers)

`thumbnail`
: The name of a field, property or method that gives a small version of a picture. Also on inlines.
  [Guide](../guides/pictures.md#small-versions)

`secret_fields`
: Names of fields whose values must not appear in the history or in a warning about
  someone else's change. The search box doesn't show a record that is named by one. Also on inlines. [Guide](../guides/access.md#secrets)

`unrecorded_fields`
: Names of fields whose values are left out of the history, and nothing else. For personal data. Also on
  inlines. [Guide](../guides/access.md#personal-data-in-the-history)

`show_result_count`
: `False` hides how many objects a list has.
  [Guide](../guides/lists.md#counts)

`live`
: `False` turns off [live updates](../guides/live.md) for this model.

`django_pages`
: Which pages to leave to Django: any of `"list"`, `"form"`, `"delete"` and `"history"`.
  Without it, those with a template of your own. `[]` leaves none.
  [Guide](../guides/moving-over.md#pages-with-templates-of-your-own)

Except for `get_row_details()` and `get_page_labels()`, there are no `get_*()` methods for these. A property doesn't work for all of
them: the system checks read `conditional_fields`, `status_labels`, `row_actions` and `object_actions` from the class,
and fail or complain.

(moving)=
### Trees

`has_move_permission(request, obj=None)`
: Whether someone who may change a row of a tree may also move it. Without this method, they may.
  [Guide](../guides/lists.md#trees)

(lookups)=
### Look-ups

`get_lookup_label(obj)`
: What the search boxes of other forms and filters call this object. The default is
  `str(obj)`. Values that are only shown, the name beside a raw ID and the results of Ctrl K are always `str(obj)`.
  [Guide](../guides/forms.md#choosing-related-objects)

### Links and buttons

Four methods add links and buttons that aren't [actions](../guides/actions.md). Call
`super()` when you override one, because [packages](../guides/packages.md) use them too.

`get_list_links(request)`
: `(label, address)` pairs to show above the list. A dictionary of HTML attributes can
  follow, such as `("Reject", url, {"class": "br-button-danger-quiet", "target": "_blank"})`.

`get_object_links(request, obj)`
: The same, to show above an object's form.

`get_object_buttons(request, obj)`
: `(name, label)` pairs for buttons that save the form and then do something else. The name
  is in `request.POST` when Django calls `response_change()`.

`get_add_buttons(request)`
: The same for the page to add an object. The name is in `request.POST` when Django calls `response_add()`.

```python
class OrderAdmin(admin.ModelAdmin):
    def get_list_links(self, request):
        return [*super().get_list_links(request), ("Price list", "/prices.pdf")]

    def get_object_buttons(self, request, obj):
        return [*super().get_object_buttons(request, obj), ("_print", "Save and print")]

    def response_change(self, request, obj):
        if "_print" in request.POST:
            return redirect("invoice", obj.pk)
        return super().response_change(request, obj)
```

## Lists

| Option | |
| --- | --- |
| `list_display`, `list_display_links`, `list_editable`, `sortable_by`, `ordering` | Work |
| `list_filter`, `show_facets`, `search_fields`, `search_help_text`, `date_hierarchy` | Work |
| `list_per_page`, `list_max_show_all`, `show_full_result_count`, `list_select_related` | Work |
| `paginator` | Works if it goes by page number: `count`, `num_pages` and `page()`. One with cursors needs its own template, so the list stays Django's |
| `actions`, `action_form`, `preserve_filters`, `empty_value_display` | Work |
| `actions_on_top`, `actions_on_bottom` | No effect. The actions and the count appear when rows are ticked |
| `actions_selection_counter` | `False` takes away "Select all" for every page, as in Django |

## Forms

| Option | |
| --- | --- |
| `fields`, `fieldsets`, `exclude`, `form`, `readonly_fields`, `formfield_overrides` | Work |
| `autocomplete_fields`, `raw_id_fields`, `radio_fields`, `filter_horizontal`, `filter_vertical`, `prepopulated_fields` | Work. `filter_vertical` looks the same as `filter_horizontal` |
| `save_as`, `save_as_continue`, `view_on_site`, `inlines` | Work |
| `save_on_top` | No effect. The buttons are always in sight |
| Fieldset `classes` | `collapse` works, `tab` is ours. `wide` has no effect |

## Inlines

| Option | |
| --- | --- |
| `model`, `fk_name`, `formset`, `form`, `fields` and other form options | Work |
| `extra`, `min_num`, `max_num`, `can_delete`, `show_change_link`, `verbose_name`, `verbose_name_plural`, `classes` | Work. A `gallery` doesn't use `extra` |
| `template` | Only decides between a table and blocks: a table if its name has "tabular" in it |

## Methods

All of the `get_*()`, `has_*_permission()`, `save_*()`, `delete_*()`, `response_*()`,
`formfield_for_*()` and `log_*()` methods are called where Django calls them.

Views can be overridden, and `super()` leads to Backroom's page:

```python
def change_view(self, request, object_id, form_url="", extra_context=None):
    audit(request, object_id)
    return super().change_view(
        request, object_id, form_url, {"show_delete": False, **(extra_context or {})}
    )
```

This holds for `changelist_view()`, `add_view()`, `change_view()`, `changeform_view()`,
`delete_view()` and `history_view()`. Use `super()`, not `admin.ModelAdmin.change_view(self,
...)`, which leads to Django's page. In `extra_context`, these have a meaning:

| Name | |
| --- | --- |
| `title` | Replaces the heading. On the form, the object's name is then below it |
| `subtitle` | A line below the heading, instead of the object's name. `None` leaves both out |
| `show_save`, `show_save_and_continue`, `show_save_and_add_another`, `show_delete` | `False` hides that button. With `save_as`, *Save as new* takes the place of *Save and add another*, so it's hidden with it |

Anything else reaches the template, for when you [extend it](../guides/templates.md).
`context_data["cl"]` of the list's response is Django's `ChangeList`.

## Templates

The options that name a template, such as `change_form_template`, and
`render_change_form()` and `render_delete_form()`, belong to Django's pages. If you use one,
that page is [left to Django](../guides/moving-over.md#pages-with-templates-of-your-own).
`popup_response_template` has no effect.

## `Media`

Your stylesheets and scripts are loaded. Files of Django's own admin, such as
`admin/js/core.js`, are left out. Pages with scripts of yours load in full, unless the
scripts [say that they don't need it](../guides/templates-and-scripts.md#scripts).
