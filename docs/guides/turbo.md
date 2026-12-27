# What you can do with Turbo and Stimulus

Backroom's pages run on [Turbo](https://turbo.hotwired.dev) and
[Stimulus](https://stimulus.hotwired.dev), and both are there for your project too. With them
you can load slow parts later, change one part of a page, or update several at once. Most of
it is Python and HTML, and needs no JavaScript or a few lines of it. There's nothing to
install or build.

| You want | Use | JavaScript |
| --- | --- | --- |
| [Slow information that doesn't hold up the page](#show-slow-information-later) | A frame with an address | None |
| [Details of what was just picked in a form](#show-details-of-what-was-picked) | A frame and a controller | 10 lines |
| [Notes under a form](#notes-under-a-form) | A frame with a form in it | None |
| [One value of a row that can be changed in the list](#change-one-value-in-a-list) | A frame in a cell | None |
| [A quick look at an object, without leaving the list](#a-quick-look) | A frame in a dialog | 3 lines |
| [A preview while someone types](#a-preview-while-typing) | A frame and a controller | 10 lines |
| [One button that updates several places](#one-button-several-updates) | A stream | None |
| [A board with cards to drag](#a-board) | A frame and a controller | 15 lines |
| [Tabs that load when they're opened](#tabs-that-load-when-opened) | A frame | None |
| [A running total, a character counter, a copy button](#small-helpers) | A controller | A few lines each |

All of it works in [the example shop](../examples/shop.md), on the pages of *Desk orders*. The code is in the
folder `examples/shop/desk`, and what's below is from there.

First see if Backroom does it already: [rows that open](lists.md),
[actions with a question first](actions.md), [tabs in a form](forms.md),
[lists that update themselves](live.md) and [progress of long work](progress.md) need none
of this.

## The three parts

**A frame** is a part of a page that changes by itself. A link or a form inside it only
replaces that part. The answer is a page, or just a piece of one, that has a frame with the
same `id`:

```html
<turbo-frame id="notes" src="/admin/…/notes/">Loading…</turbo-frame>
```

With `src`, it's filled from that address right after the page is shown.

**A stream** is an answer that says what to change where. One answer can change any number of
places, by their `id`:

```html
<turbo-stream action="update" target="packed-count">
  <template>2 of 4 packed</template>
</turbo-stream>
```

**A controller** is a little JavaScript that belongs to an element. It starts whenever such an
element appears, also when a frame or a new inline row brings it.

### Before you start

The examples share four things.

**Addresses.** Each part is a view with an address from
[`get_urls()`](templates-and-scripts.md#pages-of-your-own):

```python
def get_urls(self):
    pages = [
        ("<int:pk>/courier/", self.courier_view, "courier"),
        ("customer/", self.customer_view, "customer"),
        ("<int:pk>/notes/", self.notes_view, "notes"),
        ...,
    ]
    wrap = self.admin_site.admin_view
    return [
        *(path(url, wrap(view), name=f"desk_{name}") for url, view, name in pages),
        *super().get_urls(),
    ]


def address(self, name, *args):
    site = self.admin_site.name
    return reverse(f"admin:desk_{name}", args=args, current_app=site)
```

**Permissions.** `admin_view()` only checks that someone may use the admin. A part has an
address that anyone can type, so each view checks who may see or change *this* order:

```python
    def get_order(self, request, pk, change=False):
        order = get_object_or_404(self.get_queryset(request), pk=pk)
        if change:
            allowed = self.has_change_permission(request, order)
        else:
            allowed = self.has_view_permission(request, order)
        if not allowed:
            raise PermissionDenied
        return order
```

**Files.** One script and one stylesheet for all pages of the model, from the `head` block of
[its own templates](templates.md):

```html+django
{# desk/templates/desk/_files.html #}
{% load static %}
<link rel="stylesheet" href="{% static 'desk/desk.css' %}">
<script src="{% static 'desk/desk.js' %}" defer></script>
```

```html+django
{# desk/templates/backroom/desk/deskorder/form.html, and the same in list.html #}
{% block head %}{{ block.super }}{% include "desk/_files.html" %}{% endblock %}
```

Only examples with a controller need the script. `defer` makes it run after Stimulus. This
works on every version of Django.

**Pieces and pages.** A view that answers with a piece has a template of its own. A whole
page extends `backroom/base.html`, which brings
[the sidebar](templates-and-scripts.md#pages-of-your-own).

## Show slow information later

An order shows where its parcel is. The courier's website takes a second or two to say so.
The form opens at once, and the answer appears when it's there.

![An order opens. Beside Courier it first says: Asking the courier. Then: On its way to Leipzig](../_static/screenshots/turbo-slow.webp)

```python
class DeskOrderAdmin(admin.ModelAdmin):
    ...
    readonly_fields = ["customer_card", "courier", "running_total"]
    ...

    def courier(self, order):
        if not order.shipped:
            return "Not shipped yet"
        return format_html(
            '<turbo-frame id="courier" src="{}">Asking the courier…</turbo-frame>',
            self.address("courier", order.pk),
        )

    def courier_view(self, request, pk):
        order = self.get_order(request, pk)
        try:
            place = courier.where_is(order)
        except OSError:
            place = None
        return render(request, "desk/courier.html", {"order": order, "place": place})
```

```html+django
{# desk/templates/desk/courier.html #}
<turbo-frame id="courier">
  {% if place %}{{ place }}{% else %}The courier didn’t answer. <a href="{{ request.path }}">Try again</a>{% endif %}
  ...
</turbo-frame>
```

- **Expect the other side to fail,** and answer with the frame anyway, as here. The link in it
  tries once more. If your view crashes, the rest of the page stays, with a message that a
  part couldn't be loaded.
- Give the request to the other side a timeout. Until it answers, it keeps one of your
  server's workers busy.
- With `loading="lazy"` on the frame, it only asks once it scrolls into view. That suits
  what's far down a page or in a closed tab.
- There can't be a form in this frame, because it's inside the order's own form. Put a
  frame with a form [below it](#notes-under-a-form).

## Show details of what was picked

Someone picks a customer, and sees where they are and how much they ordered before, while
the order isn't saved yet. The same goes for the stock of a product, or a warning that a
supplier is closed.

![Another customer is picked in an order. The line below changes from Leipzig to Lyon](../_static/screenshots/turbo-picked.webp)

```python
def customer_card(self, order):
    address = self.address("customer")
    return format_html(
        '<turbo-frame id="customer-card" src="{}?customer={}"'
        ' data-controller="follow" data-follow-field-value="customer"'
        ' data-follow-url-value="{}"></turbo-frame>',
        address,
        order.customer_id or "",
        address,
    )


customer_card.short_description = "About them"


def customer_view(self, request):
    if not request.user.has_perm("shop.view_customer"):
        raise PermissionDenied
    pk = request.GET.get("customer", "")
    customer = Customer.objects.filter(pk=pk).first() if pk.isdecimal() else None
    return render(request, "desk/customer_card.html", {"customer": customer})
```

```html+django
{# desk/templates/desk/customer_card.html #}
<turbo-frame id="customer-card">
  {% if customer %}
    {{ customer.city }}, {{ customer.country }}.
    {{ customer.order_set.count }} orders so far.
  {% else %}
    Choose a customer first.
  {% endif %}
</turbo-frame>
```

The controller gives the frame a new address when the field changes:

```js
// desk/static/desk/desk.js
Backroom.application.register(
  "follow",
  class extends Stimulus.Controller {
    static values = { field: String, url: String };

    connect() {
      // Not there for someone who may only look.
      this.field = this.element.closest("form").elements[this.fieldValue];
      this.load = () => {
        const query = new URLSearchParams({ [this.fieldValue]: this.field.value });
        this.element.src = `${this.urlValue}?${query}`;
      };
      this.field?.addEventListener("change", this.load);
    }

    disconnect() {
      this.field?.removeEventListener("change", this.load);
    }
  },
);
```

It knows nothing about customers, so it works for any field: set `data-follow-field-value`
to the field's name, and read the same name from `request.GET`. Our lookups send `change` as
an ordinary list of choices does.

## Notes under a form

Colleagues leave notes on an order. Adding one doesn't save the order, and what someone
already changed in the form above stays as it is.

![A note is typed under an order and added. It appears in the list of notes, and the rest of the page stays](../_static/screenshots/turbo-notes.webp)

The frame goes in the `below` block, which is outside the order's form:

```html+django
{# desk/templates/backroom/desk/deskorder/form.html #}
{% extends "backroom/form.html" %}
...
{% block below %}
  {% if original and not is_popup %}
    ...
    <section class="br-section">
      <h2>Notes</h2>
      <turbo-frame id="notes" src="{% url 'admin:desk_notes' original.pk %}">Loading…</turbo-frame>
    </section>
```

One view shows the notes and takes new ones:

```python
    def notes_view(self, request, pk):
        order = self.get_order(request, pk)
        can_add = self.has_change_permission(request, order)
        form = NoteForm(request.POST or None)
        if request.method == "POST":
            if not can_add:
                raise PermissionDenied
            if form.is_valid():
                form.instance.order = order
                form.instance.author = request.user
                form.save()
                return redirect(request.path)
        return render(
            request,
            "desk/notes.html",
            {"order": order, "form": form, "can_add": can_add},
            status=422 if form.errors else 200,
        )
```

```html+django
{# desk/templates/desk/notes.html #}
<turbo-frame id="notes">
  <ul>
    {% for note in order.notes.all %}
      <li>{{ note.text }} <span class="br-help">{{ note.author }}, {{ note.created }}</span></li>
    {% empty %}
      <li>No notes yet.</li>
    {% endfor %}
  </ul>
  {% if can_add %}
    <form method="post" action="{{ request.path }}" data-controller="counter">
      {% csrf_token %}
      <label for="note-text">New note</label>
      ...
      {{ form.text.errors }}
      ...
      <button class="br-button">Add note</button>
    </form>
  {% endif %}
</turbo-frame>
```

It's an ordinary Django view: a redirect after saving, and the form again after a mistake.
Turbo only needs the status 422 to tell a mistake from success.

For notes on several models, use [the recipe](notes.md) with one table for all.

## Change one value in a list

Click a status, choose another, save. Only that cell changes, so the search, the page and the
place in the list stay.

![In a list of orders, a click on Open turns it into a list of choices. Cancelled is chosen and saved, and the cell says Cancelled](../_static/screenshots/turbo-cell.webp)

[`list_editable`](lists.md) is less work and better for changing many rows at once. This
is for a value that's changed now and then, and for one with a form of its own.

```python
def quick_status(self, order):
    return format_html(
        '<turbo-frame id="status-{}"><a href="{}?edit=1">{}</a></turbo-frame>',
        order.pk,
        self.address("status", order.pk),
        order.get_status_display(),
    )


quick_status.short_description = "Status"
quick_status.admin_order_field = "status"


def get_list_display(self, request):
    columns = super().get_list_display(request)
    if self.has_change_permission(request):
        return columns
    return ["status" if name == "quick_status" else name for name in columns]


def status_view(self, request, pk):
    order = self.get_order(request, pk, change=True)
    form = StatusForm(request.POST or None, instance=order)
    if request.method == "POST" and form.is_valid():
        form.save()
        self.log_change(request, order, "Changed the status in the list.")
        return redirect(request.path)
    return render(
        request,
        "desk/status.html",
        {"order": order, "form": form, "is_editing": "edit" in request.GET},
        status=422 if form.errors else 200,
    )
```

```html+django
{# desk/templates/desk/status.html #}
<turbo-frame id="status-{{ order.pk }}">
  {% if is_editing or form.errors %}
    <form method="post" action="{{ request.path }}">
      {% csrf_token %}
      <select name="status" aria-label="Status of {{ order }}" autofocus>
        {% for value, label in form.fields.status.choices %}
          <option value="{{ value }}"{% if value == form.status.value %} selected{% endif %}>{{ label }}</option>
        {% endfor %}
      </select>
      {{ form.errors }}
      <button class="br-button">Save</button>
      <a href="{{ request.path }}">Cancel</a>
    </form>
  {% else %}
    <a href="{{ request.path }}?edit=1">{{ order.get_status_display }}</a>
  {% endif %}
</turbo-frame>
```

- **Each frame needs an `id` of its own,** so the order's key is in it.
- `StatusForm` is a {class}`~django.forms.ModelForm` with one field. It runs the model's
  checks, which `order.status = …` wouldn't.
- `log_change()` puts it in the order's history.
- `autofocus` moves the keyboard into the list of choices when it appears.
- The list is a form too, and HTML doesn't allow a form in a form. It works here because this
  one arrives later, in a frame. Don't draw it right away in `quick_status()`.

## A quick look

A click on *Peek* opens the order in a small window over the list. Close it, and the next one
is a click away.

![A click on Peek in a list of orders opens a window with the customer and the products](../_static/screenshots/turbo-peek.webp)

The link is in a column, and names the frame that shows its page:

```python
def peek_link(self, order):
    return format_html(
        '<a href="{}" data-turbo-frame="peek">Peek</a>',
        self.address("peek", order.pk),
    )


peek_link.short_description = "Quick look"


def peek_view(self, request, pk):
    order = self.get_order(request, pk)
    return render(request, "desk/peek.html", {"order": order})
```

```html+django
{# desk/templates/desk/peek.html #}
<turbo-frame id="peek">
  <h2>{{ order }}</h2>
  <p>{{ order.customer }}, {{ order.get_status_display }}, ordered on {{ order.ordered }}</p>
  <ul>
    {% for line in order.lines.all %}<li>{{ line.quantity }} × {{ line.product }}</li>{% endfor %}
  </ul>
</turbo-frame>
```

One empty window waits under the list:

```html+django
{# desk/templates/backroom/desk/deskorder/list.html #}
{% extends "backroom/list.html" %}
...
{% block below %}
  <dialog class="desk-peek" aria-label="Quick look" data-controller="peek" data-action="turbo:frame-load->peek#show">
    <turbo-frame id="peek" target="_top"></turbo-frame>
    <form method="dialog"><button class="br-button">Close</button></form>
  </dialog>
{% endblock %}
```

```js
// desk/static/desk/desk.js
Backroom.application.register(
  "peek",
  class extends Stimulus.Controller {
    show() {
      if (!this.element.open) this.element.showModal();
    }
  },
);
```

`<dialog>` brings the rest: Escape closes it, and the keyboard stays inside while it's open.
`target="_top"` makes links in it open as pages. Its look is a few lines in `desk.css`.

For something to see without a click on each, use [rows that open](lists.md).

## A preview while typing

Before changing two dozen prices, see what they'd become. The table follows what's typed, and
nothing is saved until the button is pressed. It works as well for an email with names filled
in, or for how many people a filter would reach.

![A 1 and a 0 are typed as a percentage, and a table shows each price now and after. Then one category is chosen](../_static/screenshots/turbo-preview.webp)

This is [a page of its own](templates-and-scripts.md#pages-of-your-own) with two forms. The
first one only asks, so it uses `GET`, and its answer goes to the frame:

```html+django
{# desk/templates/desk/raise_prices.html #}
  <form data-turbo-frame="preview" data-controller="autosend"
    data-action="input->autosend#later change->autosend#later">
    ...
  </form>
  <turbo-frame id="preview" target="_top">
    {% if products %}
      <table class="br-table">
        ...
      </table>
      <form method="post">
        {% csrf_token %}
        <input type="hidden" name="percent" value="{{ form.percent.value }}">
        <input type="hidden" name="category" value="{{ form.category.value|default:'' }}">
        <button class="br-button br-button-primary">Change {{ products|length }} prices</button>
      </form>
```

```js
// desk/static/desk/desk.js
Backroom.application.register(
  "autosend",
  class extends Stimulus.Controller {
    later() {
      clearTimeout(this.timer);
      this.timer = setTimeout(() => this.element.requestSubmit(), 300);
    }

    disconnect() {
      clearTimeout(this.timer);
    }
  },
);
```

```python
    def raise_view(self, request):
        if not request.user.has_perm("shop.change_product"):
            raise PermissionDenied
        form = RaiseForm(request.POST or request.GET or None)
        products = []
        if form.is_valid():
            products = Product.objects.order_by("name")
            if form.cleaned_data["category"]:
                products = products.filter(category=form.cleaned_data["category"])
            factor = 1 + form.cleaned_data["percent"] / 100
            for product in products:
                price = product.unit_price * factor
                product.new_price = price.quantize(Decimal("0.01"))
        if request.method == "POST" and form.is_valid():
            with transaction.atomic():
                for product in products:
                    product.unit_price = product.new_price
                    product.save(update_fields=["unit_price"])
                    self.log_change(request, product, "Raised the price.")
            messages.success(request, f"{len(products)} prices changed.")
            return redirect(self.address("raise"))
        return TemplateResponse(
            request,
            "desk/raise_prices.html",
            {"title": "Raise prices", "form": form, "products": products},
            status=422 if form.errors and request.method == "POST" else 200,
        )
```

- **The second form is inside the frame,** with the values the preview was made of. So the
  button does what the table shows, even if someone is typing the next number.
- The view answers with the whole page each time, and Turbo takes the frame out of it. The
  box above isn't replaced, so the cursor stays where it is.
- The preview and the change go through the same lines of Python, so they can't disagree.
- **Never change anything on `GET`.** That's what the preview is.

## One button, several updates

While packing, each press marks a line as packed. The line changes, and so does the count at
the top of the page.

![Two lines of an order are marked as packed, and the count at the top goes from 0 to 2. Start over asks first, and takes it back to 0](../_static/screenshots/turbo-streams.webp)

The two places are far apart, so one frame wouldn't do. Each has an `id`:

```html+django
{# desk/templates/backroom/desk/deskorder/form.html #}
{% block above %}
  {% if original %}<p id="packed-count" role="status">{% include "desk/_count.html" with order=original %}</p>{% endif %}
{% endblock %}
...
          {% for line in original.lines_to_pack %}{% include "desk/_line.html" with order=original %}{% endfor %}
```

```html+django
{# desk/templates/desk/_line.html #}
<tr id="line-{{ line.pk }}">
  <td>{{ line.product }}</td>
  <td class="br-amount">{{ line.quantity }}</td>
  <td>
    {% if perms.desk.change_deskorder %}
    <form method="post" action="{% url 'admin:desk_pack' order.pk %}">
      {% csrf_token %}
      <input type="hidden" name="line" value="{{ line.pk }}">
      ...
    </form>
    {% endif %}
  </td>
</tr>
```

The answer uses the same two templates again, so the page looks the same after a press as
after loading it anew:

```html+django
{# desk/templates/desk/packed.html #}
{% for line in lines %}
  <turbo-stream action="replace" target="line-{{ line.pk }}">
    <template>{% include "desk/_line.html" %}</template>
  </turbo-stream>
{% endfor %}
<turbo-stream action="update" target="packed-count">
  <template>{% include "desk/_count.html" %}</template>
</turbo-stream>
```

```python
    def pack_view(self, request, pk):
        order = self.get_order(request, pk, change=True)
        ...
        return render(
            request,
            "desk/packed.html",
            {"order": order, "lines": lines, "is_pressed": "line" in request.POST},
            content_type="text/vnd.turbo-stream.html",
        )
```

- **The content type** is what makes it a stream. Without it, Turbo reports that the form
  didn't redirect.
- `update` replaces what's inside an element, and `replace` the element itself. There are
  also `append`, `prepend`, `before`, `after` and `remove`.
- The page still has its own scroll position and everything typed into the order.
- `role="status"` has screen readers read out the new count.
- `is_pressed` gives the new button `autofocus`. The one that was pressed is gone, and someone
  using the keyboard would otherwise start at the top again.

### Ask first

One attribute on a button or a form is enough:

```html+django
        <button class="br-button" name="nothing" value="1"
          data-turbo-confirm="Take everything out of the box?">Start over</button>
```

It works on forms that Turbo sends, so not together with `data-turbo="false"`. For something
to do with a whole object, [an action with `confirm`](actions.md) has the button and the
question ready.

## Short recipes

### A board

Orders in columns by status. Drag one to another column, or choose the column on the card.

![An order is dragged from the column Open to the column Shipped](../_static/screenshots/turbo-board.webp)

Every card has a small form, and dragging only fills it in and sends it. So the board also
works with a keyboard and on phones, where browsers don't drag:

```html+django
{# desk/templates/desk/board.html #}
  <turbo-frame id="board" data-controller="board">
    <div class="desk-board">
      {% for value, label, orders, count in columns %}
        <section data-status="{{ value }}" data-action="dragover->board#allow drop->board#drop">
          <h2>{{ label }}</h2>
          {% for order in orders %}
            <div class="desk-card" id="card-{{ order.pk }}" draggable="true" data-action="dragstart->board#drag">
              ...
              <form method="post" action="{% url 'admin:desk_move' order.pk %}">
```

```js
// desk/static/desk/desk.js
Backroom.application.register(
  "board",
  class extends Stimulus.Controller {
    drag(event) {
      event.dataTransfer.setData("text/plain", event.currentTarget.id);
    }

    allow(event) {
      event.preventDefault();
    }

    drop(event) {
      event.preventDefault();
      const card = document.getElementById(event.dataTransfer.getData("text/plain"));
      const form = card?.querySelector("form");
      if (!form) return;
      form.elements.status.value = event.currentTarget.dataset.status;
      form.requestSubmit();
    }
  },
);
```

The view saves the status with `StatusForm`, as [in the list](#change-one-value-in-a-list),
and redirects to the board:

```python
    def move_view(self, request, pk):
        order = self.get_order(request, pk, change=True)
        form = StatusForm(request.POST, instance=order)
        if form.is_valid():
            form.save()
            self.log_change(request, order, "Moved on the board.")
        return redirect(f"{self.address('board')}?moved={order.pk}")
```

`moved` tells the board which card gets `autofocus`. Show a limited number of cards in each
column, because a shop has thousands of shipped orders.

### Tabs that load when opened

Links in a frame are all it takes. The frame has the tabs and the content of the open one:

![Two tabs about a customer: other orders, and contact. A click on the second one shows it](../_static/screenshots/turbo-tabs.webp)

```html+django
{# desk/templates/desk/about.html #}
<turbo-frame id="about">
  <nav class="br-pages" aria-label="About the customer">
    <a href="{% url 'admin:desk_about' order.pk 'orders' %}"{% if tab == "orders" %} aria-current="page"{% endif %}>Other orders</a>
    <a href="{% url 'admin:desk_about' order.pk 'contact' %}"{% if tab == "contact" %} aria-current="page"{% endif %}>Contact</a>
  </nav>
  {% if tab == "contact" %}
    ...
  {% else %}
    <ul>
      {% for other in order.customer.order_set.all|slice:":5" %}
        <li><a href="{% url 'admin:desk_deskorder_change' other.pk %}" data-turbo-frame="_top">{{ other }}</a>, {{ other.ordered }}</li>
      {% endfor %}
    </ul>
  {% endif %}
</turbo-frame>
```

`data-turbo-frame="_top"` is for links that leave: they open a page instead of filling the
frame. The steps of a wizard work the same way, with a form in place of the links.

For the fields of the object itself, use [tabs in the form](forms.md). Those are all sent
when it's saved.

### Small helpers

For things that need no server.

**A running total** of the lines in an inline, before the order is saved:

![Someone changes the quantity in a line of an order, and the total above follows each digit](../_static/screenshots/turbo-total.webp)

```python
    def running_total(self, order):
        lines = order.lines.all() if order.pk else []
        total = sum(line.unit_price * line.quantity for line in lines)
        return format_html(
            '<span data-controller="total" data-action="{}">{}</span>',
            "input@document->total#update change@document->total#update"
            " formset:added@document->total#update"
            " formset:removed@document->total#update",
            f"{total:.2f}",
        )
```

```js
// desk/static/desk/desk.js
Backroom.application.register(
  "total",
  class extends Stimulus.Controller {
    update() {
      const fields = this.element.closest("form").elements;
      let total = 0;
      for (const { name, value } of fields) {
        const [, row] = /^(lines-\d+-)quantity$/.exec(name) ?? [];
        if (!row || fields[`${row}DELETE`]?.checked) continue;
        total += Number(value) * Number(fields[`${row}unit_price`].value);
      }
      this.element.textContent = total.toFixed(2);
    }
  },
);
```

The total is only for the eye. Whatever counts is computed in Python when it's saved.

**A character counter,** here for a note:

```html+django
{# desk/templates/desk/notes.html #}
    <form method="post" action="{{ request.path }}" data-controller="counter">
      ...
      <input id="note-text" name="text" maxlength="200" required
        value="{{ form.text.value|default:'' }}"
        data-counter-target="input" data-action="counter#count">
      ...
      <span class="br-help" data-counter-target="left"></span>
```

```js
// desk/static/desk/desk.js
Backroom.application.register(
  "counter",
  class extends Stimulus.Controller {
    static targets = ["input", "left"];

    connect() {
      this.count();
    }

    count() {
      const { maxLength, value } = this.inputTarget;
      this.leftTarget.textContent = `${maxLength - value.length} left`;
    }
  },
);
```

**A copy button,** here for a tracking number:

```html+django
{# desk/templates/desk/courier.html #}
    <button type="button" class="br-link-button" data-controller="copy"
      data-copy-text-value="{{ order.tracking_number }}" data-action="copy#copy">Copy</button>
```

```js
// desk/static/desk/desk.js
Backroom.application.register(
  "copy",
  class extends Stimulus.Controller {
    static values = { text: String };

    async copy() {
      await navigator.clipboard.writeText(this.textValue);
      this.element.textContent = "Copied";
    }
  },
);
```

Browsers only allow this on HTTPS and on `localhost`. `type="button"` matters, because any
other button in a form sends it.

## When something doesn't work

| What you see | Why |
| --- | --- |
| A click opens a page of its own instead of filling the frame | The answer has no frame with that `id`. Compare the two. Backroom then shows the whole answer, so that a log-in page isn't lost |
| *A part of this page couldn't be loaded* | The view failed. The error is in the server's log, and the browser's network tab has the answer |
| The form is sent, and nothing changes | A mistake has to answer 422, and success with a redirect or a stream |
| A stream has no effect | No element has that `id`, or the content type is missing |
| A link in a frame does nothing useful | It looks for the frame in the page it leads to. Add `data-turbo-frame="_top"` |
| A form in a frame saves the wrong thing | It's inside the form of the page, which HTML doesn't allow. Use the `below` block |
| The controller doesn't start | Look for an error in the console. The script needs `defer`, and the name in `register()` has to be the one in `data-controller` |
| A file to download doesn't arrive | Put `data-turbo="false"` on the link or the form |

Turbo's handbook has more on [frames](https://turbo.hotwired.dev/handbook/frames) and
[streams](https://turbo.hotwired.dev/handbook/streams), and Stimulus's on
[controllers](https://stimulus.hotwired.dev/handbook/introduction). Both show Ruby on Rails now
and then, but the HTML is the same.
