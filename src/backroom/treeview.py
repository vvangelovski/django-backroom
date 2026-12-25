"""
What the list of a tree does beyond an ordinary one: open a branch, find where to move a
row, and move it. ``trees.py`` knows the trees, and ``tree.js`` is the other end of this.

It all has the address of the list, so a project's own guards around that apply here too.
"""

import copy
import re
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import router, transaction
from django.http import HttpResponseBadRequest, JsonResponse, QueryDict
from django.shortcuts import render
from django.utils.translation import gettext as _

from . import actions, compat, live, packages, trees

# Asks for something other than the page.
ASK = "_tree"
MOVE = "_tree_move"
# Rows of a branch to show at first, and how many more each time.
STEP = 100
# Branches that can be drawn at once, and rows in each.
MOST_OPEN = 100
MOST_ROWS = 10000
# Without search fields, names are looked through one by one.
MOST_NAMES = 2000
# These don't narrow or sort the list.
HARMLESS = {
    compat.PAGE_VAR,
    compat.ALL_VAR,
    compat.POPUP_VAR,
    compat.TO_FIELD_VAR,
    compat.ERROR_FLAG,
    "_facets",
}


@dataclass
class Place:
    """Where a row is in the tree."""

    level: int = 0
    parent: str = ""
    count: int = 0
    is_open: bool = False
    can_move: bool = False
    # For a list that isn't drawn as a tree, with the rows around it.
    is_flat: bool = False
    path: list = field(default_factory=list)
    # For the rows of a branch that aren't shown yet: how many are.
    shown: int = 0


@dataclass
class More:
    """Offers the rest of a branch."""

    place: Any
    mark: str = ""


def find(view):
    """For a list that's about to be shown, or ``None`` if it has no tree."""
    # Treebeard's own list would now leave out all but the top level.
    vars(view.request).pop("_treebeard_parent_id", None)
    tree = trees.find(view.model_admin)
    return TreeList(view, tree) if tree else None


class TreeList:
    def __init__(self, view, tree):
        self.view, self.tree = view, tree
        self.asked = view.request.GET
        if any(name.startswith(ASK) for name in self.asked):
            query = self.asked.copy()
            for name in [n for n in query if n.startswith(ASK)]:
                del query[name]
            view.request.GET = query
        self.is_flat = any(name not in HARMLESS for name in view.request.GET)
        self.can_move = tree.can_move and not view.is_popup and self.may_move()
        self.all_rows = None
        self.known_names = {}
        self.settle()

    def may_move(self, obj=None):
        """What the form of an object keeps from being moved, this can't know."""
        allowed = self.model_admin.has_change_permission(self.request, obj)
        check = getattr(self.model_admin, "has_move_permission", None)
        return allowed and (check is None or check(self.request, obj))

    def settle(self):
        """What django-mptt's own list needs, and ours doesn't."""
        model_admin = self.view.model_admin
        if not hasattr(model_admin, "mptt_level_indent"):
            return
        self.view.model_admin = ours = copy.copy(model_admin)
        ours.mptt_level_indent = 0
        owner = packages.owner_of(type(model_admin), "list_per_page")
        if packages.package_of(owner) == "mptt":
            ours.list_per_page = STEP

    @property
    def model_admin(self):
        return self.view.model_admin

    @property
    def request(self):
        return self.view.request

    def answer(self):
        """For a request from ``tree.js``. ``None`` for any other."""
        if self.request.method == "POST":
            return self.move() if MOVE in self.request.POST else None
        asks = {"rows": self.draw, "targets": self.targets}.get(self.asked.get(ASK))
        if asks is None:
            return None
        try:
            return asks()
        except (compat.IncorrectLookupParameters, ValidationError, ValueError):
            return HttpResponseBadRequest()

    def narrow(self, rows):
        self.all_rows = rows
        return self.tree.top(rows)

    def everything(self):
        """All that this person may see, for what's around a row."""
        return self.model_admin.get_queryset(self.request)

    def rows(self):
        """The rows of the tree: all of them, unless a filter applies by default."""
        return compat.quiet_changelist(self.model_admin, self.request).queryset

    def one(self, rows, key):
        try:
            return rows.filter(pk=key).first() if key else None
        except (ValidationError, ValueError, TypeError):
            return None

    # Rows

    def dress(self, page, rows=None):
        """Say where each row of this page is."""
        rows = self.all_rows if rows is None else rows
        objects = [row.obj for row in page.rows]
        counts = {} if self.is_flat else self.tree.counts(rows, objects)
        paths = self.tree.paths(self.everything(), objects) if self.is_flat else {}
        for row in page.rows:
            pk = row.obj.pk
            path = self.names(paths.get(pk, []), row.name)[:-1]
            place = Place(count=counts.get(pk, 0), path=path)
            place.is_flat = self.is_flat
            self.allow(row.obj, place)
            row.tree = place

    def allow(self, obj, place):
        if self.can_move and not self.is_flat:
            place.can_move = self.may_move(obj)

    def redress(self, page, rows):
        """The same for rows from anywhere in the tree. See ``live.py``."""
        objects = [row.obj for row in page.rows]
        paths = self.tree.paths(rows, objects)
        self.dress(page, rows)
        if self.is_flat:
            return
        for row in page.rows:
            around = paths[row.obj.pk]
            if None in around:
                # Hidden ones cut the tree off there.
                around = around[len(around) - around[::-1].index(None) :]
            row.tree.level = len(around)
            row.tree.parent = str(around[-1].pk) if around else ""

    def draw(self):
        """The rows of one branch, or of the whole page, with those that are open."""
        opened = {}
        for part in self.asked.get("_tree_open", "").split(",")[:MOST_OPEN]:
            key, _colon, number = part.partition(":")
            shown = int(number) if number.isdigit() else STEP
            opened[compat.unquote(key)] = min(max(shown, STEP), MOST_ROWS)
        key = self.asked.get("_tree_inside")
        if key:
            changelist = compat.quiet_changelist(self.model_admin, self.request)
            rows = changelist.queryset
            node = self.one(rows, compat.unquote(key))
            if node is None:
                return render(self.request, "backroom/tree_rows.html", {"rows": []})
            level = max(0, min(int(self.asked.get("_tree_level") or 0), 1000))
            found = self.branch(rows, node, level, opened)
        else:
            changelist = compat.open_list(self.model_admin, self.request, self.narrow)
            rows = self.all_rows
            found = self.walk(rows, list(changelist.result_list), 0, "", opened)
        return self.render(changelist, found)

    def walk(self, rows, nodes, level, parent, opened):
        """``(object, place)`` for these and what's open inside them."""
        found = []
        counts = self.tree.counts(rows, nodes)
        for node in nodes:
            key = str(node.pk)
            place = Place(level=level, parent=parent, count=counts.get(node.pk, 0))
            self.allow(node, place)
            found.append((node, place))
            if place.count and key in opened:
                place.is_open = True
                found += self.branch(rows, node, level + 1, opened)
        return found

    def branch(self, rows, node, level, opened):
        key = str(node.pk)
        shown = opened.get(key, STEP)
        nodes = list(self.tree.inside(rows, node)[: shown + 1])
        found = self.walk(rows, nodes[:shown], level, key, opened)
        if len(nodes) > shown and shown < MOST_ROWS:
            found.append((None, Place(level=level, parent=key, shown=shown)))
        return found

    def render(self, changelist, found):
        from .listing import ListPage

        view, request = self.view, self.request
        changelist.result_list = [obj for obj, _place in found if obj is not None]
        page = ListPage(view, changelist, only_rows=True)
        view.list_columns = page.columns
        drawn = iter(page.rows)
        rows = []
        for obj, place in found:
            if obj is None:
                rows.append(More(place))
                continue
            row = next(drawn)
            row.tree = place
            rows.append(row)
        if live.is_on(self.model_admin) and not view.is_popup:
            live.mark_rows(view, page)
        has_boxes = not view.is_popup and compat.action_form(self.model_admin, request)
        context = {
            "rows": rows,
            "list": SimpleNamespace(has_actions=self.has_buttons),
            "action_form": has_boxes,
            "action_checkbox_name": compat.ACTION_CHECKBOX_NAME,
            "columns": len(page.columns) + bool(has_boxes) + self.has_buttons,
        }
        return render(request, "backroom/tree_rows.html", context)

    @property
    def has_buttons(self):
        """The same for each part of the page, whichever rows are in it."""
        names = () if self.view.is_popup else actions.names(self.model_admin, "row")
        return bool(names)

    # Where to

    def names(self, path, name):
        """What the rows around one are called, outermost first, and then itself."""
        for node in path:
            # Many rows have the same ones around them.
            if node is not None and node.pk not in self.known_names:
                self.known_names[node.pk] = str(node)
        found = []
        for text in [
            *("…" if n is None else self.known_names[n.pk] for n in path),
            name,
        ]:
            # Some have those around them in their own names, such as "Drinks > Tea".
            if found and re.match(rf"{re.escape(found[-1])}\s*[>/›»→:|]", text):
                found.pop()
            found.append(text)
        return found

    def targets(self):
        """Rows to move one to, as ``ComboboxController`` in ``app.js`` takes them."""
        if not self.can_move:
            raise PermissionDenied
        term = self.asked.get("_tree_term", "").strip()
        number = self.asked.get("_tree_page", "")
        is_page = number.isdecimal() and len(number) < 8
        start = max(int(number) - 1, 0) * 20 if is_page else 0
        rows = self.rows()
        moving = compat.unquote(self.asked.get("_tree_row", ""))
        found = rows.order_by(*self.tree.order)
        if term and self.model_admin.get_search_fields(self.request):
            found, duplicates = self.model_admin.get_search_results(
                self.request, found, term
            )
            found = found.distinct() if duplicates else found
        elif term:
            found = [
                node for node in found[:MOST_NAMES] if term.lower() in str(node).lower()
            ]
        nodes = list(found[start : start + 21])
        paths = self.tree.paths(self.everything(), nodes)
        return JsonResponse(
            {
                "results": [
                    {
                        "id": str(node.pk),
                        "text": " › ".join(self.names(paths[node.pk], str(node))),
                    }
                    for node in nodes[:20]
                    # Nothing fits into itself.
                    if str(node.pk) != moving
                    and moving not in {str(p.pk) for p in paths[node.pk] if p}
                ],
                "pagination": {"more": len(nodes) > 20},
            }
        )

    # Moving

    def move(self):
        view, request, sent = self.view, self.request, self.request.POST
        if not self.can_move:
            raise PermissionDenied
        # As the page had it when it was drawn.
        request.GET = QueryDict()
        using = router.db_for_write(view.opts.model)
        try:
            with transaction.atomic(using=using), packages.recording(
                self.model_admin, request
            ):
                context = self.carry_out(sent)
        except trees.Refused as error:
            return render(
                request,
                "backroom/tree_message.html",
                {"problem": str(error)},
                status=409,
            )
        return render(request, "backroom/tree_message.html", context)

    def carry_out(self, sent):
        tree, rows, request = self.tree, self.rows(), self.request
        node = self.one(rows, sent[MOVE])
        place = sent.get("place")
        target = self.one(rows, sent.get("target"))
        if place not in trees.PLACES or (target is None and place != trees.INSIDE):
            raise trees.Refused(gone())
        if node is None or (target is None and sent.get("target")):
            raise trees.Refused(gone())
        if tree.sorts and place != trees.INSIDE:
            raise trees.Refused(_("This tree is sorted by itself."))
        before = self.around(rows, [n for n in (node, target) if n])
        for name, one in [("was", node), ("target_was", target)]:
            if one and name in sent and sent[name] != key_of(before[one.pk]):
                raise trees.Refused(changed())
        beside = self.neighbours(rows, node, before[node.pk])
        # Only for undoing: elsewhere, rows beside it may come and go.
        if "beside" in sent and sent["beside"] != ",".join(beside):
            raise trees.Refused(changed())
        parent = target if place == trees.INSIDE else before[target.pk]
        can_change = self.model_admin.has_change_permission
        if not self.may_move(node):
            raise trees.Refused(_("You may not move “%s”.") % node)
        if parent is HIDDEN or (parent is not None and not can_change(request, parent)):
            raise trees.Refused(_("You may not move anything there."))
        name = str(node)
        if target is not None:
            tree.move(request, node, place, target)
        elif last := tree.last_root(rows, node):
            tree.move_to_top(request, node, last)
        elif before[node.pk] is not None:
            raise trees.Refused(_("You may not move anything there."))
        if "undo" in sent:
            return {"text": _("“%s” is back where it was.") % name}
        return {
            "text": self.describe(name, place, target),
            "undo": self.way_back(node.pk, before[node.pk], beside),
        }

    def around(self, rows, nodes):
        """The parent of each: ``None`` at the top, or ``HIDDEN``."""
        parents = self.tree.parents(rows, nodes)
        return {
            node.pk: (parents[node.pk] or HIDDEN) if node.pk in parents else None
            for node in nodes
        }

    def neighbours(self, rows, node, parent):
        """The keys of the rows above and below it, or nothing in their place."""
        parent = None if parent is HIDDEN else parent
        keys = list(self.tree.siblings(rows, parent).values_list("pk", flat=True))
        index = keys.index(node.pk) if node.pk in keys else 0
        above = keys[index - 1] if index else ""
        below = keys[index + 1] if index + 1 < len(keys) else ""
        return str(above), str(below)

    def describe(self, name, place, target):
        if target is None:
            return _("Moved “%s” to the top level.") % name
        return {
            trees.INSIDE: _("Moved “%(name)s” into “%(other)s”."),
            trees.BEFORE: _("Moved “%(name)s” above “%(other)s”."),
            trees.AFTER: _("Moved “%(name)s” below “%(other)s”."),
        }[place] % {"name": name, "other": target}

    def way_back(self, pk, parent, beside):
        """What to send to undo this, unless it came from somewhere hidden."""
        if parent is HIDDEN:
            return None
        rows = self.rows()
        node = rows.filter(pk=pk).first()
        if node is None:
            return None
        now = self.around(rows, [node])[pk]
        above, below = beside
        if self.tree.sorts or not (above or below):
            place, target = trees.INSIDE, key_of(parent)
        else:
            place = trees.BEFORE if below else trees.AFTER
            target = below or above
        back = {
            MOVE: str(pk),
            "place": place,
            "target": target,
            "was": key_of(now),
            "beside": ",".join(self.neighbours(rows, node, now)),
            "undo": "1",
        }
        if place != trees.INSIDE:
            back["target_was"] = key_of(parent)
        return back


# The parent of a row, if this person may not see it.
HIDDEN = object()


def key_of(parent):
    """As ``data-parent`` has it, where a row with a hidden parent is at the top."""
    return "" if parent is None or parent is HIDDEN else str(parent.pk)


def gone():
    return _("One of these rows is gone. Nothing was moved.")


def changed():
    return _("Someone else has changed this part of the tree. Nothing was moved.")
