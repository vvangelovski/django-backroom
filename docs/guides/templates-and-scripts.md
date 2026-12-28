# Your own pages and scripts

Backroom doesn't use Django's admin templates. A page whose template you replaced for one
app or model is [left to Django](moving-over.md#pages-with-templates-of-your-own), so
nothing is lost, but it doesn't match the rest. Templates for the whole admin, such as
`base_site.html`, have no effect. System checks [W003 and W004](../reference/checks.md)
list both. Often there's a simpler replacement:

| You had | Now |
| --- | --- |
| `change_form_template` for an extra button | An [object action](actions.md). For a link to a page you already have, such as one that asks first, [`get_object_links()`](../reference/modeladmin.md#links-and-buttons) |
| `change_list_template` for an extra button | A link from [`get_list_links()`](../reference/modeladmin.md) to a page of your own |
| `index.html` with figures | A [home page](home-page.md) |
| `base_site.html` with a logo and colours | [`LOGO`, `ACCENT`](look.md) and [`STYLES`](styling.md) |
| `submit_line.html` without some buttons | `show_save` and the like in `extra_context` |
| Anything else on a list or a form | [A template of ours](templates.md), with blocks above, below and beside the buttons |

## Pages of your own

Addresses from {meth}`ModelAdmin.get_urls() <django.contrib.admin.ModelAdmin.get_urls>`
and `AdminSite.get_urls()` are served as they are:

```python
class OrderAdmin(admin.ModelAdmin):
    def get_urls(self):
        view = self.admin_site.admin_view(self.packing_list)
        return [
            path("<int:pk>/packing/", view, name="shop_order_packing"),
            *super().get_urls(),
        ]

    def packing_list(self, request, pk):
        order = get_object_or_404(self.get_queryset(request), pk=pk)
        if not self.has_view_permission(request, order):
            raise PermissionDenied
        return TemplateResponse(
            request, "shop/packing.html", {"title": "Packing list", "order": order}
        )
```

```html
{# shop/templates/shop/packing.html #}
{% extends "backroom/base.html" %}
{% block content %}
  <h1>{{ title }}</h1>
  ...
{% endblock %}
```

What the sidebar needs is added by `backroom/base.html` itself, whether you return a
{class}`~django.template.response.TemplateResponse` or call `render()`. Pages that don't
extend it get no variables from Backroom. For a page without the menu, extend `backroom/plain.html`, which has the
same blocks except `sidebar`.

That goes for addresses from `get_urls()`. A page with an address elsewhere in the project has an empty menu.

`admin_view()` checks that someone may use the admin at all. Whether they may see this
order is up to you. If your page raises `PermissionDenied`, the answer is ours, with the menu.

On an `AdminSite`, the page works the same. You may add `**self.each_context(request)` to
the context, but don't have to.

The `ModelAdmin`'s own scripts aren't loaded here. If the page needs some, put them in its
`head` block, after `{{ block.super }}`.

Pages normally change without a full load, so such a script runs only once. If yours expects to
run each time the page is shown, add `<meta name="turbo-visit-control" content="reload">` to the
block too. [More about scripts](#scripts)

![Trucks move on a map, and the table below it follows](../_static/screenshots/coldchain-map-moving.webp)

This one is from [the cold chain](../examples/coldchain.md). `TruckAdmin.map_view()` draws the table,
and a small script puts the trucks on the map.

For a link back above the title, use `<p><a class="br-up" href="…">Orders</a></p>`. For buttons:

| Class | For |
| --- | --- |
| `br-button` | Any button |
| `br-button br-button-primary` | The main one on the page |
| `br-button br-button-danger-quiet` | A link to a page that asks before it deletes something |
| `br-button br-button-danger` | The button on that page that does it |

A page that extends `admin/base_site.html` keeps Django's look, and still works. A template
that's named on a page [left to Django](moving-over.md#pages-with-templates-of-your-own)
can extend `backroom/base.html` as well, which is often the shortest way to move it.

Forms on your pages should answer a mistake with status 422, and success with a
redirect. That's [how Turbo tells them apart](https://turbo.hotwired.dev/handbook/drive#redirecting-after-a-form-submission).
Or put `data-turbo="false"` on the form.

### Forms

`{% form %}` draws any Django form the way our own pages do: labels beside the fields, help
below them, and mistakes where they were made. Dates and times get a calendar and a clock,
and files show what's stored:

```html+django
{% extends "backroom/base.html" %}
{% load backroom %}
{% block content %}
  <div class="br-page-header"><h1>{{ title }}</h1></div>
  <form method="post" enctype="multipart/form-data">
    {% csrf_token %}
    {% form form %}
    <button class="br-button br-button-primary">Send</button>
  </form>
{% endblock %}
```

```python
class PackingForm(forms.Form):
    packed_on = forms.DateField()
    boxes = forms.IntegerField(min_value=1, help_text="Pallets count as one.")
    photo = forms.ImageField(required=False)


def packing_list(self, request, pk):
    form = PackingForm(request.POST or None, request.FILES or None)
    if form.is_valid():
        ...
        return HttpResponseRedirect("..")
    status = 422 if form.is_bound else 200
    context = {"title": "Packing list", "form": form}
    return TemplateResponse(request, "shop/packing.html", context, status=status)
```

![The form after a mistake, with the reason under the box it's about](../_static/screenshots/own-form.webp)

`{% form %}` works for one form at a time, also for a `ModelForm`. In a formset, call it for
each form and add `{{ formset.management_form }}` yourself. A widget of your own is drawn as
it is. If it has scripts, put `{{ form.media }}` in the page's `head` block. Autocompletes
and pop-ups come from Django's admin, so a form has them only if you give it those widgets.

#### Arranging the fields yourself

A field is a `br-field` with exactly two things in it: the label, and one `<div>` for
everything else. That puts them side by side on a wide screen:

```html+django
<form method="post">
  {% csrf_token %}
  {% if form.non_field_errors %}
    <div class="br-message br-message-error">{{ form.non_field_errors }}</div>
  {% endif %}
  {% for field in form %}
    <div class="br-field{% if field.errors %} br-field-invalid{% endif %}">
      <label for="{{ field.id_for_label }}"
        {% if field.field.required %}class="br-required"{% endif %}>{{ field.label }}</label>
      <div>
        {{ field }} {{ field.errors }}
        <div class="br-help" id="{{ field.auto_id }}_helptext">{{ field.help_text }}</div>
      </div>
    </div>
  {% endfor %}
  <button class="br-button br-button-primary">Send</button>
</form>
```

Here you get the widgets as they are. Django's `AdminDateWidget` and the like need Django's
scripts, so for a date use `forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})`.

To group fields, put them in a `<section class="br-section">` that starts with an `<h2>`.
`br-message` lines up its contents in a row, so give it one element with all of the text.

### Tables

These classes give a table the look of our lists. The wrapper lets it scroll on a phone:

```html
<div class="br-table-wrap" tabindex="0" role="region" aria-label="Orders to pack">
  <table class="br-table">
    <thead><tr><th scope="col">Order</th></tr></thead>
    <tbody>
      {% for order in page %}<tr><td>{{ order }}</td></tr>{% endfor %}
    </tbody>
  </table>
</div>
<nav class="br-pages" aria-label="Pages">
  <span aria-current="page">1</span> <a href="?page=2">2</a>
</nav>
```

## Scripts

Load a script with `class Media`, as you would in Django. The scripts you have keep working:
a page that has one loads in full, so `DOMContentLoaded` fires each time.

Pages without such a script change without a full load, which is faster. If your script can
handle that, say so with `data-turbo`. A Stimulus controller can, because it connects whenever its
element appears, including in a new inline row:

```python
from django.forms.widgets import Script


class OrderAdmin(admin.ModelAdmin):
    class Media:
        js = [Script("shop/total.js", defer=True, **{"data-turbo": True})]
```

```js
// shop/static/shop/total.js
const { Controller } = Stimulus;

Backroom.application.register(
  "total",
  class extends Controller {
    connect() {
      this.element.textContent = "…";
    }
  },
);
```

Any name will do that doesn't start with `br-`, which is for our own controllers. The controller
runs for an element with its name. On a form, a method can add one:

```python
class OrderAdmin(admin.ModelAdmin):
    readonly_fields = ["total"]

    def total(self, order):
        return format_html('<span data-controller="{}"></span>', "total")
```

{class}`~django.forms.Script` is new in Django 5.2. `defer` makes it run after ours.

[What you can do with Turbo and Stimulus](turbo.md) has ten examples to copy, from notes under a
form to a board with cards to drag.

Events you can listen to:

| Event | When |
| --- | --- |
| `turbo:load` | A page has been shown, the first time and after each visit |
| `formset:added`, `formset:removed` | A row was added to an inline or removed, [as Django's admin sends them](inv:django:std:label#admin-javascript-inline-form-events), with the name of the inline in `event.detail.formsetName` |
| `input`, `change` | As usual, also when our widgets change a value |

### Example: fill in a price

A look-up is a hidden `<select>` with the field's name, so `change` events work as for any
other field. This fills in a line's price when its product is picked:

```js
// shop/static/shop/price.js
document.addEventListener("input", ({ target }) => {
  if (/^lines-\d+-unit_price$/.test(target.name)) target.dataset.typed = target.value;
});

document.addEventListener("change", async ({ target }) => {
  const match = /^(lines-\d+-)product$/.exec(target.name);
  if (!match || !target.value) return;
  const price = target.form.elements[`${match[1]}unit_price`];
  // Keep a price that someone typed.
  if (price.dataset.typed) return;
  const [list] = window.location.pathname.match(/^.*\/order\//);
  const response = await fetch(`${list}price/${target.value}/`);
  if (!response.ok) return;
  price.value = (await response.json()).price;
  // Someone about to type a price replaces this one, rather than adding to it.
  if (document.activeElement === price) price.select();
});
```

`price/<int:pk>/` is [an address of the `OrderAdmin`'s own](#pages-of-your-own). The
example shop has the whole of it.

There's no `django.jQuery`. If scripts of yours need it, see [](jquery.md).

Links aren't fetched in advance when the mouse rests on them, because some projects have
links that change data.
