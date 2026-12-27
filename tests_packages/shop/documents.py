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
