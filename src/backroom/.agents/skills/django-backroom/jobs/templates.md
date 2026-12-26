# Add to a page with a template

First see if it takes one:

| Wanted | Without a template |
| --- | --- |
| A link above a list or form | `get_list_links()`, `get_object_links()` |
| A button that saves and then does more | `get_object_buttons()` and `response_change()` |
| A button that does something to the object | `object_actions`, in `jobs/recipes.md` |
| Something computed among the fields | A method in `readonly_fields` |
| A warning about one object | `messages.warning()` in `change_view()`, only when `request.method == "GET"`. It's at the top of the page. To have it right above the form, use the block `above` |
| Without *Save* or *Delete* | `show_save`, `show_delete` and so on in `extra_context` |
| Logo, colours, menu, figures | `jobs/brand.md`, or `HOME` in `jobs/recipes.md` |

## Write one

1. **Pick the file by how far it should reach.** The first that exists wins, and they build on each
   other:

   | File, in a `templates` folder | For |
   | --- | --- |
   | `backroom/shop/order/form.html` | One model: app label, then the model's name in lower case |
   | `backroom/shop/form.html` | Every model of an app |
   | `backroom/form.html` | The whole admin. If an app has it, list the app above `"backroom"` |

2. **Extend ours and fill one block.** Never copy the rest of the page:

   ```html+django
   {# shop/templates/backroom/shop/order/form.html #}
   {% extends "backroom/form.html" %}
   {% block above %}
     {% if original.shipped %}<div class="br-message"><p>This order has left the warehouse.</p></div>{% endif %}
   {% endblock %}
   ```

3. **Keep `{{ block.super }}`** in `head`, `links`, `sidebar`, `fields` and `buttons`, unless you mean
   to replace what's there.

Nothing is registered or named on the `ModelAdmin`.

## Which block

| Where it should appear | Template | Block |
| --- | --- | --- |
| Every page, above everything | `base.html` | `notice` |
| `<head>`, every page | `base.html` | `head` |
| In the sidebar | `base.html` | `sidebar` |
| Home page, around the figures, models or recent changes | `index.html` | `dashboard`, `models`, `recent` |
| Beside a list's heading, over its search, under its table | `list.html` | `links`, `above`, `below` |
| Beside a form's heading, over the form, after it | `form.html` | `links`, `above`, `below` |
| Among the fields, beside *Save* | `form.html` | `fields`, `buttons` |
| On the page that asks before deleting | `delete.html` and `delete_selected.html` | `above` |
| Over the history | `history.html` | `above` |
| On the log-in page | `login.html` | `above`, `fields`, `buttons`, `below` |
| A page of your own for people who may be logged out: `docs/guides/apps.md` | `card.html` | `heading`, `card` |

There are no others. Rows of a list, single fields and what's in an opened row take an option.

- **A form of your own goes in `above` or `below`.** `fields` and `buttons` are inside the
  object's form, and HTML doesn't allow a form in a form.
- A form's template is also for adding, where `original` is `None`, and for pop-ups, where
  `is_popup` is true.
- A list's `above` and `below` are redrawn with each search, so `cl.queryset` there is always what
  was found.
- More variables: `extra_context`, as in Django. Set it in `changelist_view()` or `change_view()`
  and call `super()`.

## From one of Django's templates

| Django's block | Ours |
| --- | --- |
| `object-tools-items` | `links` in `list.html` or `form.html` |
| `form_top`, `field_sets`, `inline_field_sets`, `after_related_objects` | `fields` in `form.html` |
| `submit_buttons_bottom` | `buttons` in `form.html` |
| `result_list`, `pagination` | `above` or `below` in `list.html` |
| `extrahead`, `extrastyle` | `head` |
| Anything in `base_site.html` | Settings, or `notice` in `base.html` |

Copy what's in the block, not the page around it. Once `backroom/shop/order/form.html` exists,
Backroom draws that form, and `admin/shop/order/change_form.html` isn't used any more. A method such
as `render_change_form()` still keeps it with Django: move that code, then set `django_pages = []`.

## Check

`manage.py check`, then the page as someone who may only view, the page to add an object, and the
form with a mistake. More examples: `docs/guides/templates.md`.
