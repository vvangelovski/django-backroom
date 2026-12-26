# Changing our templates

It works as with any Django template: put a file with the right name in a `templates`
folder, extend ours, and fill in a block. What's new is that the file can be for the
whole admin, one app or one model.

```html+django
{# shop/templates/backroom/shop/order/form.html #}
{% extends "backroom/form.html" %}
{% block above %}
  <p>Orders are packed at 3 pm. Call the warehouse to change one after that.</p>
{% endblock %}
```

That's all. The form for orders now has a line above its fields, and other forms stay as
they were. Nothing has to be registered or named on the `ModelAdmin`.

Before you write one, see if [an option does it](#without-a-template). Options are less
work, and they also reach places that a template doesn't, such as the rows of a list.

## Where the file goes

Backroom takes the first of these that exists, as Django does with its own admin's:

| File | For |
| --- | --- |
| `templates/backroom/shop/order/form.html` | The model `Order` in the app `shop` |
| `templates/backroom/shop/form.html` | Every model in the app `shop` |
| `templates/backroom/form.html` | The whole admin |

The names are the app's label and the model's name in lower case. The page for one model
can be `list`, `form`, `delete`, `delete_selected` or `history`. An app has an `index`
too, which is its page with its models.

The folder `templates` is an app's own, or your project's from {setting}`TEMPLATES`. **For
the whole admin, the file has the same name as ours**, so an app that has it must be
listed above `"backroom"` in {setting}`INSTALLED_APPS`. For an app or a model the order
doesn't matter.

They build on each other. If `backroom/shop/order/form.html` extends `backroom/form.html`
and your project has one of those too, the page has the additions of both.

`{{ block.super }}` keeps what was in the block. Leave it out to replace that.

## Every template and block

These blocks keep their names and places between versions, and a test in Backroom holds us
to it. There are few, so that we can keep that promise.

| Template | Block | Where |
| --- | --- | --- |
| `backroom/base.html` | `head` | [At the end of `<head>`, on every page](#every-page) |
| `backroom/base.html` | `sidebar` | [What's inside the sidebar](#every-page) |
| `backroom/base.html` | `notice` | [At the top of every page, above the messages](#every-page) |
| `backroom/base.html` | `content` | [The page, for pages of your own](#every-page) |
| `backroom/card.html` | `heading` | [What the heading says](apps.md#cards) |
| `backroom/card.html` | `card` | [What's under it](apps.md#cards) |
| `backroom/index.html` | `dashboard` | [The charts and figures on the home page](#home-page) |
| `backroom/index.html` | `models` | [The apps and their models](#home-page) |
| `backroom/index.html` | `recent` | [Your recent changes](#home-page) |
| `backroom/list.html` | `links` | [Beside the heading, with *Add*](#list) |
| `backroom/list.html` | `above` | [Between the heading and the search](#list) |
| `backroom/list.html` | `below` | [Under the table and its pages](#list) |
| `backroom/form.html` | `links` | [Beside the heading, with *History*](#form) |
| `backroom/form.html` | `above` | [Between the heading and the form](#form) |
| `backroom/form.html` | `fields` | [All fields, tabs and inlines, in the form](#form) |
| `backroom/form.html` | `buttons` | [Beside *Save* and before *Delete*, in the form](#form) |
| `backroom/form.html` | `below` | [After the form](#form) |
| `backroom/delete.html` | `above` | [Between the heading and the question](#deleting) |
| `backroom/delete_selected.html` | `above` | [The same, for the action that deletes several](#deleting) |
| `backroom/history.html` | `above` | [Between the heading and the changes](#history) |
| `backroom/login.html` | `above` | [Between the heading and the form](#log-in-page) |
| `backroom/login.html` | `fields` | [The user name and password](#log-in-page) |
| `backroom/login.html` | `buttons` | [The button](#log-in-page) |
| `backroom/login.html` | `below` | [After the form](#log-in-page) |

These variables stay as well. `extra_context` adds your own to a list, form, delete page
or history, as in Django.

| Variable | On | What |
| --- | --- | --- |
| `request`, `title`, `is_popup` | Every page | `is_popup` is true in a pop-up that adds or changes a related object |
| `opts` | Pages of a model | The model's `_meta` |
| `cl` | List | Django's `ChangeList`. `cl.queryset` is what the search and filters left, on all pages |
| `original` | Form | The object, or `None` when adding one |
| `object` | Delete | The object |

Anything else in our templates may change: other templates, whose names mostly start
with `_`, other variables, and the HTML around the blocks. A copy of a whole template
works, but it misses what later versions add or fix, and nothing warns you.

## Every page

A notice for everyone. It's on the log-in page and in pop-ups too:

```html+django
{# templates/backroom/base.html #}
{% extends "backroom/base.html" %}
{% block notice %}
  <div class="br-message">Backups run at 18:00. Save your work before that.</div>
{% endblock %}
```

An icon for the browser's tab:

```html+django
{% block head %}
  {{ block.super }}
  <link rel="icon" href="{% static 'shop/icon.svg' %}">
{% endblock %}
```

Load `static` first. For your own styles, [`STYLES`](styling.md) needs no template. In a
template for a list or a form, always keep `{{ block.super }}` in `head`: it brings the
scripts those pages need.

Something under the sidebar's links:

```html+django
{% block sidebar %}
  {{ block.super }}
  <p class="br-help">Help: extension 204</p>
{% endblock %}
```

On a phone, that stays in sight above the *Menu* button. While the sidebar is
[folded](look.md#a-narrow-sidebar), it's hidden. If you need it only in the menu, use
[`SIDEBAR`](look.md#sidebar).

`content` is the page itself, so filling it in `base.html` changes nothing on pages that
have their own. It's for [pages of your own](templates-and-scripts.md#pages-of-your-own),
which extend `backroom/base.html`. `backroom/plain.html` is the same without the menu, and
`backroom/card.html` a page like the one to log in, [for strangers too](apps.md#cards).

## Home page

```html+django
{# templates/backroom/index.html #}
{% extends "backroom/index.html" %}
{% block dashboard %}
  <p>Stocktaking on Friday.</p>
  {{ block.super }}
{% endblock %}
{% block models %}<h2>Everything in the shop</h2>{{ block.super }}{% endblock %}
{% block recent %}{% endblock %}
```

This adds a line at the top and a heading above the models, and takes away the recent
changes. For figures and charts, use [`HOME`](home-page.md) instead: it redraws them
while the page is open.

The page of an app is the same template, without the charts and the recent changes.
`backroom/shop/index.html` changes it for `shop` alone.

## List

Totals under the list:

```html+django
{# shop/templates/backroom/shop/product/list.html #}
{% extends "backroom/list.html" %}
{% block below %}
  <p>In stock: <strong>{{ total }}</strong></p>
{% endblock %}
```

```python
class ProductAdmin(admin.ModelAdmin):
    def changelist_view(self, request, extra_context=None):
        response = super().changelist_view(request, extra_context)
        changelist = (getattr(response, "context_data", None) or {}).get("cl")
        if changelist:
            found = changelist.queryset.aggregate(total=Sum("units_in_stock"))
            response.context_data["total"] = found["total"]
        return response
```

`above` and `below` are in the part that a search, a filter or a new page replaces, so the
total is always that of the rows that were found. What someone typed there is lost then,
so a form belongs on a page of its own.

A text above the search, and a link beside *Add*:

```html+django
{# shop/templates/backroom/shop/order/list.html #}
{% extends "backroom/list.html" %}
{% block above %}
  <p>Orders from the web shop arrive every ten minutes.</p>
{% endblock %}
{% block links %}
  <a class="br-button" href="{% url 'admin:shop_order_late' %}">Late orders</a>
  {{ block.super }}
{% endblock %}
```

The address is [a page of your own](templates-and-scripts.md#pages-of-your-own).
[`get_list_links()`](../reference/modeladmin.md#links-and-buttons) adds a link without a
template.

## Form

```html+django
{# shop/templates/backroom/shop/order/form.html #}
{% extends "backroom/form.html" %}

{% block links %}
  {{ block.super }}
  <a href="{% url 'admin:shop_order_packing' original.pk %}">Packing list</a>
{% endblock %}

{% block above %}
  {% if original.shipped %}<p>This order has left the warehouse.</p>{% endif %}
{% endblock %}

{% block fields %}
  {{ block.super }}
  <section class="br-section">
    <h2>Note for the driver</h2>
    <textarea name="driver_note" aria-label="Note for the driver"></textarea>
  </section>
{% endblock %}

{% block buttons %}
  {{ block.super }}
  <button class="br-button" name="_ship" value="1">Save and ship</button>
{% endblock %}

{% block below %}
  <section class="br-section"><h2>Map of the route</h2>…</section>
{% endblock %}
```

- `links` is there only for a saved object, and not in a pop-up.
- `above` and `below` are outside the form, so they can have a form of their own.
- `fields` is inside it. What's typed there arrives in `request.POST`, for example in
  `save_model()`. If the form comes back with a mistake, only its real fields keep what
  was typed, so
  [a field on the form class](inv:django:std:label#admin-custom-validation) is better for
  anything that matters.
- `buttons` is in the form too. In
  {meth}`~django.contrib.admin.ModelAdmin.response_change`, look for `"_ship"` in
  `request.POST`. The bar isn't there for someone who may only view the object. If the
  answer is a file, put `data-turbo="false"` on the button.
  [`get_object_buttons()`](../reference/modeladmin.md#links-and-buttons) adds a button
  without a template.

Adding and changing use the same template. `{% if original %}` tells them apart. It's also
shown in pop-ups, where `is_popup` is true.

## Deleting

```html+django
{# shop/templates/backroom/shop/customer/delete.html #}
{% extends "backroom/delete.html" %}
{% block above %}
  <p>Did {{ object }} ask for this? Then answer the request within a month.</p>
{% endblock %}
```

People can also tick rows and choose *Delete selected*. That's another page, with the
objects in `queryset`:

```html+django
{# shop/templates/backroom/shop/customer/delete_selected.html #}
{% extends "backroom/delete_selected.html" %}
{% block above %}
  <p>Did they ask for this? Then answer the requests within a month.</p>
{% endblock %}
```

A warning is all this is. To forbid it, use
{meth}`~django.contrib.admin.ModelAdmin.has_delete_permission`.

## History

```html+django
{# templates/backroom/history.html #}
{% extends "backroom/history.html" %}
{% block above %}
  <p>Changes from before 2024 are in the archive.</p>
{% endblock %}
```

If django-simple-history or django-reversion keeps the history of a model, its page is
another one, without this block.

## Log-in page

```html+django
{# templates/backroom/login.html #}
{% extends "backroom/login.html" %}
{% block above %}<p>Use the account you have for the till.</p>{% endblock %}
{% block fields %}{{ block.super }}<p class="br-help">Capitals matter.</p>{% endblock %}
{% block buttons %}<button class="br-button br-button-primary">Start work</button>{% endblock %}
{% block below %}
  <p><a href="{% url 'password_reset' %}">I forgot my password</a></p>
  <p><a class="br-button" href="/accounts/google/login/">Log in with Google</a></p>
{% endblock %}
```

`above` and `below` are outside the form, `fields` and `buttons` in it. A second step for
[django-otp](packages.md) replaces `fields` with its own.

## How it should look

Plain HTML gets our look: headings, paragraphs, links, lists and form controls. For the
rest there are [classes that start with `br-`](styling.md#classes), and
[forms and tables](templates-and-scripts.md#forms) shows some whole examples. Other class
names in our templates are Tailwind's. Only the ones we use ourselves are in the
stylesheet, so don't count on them.

For scripts, see [the same guide](templates-and-scripts.md#scripts).

## Without a template

| You want | Use |
| --- | --- |
| A logo and colours | [`LOGO` and `ACCENT`](look.md) |
| Your own styles | [A stylesheet](styling.md) |
| Other links in the sidebar | [`SIDEBAR`](look.md#sidebar) |
| Figures and charts on the home page | [`HOME`](home-page.md) |
| A button that does something to an object | [Actions](actions.md) |
| A link or button on a list or a form | [`get_list_links()`, `get_object_links()`, `get_object_buttons()`](../reference/modeladmin.md#links-and-buttons) |
| Something computed among the fields | A method in `readonly_fields` |
| Other words on buttons, headings and links | [`page_labels`](apps.md#words) |
| Labels in colour, or rows that open | [Lists](lists.md) |

## If you had templates for Django's admin

Django's templates aren't used here, and one of yours that extends `admin/change_form.html`
can't be: its blocks don't exist on our pages. Usually only what's in the blocks needs to
move:

| Django's block | Ours |
| --- | --- |
| `object-tools-items` in `change_list.html` or `change_form.html` | `links` in `list.html` or `form.html` |
| `form_top`, `field_sets`, `inline_field_sets`, `after_related_objects` | `fields` in `form.html` |
| `submit_buttons_bottom` | `buttons` in `form.html` |
| `result_list`, `pagination` in `change_list.html` | `above` or `below` in `list.html` |
| `extrahead`, `extrastyle` | `head` |

Until you've done that, such a page is
[left to Django](moving-over.md#pages-with-templates-of-your-own). As soon as
`backroom/shop/order/form.html` exists, the form for orders is ours.
