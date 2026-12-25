"""
What others are doing while a page is open: who else has this object open, and which
rows of a list are new, different or gone.

A page carries a signed note about itself. Every few seconds, while someone looks at it,
it sends that note back with a short digest of each row it shows. The answer is Turbo
Streams with what's different, and permissions are checked again each time. Nothing is
kept on the server, except who has which form open.

``hints.py`` can tell a page to ask right away, so these are the only addresses that
answer with anything about an object.
"""

import copy
import json
from datetime import timedelta
from time import monotonic
from types import SimpleNamespace

from django.core import signing
from django.core.exceptions import ValidationError
from django.db import DatabaseError, connections, models, router, transaction
from django.http import Http404, HttpResponse, QueryDict
from django.http.response import HttpResponseBase
from django.template.loader import render_to_string
from django.urls import resolve
from django.utils import timezone
from django.utils.crypto import get_random_string
from django.utils.http import escape_leading_slashes
from django.utils.module_loading import import_string

from . import (
    changes,
    compat,
    conf,
    conflicts,
    details,
    hints,
    older,
    progress,
    treeview,
)
from .listing import ListPage
from .models import Presence

SALT = "backroom.live"
# Not one that a page of another site can send, so there's no need for a token.
HEADER = "X-Backroom-Live"
WAIT_HEADER = "X-Backroom-Wait"
REST_HEADER = "X-Backroom-Rest"

# Seconds between two questions. With a stream, this only catches what it missed.
POLL = 10
STREAM = 40
# A tab in the background, with something typed in it. Browsers don't allow more.
HIDDEN = 60
# A slow list is asked for less often, so that one page never takes more than a
# fiftieth of the time of one server process.
SHARE = 50
# The same where the live process says that something changed, which can be all the time.
HINT_SHARE = 20
HINT_REST = 2

# More rows than this aren't followed, and new ones are counted up to MANY.
MAX_ROWS = 500
MANY = 100


def changed(what, using=None):
    """
    Say that an object changed, or anything of a model. Saving does so by itself.
    Call this after ``QuerySet.update()``, ``bulk_create()`` or SQL of your own.
    """
    hints.announce(what, using=using)


def is_on(model_admin):
    return conf.get("LIVE") and getattr(model_admin, "live", True)


def sign(user, **note):
    return older.sign_object(SALT, {"user": str(user.pk), **note})


def read(user, text):
    try:
        note = older.unsign_object(SALT, str(text))
    except (signing.BadSignature, ValueError) as error:
        raise Http404 from error
    if note["user"] != str(user.pk):
        # Someone else logged in since, in another tab.
        raise Http404
    return note


def attributes(user, model, key=None, **note):
    """What the template puts on the page, for ``live.js``."""
    label = model._meta.label_lower
    found = {
        "note": sign(user, model=label, key=key, **note),
        # Lets the server know a page from the same user's next one.
        "page": get_random_string(20),
    }
    if hints.is_on():
        found["topic"] = hints.sign(user, model, key)
    return found


# Lists


def mark(row, user, names):
    """
    Two digests of a row: of everything it shows, and of the stored values among that.
    If only the first is different, it's something like "3 minutes ago". In a tree, a
    third says where it is.
    """
    shown = [
        None if cell.value is None else (str(cell.value.content), cell.value.url)
        for cell in row.cells
    ]
    shown += [cell.value and cell.value.label for cell in row.cells]
    shown += [row.opened, [str(action.label) for action in row.actions]]
    obj = row.obj
    stored = conflicts.stored(obj, set(names) - obj.get_deferred_fields())
    values = [shown, stored]
    if row.tree:
        shown.append(row.tree.count)
        values.append(row.tree.parent)
    return "".join(
        conflicts.digest(user, type(obj), obj.pk, "", value)[:10] for value in values
    )


def column_names(view):
    """Columns that are fields of the object itself, which cost nothing to compare."""
    concrete = {field.name for field in view.opts.concrete_fields}
    return [name for _index, name in view.list_columns if name in concrete]


def mark_rows(view, page):
    names = column_names(view)
    for row in page.rows:
        row.mark = mark(row, view.request.user, names)


def follow_list(view, page, has_boxes):
    """For a list that's about to be shown."""
    cl, request = page.changelist, view.request
    if view.is_popup or not is_on(view.model_admin) or len(page.rows) > MAX_ROWS:
        return None
    view.list_columns = page.columns
    mark_rows(view, page)
    note = {
        "path": request.path_info,
        "query": request.GET.urlencode(),
        "boxes": has_boxes,
        "buttons": page.has_actions,
    }
    if page.pages or page.is_tree:
        # Rows on other pages, or in branches that are closed, aren't new. See arrivals().
        if isinstance(cl.model._meta.pk, (models.AutoField, models.IntegerField)):
            rows = view.model_admin.get_queryset(request).order_by("-pk")
            note["last"] = rows.values_list("pk", flat=True).first() or 0
        elif page.is_tree:
            note["last"] = None
        else:
            size = cl.list_per_page
            note["slice"] = [(cl.page_num - 1) * size, cl.page_num * size]
    return attributes(request.user, cl.model, **note)


def as_if_opened(request, note):
    """The request that would open the page this note came from."""
    page = copy.copy(request)
    page.method = "GET"
    page.GET = QueryDict(note["query"])
    page.POST = QueryDict()
    page.path_info = note["path"]
    page.path = f"{request.META.get('SCRIPT_NAME', '').rstrip('/')}{note['path']}"
    page.META = {
        **request.META,
        "REQUEST_METHOD": "GET",
        "PATH_INFO": note["path"],
        "QUERY_STRING": note["query"],
    }
    page.resolver_match = resolve(note["path"], getattr(request, "urlconf", None))
    return page


def arrivals(queryset, note, shown, gone):
    """How many objects belong in this list and aren't on the page."""
    keys = queryset.order_by().exclude(pk__in=shown).values_list("pk", flat=True)
    if note.get("last", 0) is None:
        return 0  # Nothing tells which are new.
    if "last" in note:
        return len(set(keys.filter(pk__gt=note["last"])[: MANY + 1]))
    if "slice" in note:
        # Keys such as UUIDs don't say which is new. But each new one moves another
        # onto this page, and each one that left makes room.
        now = queryset.values_list("pk", flat=True)[slice(*note["slice"])]
        return max(0, len({str(key) for key in now} - set(shown)) - gone)
    return len(set(keys[: MANY + 1]))


def list_changes(framework, model_admin, request, note, sent):
    """The rows to draw again, and what to offer above the list."""
    if not model_admin.has_view_or_change_permission(request):
        raise Http404
    marks = sent.get("rows")
    if not isinstance(marks, dict) or len(marks) > MAX_ROWS:
        raise Http404
    request = as_if_opened(request, note)
    try:
        changelist = compat.quiet_changelist(model_admin, request)
        rows = changelist.queryset.filter(pk__in=list(marks))
        changelist.result_list = list(rows)
    except (compat.IncorrectLookupParameters, ValidationError, ValueError) as error:
        raise Http404 from error
    view = framework.PAGES["list"](framework=framework, model_admin=model_admin)
    view.setup(request)
    view.changelist = changelist
    tree = treeview.find(view)
    formset = view.make_formset(queryset=rows) if view.can_edit else None
    page = ListPage(view, changelist, formset, only_rows=True)
    view.list_columns = page.columns
    if tree:
        tree.redress(page, changelist.queryset)
    names = column_names(view)
    different, waiting = [], 0
    for row in page.rows:
        row.key = str(row.obj.pk)
        row.mark = mark(row, request.user, names)
        before = str(marks.get(row.key, ""))
        if before == row.mark:
            continue
        if row.form is not None and any(cell.bound for cell in row.cells):
            # Never draw a box again that someone may be typing in.
            waiting += 1
            continue
        if tree and before[20:] and before[20:] != row.mark[20:]:
            # It's somewhere else now, with all that's inside it.
            waiting += 1
            continue
        row.is_news = before[10:20] != row.mark[10:20]
        different.append(row)
    opened = sent.get("open")
    news = []
    if isinstance(opened, dict) and details.are_offered(model_admin):
        rows = {str(row.obj.pk): row for row in page.rows if str(row.obj.pk) in opened}
        for key, row in list(rows.items())[: details.MOST_OPEN]:
            if not model_admin.has_view_or_change_permission(request, row.obj):
                continue
            found = details.draw(view, row.obj)
            if found["mark"] != opened[key]:
                news.append({**found, "key": key})
    left = {str(row.obj.pk) for row in page.rows}
    gone = [key for key in marks if key not in left]
    new = arrivals(changelist.queryset, note, list(marks), len(gone))
    return render_to_string(
        "backroom/live_list.html",
        {
            "rows": different,
            "details": news,
            "gone": gone,
            "new": f"{MANY}+" if new > MANY else new,
            "waiting": waiting,
            "url": f"{escape_leading_slashes(request.path)}?{note['query']}",
            "list": SimpleNamespace(has_actions=note["buttons"]),
            "action_form": note["boxes"],
            "action_checkbox_name": compat.ACTION_CHECKBOX_NAME,
        },
        request,
    )


# Forms


def seen(obj, user, names):
    """Tells whether the object's own fields are still the same."""
    return conflicts.digest(
        user, type(obj), obj.pk, "live", conflicts.stored(obj, names)
    )


def follow_object(view, obj, names):
    """For a form that's about to be shown."""
    if obj is None or view.is_popup or view.is_version or not is_on(view.model_admin):
        return None
    request, model_admin = view.request, view.model_admin
    if request.method == "POST":
        # This one holds what was typed.
        obj = model_admin.get_object(request, str(view.key_of(obj)))
        if obj is None:
            return None
    concrete = {field.name for field in obj._meta.concrete_fields}
    names = sorted(
        name
        for name in concrete.intersection(n for n in names if isinstance(n, str))
        if not changes.is_secret_name(name, model_admin)
    )
    return attributes(
        request.user,
        # The registered one. An object can be of a proxy that its manager chose.
        view.opts.model,
        str(obj.pk),
        names=names,
        seen=seen(obj, request.user, names),
        log=compat.last_log_key(),
        path=request.path_info,
        query=request.GET.urlencode(),
    )


def presence_key(model, key, user):
    text = json.dumps([model, key, str(user.pk)])
    return older.digest("backroom.presence", text)[:40]


def can_record():
    """
    Whether noting who has a form open can't get in the way of a save. In SQLite, a
    transaction that has read something fails at once if anyone else writes before it
    does, unless it said from the start that it's going to write.
    """
    database = connections[router.db_for_write(Presence)]
    mode = database.settings_dict["OPTIONS"].get("transaction_mode") or ""
    return database.vendor != "sqlite" or mode.upper() in ("IMMEDIATE", "EXCLUSIVE")


def announce_presence(label, note, user, sent, wait):
    """Note down that this user has the form open, or has left it."""
    page = str(sent.get("page", ""))[:40]
    key = presence_key(label, note["key"], user)
    known = Presence.objects.filter(key=key)
    now = timezone.now()
    if sent.get("leaves"):
        is_news = bool(known.filter(page=page).delete()[0])
    else:
        name = user.get_full_name() if hasattr(user, "get_full_name") else ""
        values = {
            "name": (name or user.get_username())[:200],
            "page": page,
            "is_editing": bool(sent.get("editing")),
            "until": now + timedelta(seconds=wait * 2.5),
        }
        before = known.values("is_editing", "until").first()
        is_news = (
            before is None
            or before["until"] < now
            or before["is_editing"] != values["is_editing"]
        )
        if before is None:
            Presence.objects.filter(until__lt=now).delete()
            own = {"model": label, "object_id": note["key"][:200]}
            Presence.objects.bulk_create(
                [Presence(key=key, user_id=str(user.pk), **own, **values)],
                ignore_conflicts=True,
            )
        else:
            known.update(**values)
    if is_news:
        hints.send(label, note["key"], "presence")


def others(label, note, user):
    """Names of the others who have this form open: those who typed, and the rest."""
    found = Presence.objects.filter(
        model=label, object_id=note["key"][:200], until__gte=timezone.now()
    ).exclude(user_id=str(user.pk))
    names = {True: [], False: []}
    for name, is_editing in found.order_by("name").values_list("name", "is_editing"):
        names[is_editing].append(name)
    return names[True], names[False]


def few(names):
    """At most three names. "Ana, Ben, Cleo +2" needs no translation."""
    more = f" +{len(names) - 3}" if len(names) > 3 else ""
    return ", ".join(names[:3]) + more


def object_changes(framework, model_admin, request, note, sent, wait):
    page = as_if_opened(request, note)
    try:
        obj = model_admin.get_object(page, note["key"])
    except (ValidationError, ValueError):
        obj = None
    if obj is not None and not model_admin.has_view_or_change_permission(page, obj):
        raise Http404
    # The same for a proxy, which can have an admin of its own.
    label = model_admin.opts.concrete_model._meta.label_lower
    editing, looking = [], []
    try:
        # Its table is missing until "migrate" has run. The rest works without.
        with transaction.atomic(using=Presence.objects.db):
            if not can_record():
                pass
            elif obj is None or sent.get("leaves"):
                announce_presence(
                    label, note, request.user, {**sent, "leaves": True}, wait
                )
            elif model_admin.has_change_permission(page, obj):
                announce_presence(label, note, request.user, sent, wait)
            if obj is not None and can_record():
                editing, looking = others(label, note, request.user)
    except DatabaseError:
        editing, looking = [], []
    entry, is_changed = None, False
    if obj is not None and not sent.get("leaves"):
        entry = compat.newest_change(obj, note["log"])
        now = seen(obj, request.user, note["names"])
        is_changed = entry is not None or now != note["seen"]
    changed_by = ""
    if entry is not None and entry.user_id != request.user.pk:
        changed_by = entry.user.get_full_name() or entry.user.get_username()
    return render_to_string(
        "backroom/live_object.html",
        {
            "is_gone": obj is None,
            "is_changed": is_changed,
            "changed_by": changed_by,
            "editing": few(editing),
            "editing_count": len(editing),
            "looking": few(looking),
            "looking_count": len(looking),
            "url": escape_leading_slashes(page.get_full_path()),
        },
        request,
    )


# What this user started


def follow_progress(request):
    items = progress.for_page(request)
    if not items:
        return {}
    is_running = any(item.is_running for item in items)
    return {
        "items": items,
        "note": sign(request.user, progress=[item.key for item in items]),
        # Without asking, they can still be closed.
        "after": 1 if is_running and conf.get("LIVE") else -1,
    }


# The home page


def home_parts(request):
    """What the project's function returns, which may also be a page of its own."""
    home = conf.get("HOME")
    return import_string(home)(request) if home else None


def draw_part(request, part, index):
    html = render_to_string(part.template, {"part": part}, request)
    mark = older.digest("backroom.home", html)[:20]
    return {"index": index, "html": html, "mark": mark}


def follow_home(request, parts):
    if not parts or not conf.get("LIVE") or not conf.get("HOME_REFRESH"):
        return None
    note = sign(
        request.user,
        home=len(parts),
        path=request.path_info,
        query=request.GET.urlencode(),
    )
    return {"note": note, "after": conf.get("HOME_REFRESH")}


def home_changes(framework, request, note, sent):
    parts = home_parts(as_if_opened(request, note))
    # With more or fewer parts, nobody can say which is which. The next visit has them.
    if isinstance(parts, HttpResponseBase) or len(parts or []) != note["home"]:
        return ""
    marks = sent.get("marks")
    marks = marks if isinstance(marks, dict) else {}
    drawn = [draw_part(request, part, index) for index, part in enumerate(parts)]
    news = [part for part in drawn if marks.get(str(part["index"])) != part["mark"]]
    return render_to_string("backroom/live_home.html", {"parts": news})


# The address


def leave_session_alone(request):
    """
    A page that's open isn't someone at work. With ``SESSION_SAVE_EVERY_REQUEST``, this
    would keep them logged in for as long as it is.
    """
    if hasattr(request, "session"):
        request.session = UnsavedSession(request.session)


class UnsavedSession:
    """
    For middleware, which may still use the session afterwards. Django's own asks whether
    it was changed before it saves, and saves nothing if there's no answer. Others may want
    to know whether it was used or is empty, such as django-structlog's and django-hijack's.
    """

    def __init__(self, session):
        self._session = session

    @property
    def modified(self):
        raise AttributeError("modified")

    @modified.setter
    def modified(self, value):
        """Nothing is saved, whoever sets this."""

    def __getattr__(self, name):
        if name in ("modified", "_session"):
            raise AttributeError(name)
        return getattr(self._session, name)

    def __contains__(self, key):
        return key in self._session

    def __getitem__(self, key):
        return self._session[key]

    def __setitem__(self, key, value):
        self._session[key] = value

    def __delitem__(self, key):
        del self._session[key]


def may_see(framework, request, label):
    """Whether they may still open anything of this model, or of a proxy of it."""
    return any(
        model._meta.concrete_model._meta.label_lower == label
        and is_on(model_admin)
        and model_admin.has_view_or_change_permission(request)
        for model, model_admin in compat.model_admins(framework.site)
    )


def answer(framework, request):
    """What's new for one page. The site's ``has_permission()`` was checked."""
    if request.method != "POST" or HEADER not in request.headers:
        raise Http404
    started = monotonic()
    try:
        sent = json.loads(request.body)
        note = read(request.user, sent["note"])
        is_hidden, has_stream = bool(sent.get("hidden")), bool(sent.get("stream"))
    except (KeyError, TypeError, ValueError) as error:
        raise Http404 from error
    if "progress" in note:
        items, wait = progress.answer(request.user, note, sent)
        html = render_to_string("backroom/live_progress.html", {"items": items})
        return respond(html, started, max(wait, HIDDEN) if wait and is_hidden else wait)
    if "home" in note:
        if not conf.get("LIVE"):
            raise Http404
        html = home_changes(framework, request, note, sent)
        every = conf.get("HOME_REFRESH")
        return respond(html, started, max(every or 0, HIDDEN if is_hidden else 1))
    model_admin = next(
        (
            model_admin
            for model, model_admin in compat.model_admins(framework.site)
            if model._meta.label_lower == note["model"]
        ),
        None,
    )
    if model_admin is None or not is_on(model_admin):
        raise Http404
    wait = HIDDEN if is_hidden else STREAM if has_stream else POLL
    if note["key"] is None:
        html = list_changes(framework, model_admin, request, note, sent)
    else:
        html = object_changes(framework, model_admin, request, note, sent, wait)
    return respond(html, started, wait)


def respond(html, started, wait):
    """``wait`` is the seconds until the page should ask again, or 0 for never."""
    response = HttpResponse(html, content_type="text/vnd.turbo-stream.html")
    took = monotonic() - started
    response[WAIT_HEADER] = str(round(max(wait, took * SHARE)) if wait else 0)
    response[REST_HEADER] = str(round(max(HINT_REST, took * HINT_SHARE)))
    return response


__all__ = ["answer", "follow_list", "follow_object", "is_on"]
