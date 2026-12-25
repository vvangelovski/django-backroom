"""
Trees of django-treebeard and django-mptt, as our list needs them.

Each kind of tree gets a class that answers the same questions: what's at the top, what's
inside a row, what a row is inside of, and how to move it. The packages do the moving, so
nothing about a project's models or data changes.

``rows`` is always the queryset of what this person may see. A row whose parent isn't in
it is at the top for them. Neither package is imported here unless a ``ModelAdmin`` uses it.
"""

import copy
from importlib import import_module

from django.db.models import (
    CharField,
    Count,
    Exists,
    ExpressionWrapper,
    IntegerField,
    OuterRef,
    Q,
    Subquery,
    Value,
)
from django.db.models.functions import Length, Substr
from django.http import QueryDict
from django.utils.translation import gettext as _

from . import packages

INSIDE, BEFORE, AFTER = PLACES = ("inside", "before", "after")


class Refused(Exception):
    """A move that the package or a project's own rule doesn't allow, and why."""


def find(model_admin):
    """The tree this list shows, or ``None`` for an ordinary list."""
    if getattr(model_admin, "list_editable", None):
        # Its boxes belong to one form for the whole page, and branches come later.
        return None
    kind = kind_of(type(model_admin), model_admin.model)
    return kind(model_admin) if kind else None


def kind_of(cls, model):
    used = {packages.package_of(base) for base in cls.__mro__}
    if "mptt" in used and hasattr(model, "_mptt_meta"):
        return MpttTree
    if "treebeard" in used:
        for base in model.__mro__:
            if packages.package_of(base) == "treebeard" and base.__name__ in KINDS:
                return KINDS[base.__name__]
    return None


class Tree:
    # Whether a row's place among its neighbours follows from its fields.
    sorts = False
    can_move = False
    order = ()

    def __init__(self, model_admin):
        self.model_admin = model_admin
        self.model = model_admin.model

    def top(self, rows):
        if not rows.query.where:
            # Everything, so nothing can be hidden.
            return self.roots(rows).order_by(*self.order)
        # Not in filter(), which Django 2.2 doesn't take.
        found = rows.annotate(is_inside=Exists(self.around(rows.order_by())))
        return found.filter(is_inside=False).order_by(*self.order)

    def roots(self, rows):
        """Those that are really at the top."""
        raise NotImplementedError

    def around(self, rows):
        """For a subquery: the parent of the row that it's about."""
        raise NotImplementedError

    def inside(self, rows, node):
        raise NotImplementedError

    def counts(self, rows, nodes):
        """How many rows are directly inside each of these, by primary key."""
        raise NotImplementedError

    def plain(self, rows):
        """To count them, which a ``get_queryset()`` that counts something would mix up."""
        rows = rows.order_by()
        if not rows.query.annotations:
            return rows
        return self.model._base_manager.filter(pk__in=rows.values("pk"))

    def parents(self, rows, nodes):
        """The parent of each that has one, by primary key. ``None`` if it's hidden."""
        raise NotImplementedError

    def paths(self, rows, nodes):
        """The rows around each, outermost first. ``None`` stands for a hidden one."""
        found = {node.pk: [] for node in nodes}
        # Which of these each row that's still to be looked up is around.
        waiting = {node.pk: ([node.pk], node) for node in nodes}
        while waiting:
            parents = self.parents(rows, [node for _keys, node in waiting.values()])
            following = {}
            for pk, parent in parents.items():
                # Two moves at once can leave rows inside each other. Go around once.
                keys = [key for key in waiting[pk][0] if parent not in found[key]]
                for key in keys:
                    found[key].insert(0, parent)
                if parent is not None and keys:
                    following.setdefault(parent.pk, ([], parent))[0].extend(keys)
            waiting = following
        return found

    def siblings(self, rows, parent):
        return self.inside(rows, parent) if parent is not None else self.top(rows)

    def last_root(self, rows, node):
        return self.roots(rows).order_by(*self.order).exclude(pk=node.pk).last()

    def move(self, request, node, place, target):
        """Raises ``Refused``. Who may do this has been checked."""
        raise NotImplementedError

    def move_to_top(self, request, node, last):
        """``last`` is another row there."""
        self.move(request, node, AFTER, last)

    def log(self, request, node, parent):
        text = (
            _("Moved into “%s”.") % parent if parent else _("Moved to the top level.")
        )
        self.model_admin.log_change(request, node, text)


class ParentTree(Tree):
    """A tree whose rows name their parent."""

    parent = "parent"

    @property
    def parent_id(self):
        return self.model._meta.get_field(self.parent).attname

    def roots(self, rows):
        return rows.filter(**{f"{self.parent}__isnull": True})

    def around(self, rows):
        return rows.filter(pk=OuterRef(self.parent_id))

    def inside(self, rows, node):
        return rows.filter(**{self.parent_id: node.pk}).order_by(*self.order)

    def counts(self, rows, nodes):
        found = self.plain(rows).filter(
            **{f"{self.parent_id}__in": [node.pk for node in nodes]}
        )
        found = found.values(self.parent_id).annotate(inside=Count("pk", distinct=True))
        return dict(found.values_list(self.parent_id, "inside"))

    def parents(self, rows, nodes):
        wanted = {node.pk: getattr(node, self.parent_id) for node in nodes}
        wanted = {pk: parent for pk, parent in wanted.items() if parent is not None}
        found = rows.in_bulk(set(wanted.values())) if wanted else {}
        return {pk: found.get(parent) for pk, parent in wanted.items()}


class MpttTree(ParentTree):
    def __init__(self, model_admin):
        super().__init__(model_admin)
        options = self.model._mptt_meta
        self.parent = options.parent_attr
        self.order = (options.tree_id_attr, options.left_attr)
        self.sorts = bool(options.order_insertion_by)
        # Only the class for dragging has this.
        self.can_move = hasattr(model_admin, "_move_node")

    @property
    def has_own_rules(self):
        cls = type(self.model_admin)
        return any(
            packages.package_of(packages.owner_of(cls, name)) != "mptt"
            for name in ("move_node", "_move_node")
            if hasattr(cls, name)
        )

    def move(self, request, node, place, target):
        if self.sorts and not self.has_own_rules:
            # Its method for moving ignores the order.
            parent = target if place == INSIDE else None
            setattr(node, self.parent, parent)
            try:
                node.save()
            except import_module("mptt.exceptions").InvalidMove as error:
                raise Refused(str(error)) from error
            self.log(request, node, parent)
            return
        # What its own script sends. This checks, moves and writes the history.
        asked = copy.copy(request)
        asked.POST = QueryDict(mutable=True)
        asked.POST.update(
            {
                "cmd": "move_node",
                "position": {INSIDE: "last-child", BEFORE: "left", AFTER: "right"}[
                    place
                ],
                "cut_item": str(node.pk),
                "pasted_on": str(target.pk),
            }
        )
        # We say what happened ourselves.
        asked._messages = said = Said()
        answer = self.model_admin._move_node(asked)
        if not answer.content.startswith(b"OK"):
            raise Refused(" ".join(said))


class Said(list):
    """Takes messages in place of the list that the next page shows."""

    def add(self, level, message, extra_tags=""):
        self.append(str(message))


class TreebeardTree(Tree):
    def __init__(self, model_admin):
        super().__init__(model_admin)
        self.sorts = bool(self.model.node_order_by)
        self.can_move = not packages.own_moves(type(model_admin))

    def ask(self, name, node, *args):
        """From version 5 on, the manager has what was on the nodes before."""
        manager = self.model.objects
        if hasattr(manager, name):
            return getattr(manager, name)(node, *args)
        return getattr(node, name)(*args)

    def inside(self, rows, node):
        found = self.ask("get_children", node).order_by().values("pk")
        return rows.filter(pk__in=found).order_by(*self.order)

    def move(self, request, node, place, target):
        parent = target if place == INSIDE else self.ask("get_parent", target)
        if self.sorts:
            position = "sorted-child" if place == INSIDE else "sorted-sibling"
        else:
            position = {INSIDE: "last-child", BEFORE: "left", AFTER: "right"}[place]
        errors = import_module("treebeard.exceptions")
        try:
            self.ask("move", node, target, position)
        except (
            errors.InvalidMoveToDescendant,
            errors.InvalidPosition,
            errors.MissingNodeOrderBy,
            errors.PathOverflow,
        ) as error:
            raise Refused(str(error)) from error
        # As its own list does, for signals of the project's.
        node = self.model.objects.get(pk=node.pk)
        node.save()
        self.log(request, node, parent)


class PathTree(TreebeardTree):
    """``MP_Node``: each row's path starts with its parent's."""

    order = ("path",)

    def roots(self, rows):
        return rows.filter(depth=1)

    def path_around(self, path):
        """The parent's, which is the start of this one."""
        # Django 2.2 can't tell by itself what comes out.
        length = ExpressionWrapper(
            Length(path) - Value(self.model.steplen), output_field=IntegerField()
        )
        return Substr(path, Value(1), length, output_field=CharField())

    def around(self, rows):
        path = OuterRef("path")
        return rows.filter(
            path=self.path_around(path),
        )

    def counts(self, rows, nodes):
        if not rows.query.where:
            return {node.pk: node.numchild for node in nodes}
        found = self.plain(rows).annotate(inside_of=self.path_around("path"))
        found = found.filter(inside_of__in=[node.path for node in nodes])
        found = found.values("inside_of").annotate(inside=Count("pk", distinct=True))
        counted = dict(found.values_list("inside_of", "inside"))
        return {node.pk: counted.get(node.path, 0) for node in nodes}

    def parents(self, rows, nodes):
        wanted = {n.pk: n.path[: -self.model.steplen] for n in nodes if n.depth > 1}
        found = rows.filter(path__in=set(wanted.values())) if wanted else ()
        found = {parent.path: parent for parent in found}
        return {pk: found.get(path) for pk, path in wanted.items()}


class RangeTree(TreebeardTree):
    """``NS_Node``: each row's two numbers are between its parent's."""

    order = ("tree_id", "lft")

    def roots(self, rows):
        return rows.filter(lft=1)

    def around(self, rows):
        return rows.filter(
            tree_id=OuterRef("tree_id"),
            lft__lt=OuterRef("lft"),
            rgt__gt=OuterRef("rgt"),
            depth=OuterRef("depth") - Value(1),
        )

    def counts(self, rows, nodes):
        nodes = [node for node in nodes if node.rgt - node.lft > 1]
        inside = self.plain(rows).filter(
            tree_id=OuterRef("tree_id"),
            lft__gt=OuterRef("lft"),
            rgt__lt=OuterRef("rgt"),
            depth=OuterRef("depth") + Value(1),
        )
        inside = inside.values("depth").annotate(inside=Count("pk", distinct=True))
        found = self.model._base_manager.filter(pk__in=[node.pk for node in nodes])
        found = found.annotate(
            inside=Subquery(inside.values("inside"), output_field=IntegerField())
        )
        return {pk: number or 0 for pk, number in found.values_list("pk", "inside")}

    def parents(self, rows, nodes):
        wanted = [node for node in nodes if node.lft > 1]
        if not wanted:
            return {}
        query = Q()
        for node in wanted:
            query |= Q(
                tree_id=node.tree_id,
                lft__lt=node.lft,
                rgt__gt=node.rgt,
                depth=node.depth - 1,
            )
        found = list(rows.filter(query))
        return {
            node.pk: next(
                (
                    parent
                    for parent in found
                    if parent.tree_id == node.tree_id
                    and parent.lft < node.lft
                    and parent.rgt > node.rgt
                    and parent.depth == node.depth - 1
                ),
                None,
            )
            for node in wanted
        }


class ListTree(ParentTree, TreebeardTree):
    """``AL_Node``: each row names its parent, and has a number among its siblings."""

    def __init__(self, model_admin):
        super().__init__(model_admin)
        self.order = tuple(self.model.node_order_by or ["sib_order"])


KINDS = {"MP_Node": PathTree, "NS_Node": RangeTree, "AL_Node": ListTree}
