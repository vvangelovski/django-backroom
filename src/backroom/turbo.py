"""
Messages for pages that Turbo loads twice.

Turbo fetches a page, and may find that the browser has to load it in full: it has
scripts that weren't written for Turbo, or it's one of Django's own. By then the first
answer has used up messages such as "Saved", and the user would never see them.
"""

from django.contrib import messages
from django.http import HttpResponse
from django.templatetags.static import static

from . import conf
from .older import digest

RELOAD = b'name="turbo-visit-control" content="reload"'
OURS = b"backroom/vendor/turbo."


# The files whose addresses change with their content. See base.html.
FILES = [
    "early.js",
    "fonts.css",
    "app.css",
    "vendor/turbo.js",
    "vendor/stimulus.js",
    "app.js",
    "live.js",
    "tree.js",
    "forms.js",
    "choosing.js",
    "editor.js",
    "inlines.js",
    "cropping.js",
    "pictures.js",
    "viewer.js",
    "maps.js",
    "chart.js",
]


def version():
    parts = [static(f"backroom/{name}") for name in FILES]
    parts += [str(conf.get("ACCENT")), str(conf.get("SIDEBAR_COLOR"))]
    parts += [conf.address(path) for path in conf.get("STYLES")]
    return digest("backroom.version", "".join(parts))[:8]


# Turbo only shows answers that have this. See app.js.
HEADER = "X-Backroom"


def mark(response):
    """
    Say that this is one of the admin's pages, whose scripts may run, and not a
    file that someone uploaded.
    """
    policy = response.get("Content-Security-Policy", "")
    if not (
        response.streaming
        or response.has_header("Content-Disposition")
        or "sandbox" in policy
    ):
        response[HEADER] = "1"
    return response


# Asks for the address of a redirect, instead of following it. See app.js.
FORM_HEADER = "X-Backroom-Form"
# Asks whether a form would get through, and says that this is the answer.
CHECK_HEADER = "X-Backroom-Check"


def tell_location(request, response):
    """
    A script that sends a form can't see where a redirect leads, and following it would
    use up the messages for that page.
    """
    if FORM_HEADER not in request.headers or not response.has_header("Location"):
        return response
    answer = HttpResponse()
    answer["X-Backroom-Location"] = response["Location"]
    answer.cookies = response.cookies
    return answer


def is_outdated(request):
    """Whether the page that asks was made with other files than the next one will be."""
    return request.headers.get("X-Backroom-Version", version()) != version()


def tell_outdated(request, response):
    """
    Turbo would load the page again for the new files, without what was typed. So let
    the script send a refused form in the ordinary way. See app.js.
    """
    if response.status_code == 422 and is_outdated(request):
        response["X-Backroom-Outdated"] = "1"


def keep_messages(request, response):
    """Leave messages for the next request, if this answer won't be shown."""
    headers = request.headers
    if "X-Turbo-Request-Id" not in headers or "Turbo-Frame" in headers:
        return
    if response.status_code != 200 or response.streaming:
        return
    # Set by app.js. After an upgrade, Turbo loads the page again for the new files.
    needs_reload = is_outdated(request)

    def check(response):
        if needs_reload or OURS not in response.content or RELOAD in response.content:
            messages.get_messages(request).used = False

    if hasattr(response, "add_post_render_callback"):
        response.add_post_render_callback(check)
    else:
        check(response)
