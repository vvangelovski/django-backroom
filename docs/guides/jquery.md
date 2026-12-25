# An admin with a lot of jQuery

Backroom's pages don't load Django's admin scripts, and jQuery is one of them. So a script that
begins with `django.jQuery(…)` stops. There are three ways out. Take the first that fits, for each script:

1. **You don't need it any more.** Showing and hiding fields, looking things up, dragging rows, tabs
   and filling in slugs are [options of a `ModelAdmin`](../reference/modeladmin.md).
2. **Rewrite it,** if it's a few lines. `document.querySelector()` and `addEventListener()` do
   most of what jQuery is used for, and a [Stimulus controller](templates-and-scripts.md#scripts) keeps
   working when Turbo changes the page.
3. **Bring jQuery along,** if there's too much to rewrite now.

If it's thousands of lines that build a large part of a form, leave that form to Django with
[`django_pages = ["form"]`](moving-over.md#pages-with-templates-of-your-own), and use Backroom for the rest.

## Bring jQuery along

Put a copy of [jQuery](https://jquery.com/) in your static files. Django's own copy goes away once you
[stop using its admin](moving-over.md#leaving-djangos-admin-for-good). A second file gives it the name that
your scripts expect:

```js
// shop/static/shop/django-jquery.js
window.django = { ...window.django, jQuery: window.jQuery.noConflict(true) };
```

```python
class OrderAdmin(admin.ModelAdmin):
    class Media:
        js = [
            "shop/jquery.min.js",
            "shop/django-jquery.js",
            "shop/order.js",
        ]
```

Pages with such scripts load in full, so `$(document).ready()` runs each time.

(what-has-the-same-name)=
## What has the same name

These are as in Django's admin, and stay so:

| Selector | What it is |
| --- | --- |
| `[name="status"]`, `[name="lines-0-price"]` | The field that's sent |
| `#id_status`, `#id_lines-0-price` | The box that people type in |
| `.field-status` | Around a field in a form, its cell in the table of an inline and in a list |
| `#lines-group` | An inline. `lines` is the prefix of its formset |
| `#id_lines-TOTAL_FORMS` | How many rows there are |
| `.column-status` | The heading of a column in a list |
| `body.app-shop.model-order` | Pages of one model |
| Your own `classes` in `fieldsets` | On the fieldset |

And these are different:

| In Django's admin | Here |
| --- | --- |
| `.form-row` | [`.br-field`](styling.md#classes) |
| `.readonly` | `.br-value` |
| `#lines-0`, a row of an inline | `#lines-0-row` |
| `.submit-row` | `.br-form-buttons` |
| `.file-upload a`, the stored file | `.br-file a` |
| `.inline-group` | `.br-inline` |
| `#changelist-form`, `#result_list` | The table is `.br-table`. A search replaces it without loading the page |
| `.empty-form` | In a `<template>`, so a selector doesn't find it |
| `#id_group` is the `<select>` of a field in `autocomplete_fields` | `#id_group` is the text box. **For the value, use `[name="group"]`** |

## Events

- jQuery's `.trigger("change")` only reaches handlers that were added with jQuery. Backroom doesn't use
  it, so after changing a value, send an event of the browser's:
  `field.dispatchEvent(new Event("change", { bubbles: true }))`.
- `formset:added` and `formset:removed` are sent as in Django 4.1 and later. The row is
  `event.target`, and the inline's prefix `event.detail.formsetName`. Scripts for an older Django expect the
  row as the second argument.
- A field with a search box shows what its hidden `<select>` holds. To choose something from a script, tell it:

  ```js
  const select = document.querySelector("select[name=customer]");
  select.replaceChildren(new Option("Harbour Café", 12, true, true));
  select.dispatchEvent(new Event("backroom:options"));
  select.dispatchEvent(new Event("change", { bubbles: true }));
  ```
