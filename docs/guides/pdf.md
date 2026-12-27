# Making a PDF from a record

A button on an order that downloads its delivery note, and an action that puts those of several orders in one file for
the printer. You write the document as a Django template, with CSS for paper.

[WeasyPrint](https://weasyprint.org/) turns it into a PDF. `pip install weasyprint` isn't enough: it needs the
library Pango on the server too. On Debian and Ubuntu, that's `apt install libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0`, and
[its own documentation](https://doc.courtbouillon.org/weasyprint/) has the others. Tested with WeasyPrint 70.

## The document

```html+django
{# shop/templates/shop/delivery_note.html #}
{% load i18n %}{% get_current_language as language %}<!doctype html>
<html lang="{{ language }}">
<head>
  <meta charset="utf-8">
  <title>Delivery note {{ order.pk }}</title>
  <style>
    @page { size: A4; margin: 2cm; @bottom-right { content: counter(page) " / " counter(pages); } }
    body { font: 10pt sans-serif; }
    table { width: 100%; border-collapse: collapse; }
    thead { display: table-header-group; }  /* Again on each page. */
    tr { break-inside: avoid; }
    th, td { padding: 4pt; border-bottom: 0.5pt solid #999; text-align: left; }
  </style>
</head>
<body>
  <h1>Delivery note {{ order.pk }}</h1>
  <p>{{ order.customer }}, {{ order.ordered }}</p>
  <table>
    <thead><tr><th>Product</th><th>Quantity</th></tr></thead>
    <tbody>
      {% for line in order.lines.all %}
        <tr><td>{{ line.product }}</td><td>{{ line.quantity }}</td></tr>
      {% endfor %}
    </tbody>
  </table>
</body>
</html>
```

```python
# shop/documents.py
from django.template.loader import render_to_string
from weasyprint import HTML
from weasyprint.urls import URLFetcher


def delivery_note(order):
    html = render_to_string("shop/delivery_note.html", {"order": order})
    # Nothing is loaded from the network or the disk, whatever someone typed into an order.
    fetcher = URLFetcher(allowed_protocols=["data"])
    return HTML(string=html, url_fetcher=fetcher).render()


def as_one_pdf(documents):
    pages = [page for document in documents for page in document.pages]
    return documents[0].copy(pages).write_pdf()
```

**Keep the `fetcher`.** Without it, WeasyPrint loads any address and any file on the server that the HTML names. The
template escapes what people type, but one `|safe` or [formatted text](forms.md) is enough to undo that.
Put your logo in the template itself, as an `<svg>` or as `src="data:image/png;base64,…"`.

## The button and the action

```python
# shop/admin.py
from backroom.actions import action

from .documents import as_one_pdf, delivery_note
...
    object_actions = ["delivery_note"]
    actions = ["delivery_notes", "prepare_delivery_notes"]
...
    @action(description="Delivery note", permissions=["view"])
    def delivery_note(self, request, obj):
        return self.pdf_response([obj], f"delivery-note-{obj.pk}.pdf")

    @admin.action(description="Delivery notes as one PDF", permissions=["view"])
    def delivery_notes(self, request, queryset):
        orders = queryset.order_by("pk").prefetch_related("lines")
        if len(orders) > 50:
            self.message_user(request, "Choose 50 orders at most.", "error")
            return None
        return self.pdf_response(orders, "delivery-notes.pdf")

    def pdf_response(self, orders, name):
        pdf = as_one_pdf([delivery_note(order) for order in orders])
        response = HttpResponse(pdf, content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="{name}"'
        return response
```

These are methods of the `ModelAdmin`. `prepare_delivery_notes` is for more than 50, and comes from the recipe for
[a long job](long-jobs.md).

The button is [an action for one object](actions.md). It prints what's saved, not what someone just typed into the
form. With `inline` in place of `attachment`, the PDF opens in the tab, but whoever saves it from there gets a file with a
name that says nothing. With `permissions=["view"]`, anyone who may see the order may print it.

## Before you hand it over

- **An invoice has to stay as it was.** This makes a new document each time, from what the order says today. Store
  the PDF of an invoice when you send it, and serve that one from then on. Keep it out of `MEDIA_ROOT`, where
  anyone with the address can read it: [the long job](long-jobs.md) has a private place for files.
- **Invoice numbers** without gaps are a subject of their own, and not in here.
- **Fonts** come from the server. On a small one there may be none for some alphabets, and people see empty boxes. Try
  the longest names and all languages you have.
