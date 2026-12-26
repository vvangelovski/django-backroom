# Home page

Django's admin opens with a list of models. Yours can open with what people come to find out:
how many orders wait, what's running low, how the month is going. Each figure leads to the
list behind it, and they keep up by themselves while the page is open.

You write one function in Python. There's no template, no JavaScript and no chart library to
choose. Point `HOME` at it, and what it returns appears above the list of models.

![The home page of the example shop, with figures, charts and a table](../_static/screenshots/home.webp)

```python
BACKROOM = {"HOME": "shop.dashboard.home"}
```

```python
# shop/dashboard.py
from django.urls import reverse

from backroom.dashboard import Chart, Number, Table

from .models import Order, Product


def home(request):
    if not request.user.has_perm("shop.view_order"):
        return []
    orders = reverse("admin:shop_order_changelist", current_app=request.current_app)
    low = Product.objects.filter(units_in_stock__lt=10)
    return [
        Number(
            "Open orders",
            Order.objects.filter(status="open").count(),
            url=f"{orders}?status__exact=open",
        ),
        Chart(
            "Orders a month",
            labels=["April", "May", "June"],
            series={"Orders": [28, 31, 12]},
            kind="column",
            note="June isn’t finished.",
        ),
        Table(
            "Lowest stock",
            ["Product", "Left"],
            [[product.name, product.units_in_stock] for product in low[:6]],
            empty="Everything is in stock.",
        ),
    ]
```

The function decides who sees what. Nothing checks permissions for you here.

## Parts

`Number(label, value, note="", url="")`
: One figure. Use the note for what makes it mean something, such as "12 more than last
  week".

`Chart(title, labels, series, kind="line", note="", url="", width="half")`
: `series` maps a name to one value for each label. Use `"line"` for change over time,
  `"column"` for a few periods and `"bar"` for named things such as categories. There
  can be up to 8 series, because more colours can't be told apart. Use `None` where there's
  no value, and a line has a gap there. The numbers are also
  available as a table under the chart.

`Table(title, headers, rows, empty="", url="", width="half")`
: `rows` are lists of cells. A `(text, url)` pair makes a link. `empty` is what it says
  when there are no rows.

`width` is `"small"`, `"half"` or `"full"`. With a `url`, a part links to it.

### Your own

Any object with a `template` will do. It gets the object as `part`:

```python
class Notice:
    template = "shop/notice.html"
    width = "full"

    def __init__(self, text):
        self.text = text
```

```html
{# shop/templates/shop/notice.html #}
<p>{{ part.text }}</p>
```

That goes a long way. In [the cold chain](../examples/coldchain.md), the board with all the cold
rooms is one such part, and it updates itself like the others:

![The home page as a control room. A cold room gets too warm, and its tile turns red](../_static/screenshots/coldchain-moving.webp)

## Figures that update themselves

![Three orders arrive while the home page is open. The number of open orders goes from 10 to 13, and the chart of sales follows](../_static/screenshots/home-moving.webp)

While the page is open, it looks every 30 seconds whether your parts have changed, and
redraws those that did. They light up for a moment. A part in which someone is typing is left
alone.

Your function runs each time, with a request like the one that opened the page, so
permissions count as always. If it's slow, the page asks less often. Set
[`HOME_REFRESH`](../reference/settings.md#home_refresh) to other seconds, or to `None` to
turn this off.

After 15 minutes without a key or the mouse the page stops, and goes on when someone is
back. [`LIVE_IDLE`](../reference/settings.md#live_idle) changes that. In full screen it never stops, for a screen on
the wall. The login still
[ends when it would](inv:django:std:setting#SESSION_COOKIE_AGE), so give that screen's account
as few permissions as it needs.

What's compared is the HTML of each part. If one of yours has something in it that's different
each time, such as "12 seconds ago", it's redrawn each time. A page with more or fewer parts
than before waits until it's loaded again.

## Keeping it quick

The function runs each time someone opens the home page, and every 30 seconds while it's
open. If its queries are slow,
[cache](inv:django:std:doc#topics/cache) the figures.

## Another page altogether

Return a response instead of a list, for example a redirect to the list your staff use
all day, or a {class}`~django.template.response.TemplateResponse`.
