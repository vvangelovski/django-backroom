"""
Writes a line for each page that a visitor opens. ``deploy/stats.sh`` counts them.

The lines go to the log of the computer, which a fresh start of the demo leaves alone.
There's no address in them. A visitor is a code that is different every day, and that nobody
can turn back into an address without the salt.
"""

import json
import logging
import re
from urllib.parse import urlsplit

from django.conf import settings
from django.utils import timezone
from django.utils.crypto import salted_hmac

BOTS = re.compile(
    r"bot|crawl|spider|slurp|preview|python|curl|wget|monitor|headless", re.I
)
logger = logging.getLogger("demo.visits")


def visitor(request, day):
    # The tunnel sets this one itself, whatever the visitor sends.
    address = request.headers.get("X-Forwarded-For", "")
    browser = request.headers.get("User-Agent", "")
    code = salted_hmac(f"visitor {day}", f"{address} {browser}", settings.DEMO_SALT)
    return code.hexdigest()[:12]


def kind(request, response):
    if request.method == "POST":
        is_login = request.path == "/admin/login/" and response.status_code == 302
        return "login" if is_login else None
    # Browsers and Turbo ask for a page like this. Parts of pages, files and what our scripts
    # look up in the background don't count.
    is_page = (
        request.method == "GET"
        and response.status_code == 200
        and "text/html" in request.headers.get("Accept", "")
        and "Turbo-Frame" not in request.headers
        and response.get("Content-Type", "").startswith("text/html")
    )
    return "page" if is_page else None


def count_visits(get_response):
    def middleware(request):
        response = get_response(request)
        found = kind(request, response)
        if found:
            day = timezone.localdate().isoformat()
            line = {
                "visit": found,
                "day": day,
                "visitor": visitor(request, day),
                # Without what comes after a question mark: people type into searches.
                "path": re.sub(r"\d+", "…", request.path)[:100],
            }
            if BOTS.search(request.headers.get("User-Agent", "bot")):
                line["bot"] = True
            source = came_from(request)
            if source:
                line["from"] = source
            # As JSON, so that nobody can add lines of their own.
            logger.info(json.dumps(line))
        return response

    return middleware


def came_from(request):
    """The other site with the link, without the page."""
    try:
        host = urlsplit(request.headers.get("Referer", "")).hostname or ""
    except ValueError:
        return ""
    return "" if host == request.get_host().split(":")[0] else host[:60]
