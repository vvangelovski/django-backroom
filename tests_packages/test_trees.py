"""Lists that are a tree, of django-treebeard and django-mptt."""

import re
from html import unescape
from unittest import mock

from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import User
from django.db import connection
from django.db.models import Count
from django.test.utils import CaptureQueriesContext
from library.admin import TopicAdmin
from library.models import Aisle, Area, Genre, Lesson, Shelf, Topic, Zone
from mptt.exceptions import InvalidMove
from mptt.models import MPTTModel

from backroom import trees
from backroom.checks import check_model_admins
from tests.e2e.browser import BrowserTestCase

from .test_packages import PackageTestCase

BY_HAND = [Topic, Zone, Area, Shelf]
SORTED = [Genre, Aisle]


def add(model, name, parent=None):
    if issubclass(model, MPTTModel):
        parent = parent and model.objects.get(pk=parent.pk)
        return model.objects.create(name=name, parent=parent)
    if parent is None:
        return model.add_root(name=name)
    return model.objects.get(pk=parent.pk).add_child(name=name)


def plant(model):
    """a (a1, a2 (deep), a3), b (b1), c"""
    made = {}
    for name, parent in [
        ("a", None),
        ("b", None),
        ("c", None),
        ("a1", "a"),
        ("a2", "a"),
        ("a3", "a"),
        ("b1", "b"),
        ("deep", "a2"),
    ]:
        made[name] = add(model, name, made.get(parent))
    return {name: str(node.pk) for name, node in made.items()}


def shape(model):
    """The whole tree in the database, as text."""

    def draw(nodes):
        return " ".join(
            node.name + (f"({inside})" if (inside := draw(kids(node))) else "")
            for node in nodes
        )

    def kids(node):
        if issubclass(model, MPTTModel):
            return model.objects.filter(parent=node).order_by("tree_id", "lft")
        return node.get_children()

    is_mptt = issubclass(model, MPTTModel)
    return draw(kids(None) if is_mptt else model.get_root_nodes())


def address(model):
    return f"/admin/library/{model._meta.model_name}/"


class TreeTestCase(PackageTestCase):
    def rows(self, response):
        """``(level, name)`` of each row."""
        self.assertEqual(response.status_code, 200)
        text = response.text
        found = []
        for match in re.finditer(
            r'<tr[^>]*data-level="(\d+)"[^>]*>(.*?)</tr>', text, re.S
        ):
            name = re.search(r'aria-label="Select ([^"]*)"', match[2])
            found.append((int(match[1]), unescape(name[1]) if name else "more"))
        return found

    def ask(self, model, open_=(), inside=None, **more):
        data = {"_tree": "rows", "_tree_open": ",".join(open_), **more}
        if inside:
            data["_tree_inside"] = inside
        return self.client.get(address(model), data)

    def move(self, model, key, place, target="", **more):
        return self.client.post(
            address(model),
            {"_tree_move": key, "place": place, "target": target, **more},
        )

    def undo(self, model, response):
        button = re.search(r"<button[^>]*data-undo[^>]*>", response.text)[0]
        data = dict(re.findall(r'data-([\w]+)="([^"]*)"', button))
        return self.client.post(
            address(model), {n: unescape(v) for n, v in data.items()}
        )

    def each(self, models):
        for model in models:
            with self.subTest(model=model.__name__):
                yield model


class ShowTests(TreeTestCase):
    def test_starts_with_the_top_level(self):
        for model in self.each(BY_HAND + SORTED):
            plant(model)
            page = self.client.get(address(model))
            self.assertOurs(page)
            self.assertEqual(self.rows(page), [(0, "a"), (0, "b"), (0, "c")])
            self.assertContains(page, "3 inside")
            self.assertContains(page, "1 inside")
            self.assertContains(page, "br-handle", 3)
            self.assertContains(page, '<span data-br-list-target="total">8 ')
            self.assertNotContains(page, 'data-br-selection-target="across"')

    def test_opens_a_branch(self):
        for model in self.each(BY_HAND + SORTED):
            keys = plant(model)
            found = self.ask(model, inside=keys["a"], _tree_level=1)
            self.assertEqual(self.rows(found), [(1, "a1"), (1, "a2"), (1, "a3")])
            self.assertContains(found, f'data-parent="{keys["a"]}"', 3)
            found = self.ask(model, [keys["a"], keys["a2"]])
            self.assertEqual(
                self.rows(found),
                [
                    (0, "a"),
                    (1, "a1"),
                    (1, "a2"),
                    (2, "deep"),
                    (1, "a3"),
                    (0, "b"),
                    (0, "c"),
                ],
            )

    def test_columns_of_mptt_that_ours_replace(self):
        keys = plant(Shelf)
        page = self.client.get(address(Shelf))
        self.assertNotContains(page, "drag-handle")
        self.assertNotContains(page, "text-indent")
        self.assertRegex(page.text, rf'/shelf/{keys["a"]}/change/">\s*a\s*</a>')

    def test_a_long_branch(self):
        root = add(Topic, "root")
        for number in range(130):
            add(Topic, f"n{number}", root)
        rows = self.rows(self.ask(Topic, inside=str(root.pk), _tree_level=1))
        self.assertEqual((len(rows), rows[-1]), (101, (1, "more")))
        rows = self.rows(
            self.ask(Topic, [f"{root.pk}:200"], inside=str(root.pk), _tree_level=1)
        )
        self.assertEqual((len(rows), rows[-1]), (130, (1, "n129")))

    def test_no_query_for_each_row(self):
        for model in self.each(BY_HAND):
            root = add(model, "root")
            counts = []
            for number in [3, 20]:
                for index in range(number):
                    add(model, f"{number}.{index}", root)
                    add(model, "i", add(model, f"root {number}.{index}"))
                with CaptureQueriesContext(
                    connection,
                ) as queries:
                    self.ask(model, [str(root.pk)])
                counts.append(len(queries))
            self.assertEqual(*counts)

    def test_a_hidden_parent(self):
        """What's inside it is at the top, and nothing says what it's called."""
        for model in self.each(BY_HAND + SORTED):
            keys = plant(model)
            cls = type(admin.site._registry[model])
            real = cls.get_queryset

            def get_queryset(self, request, real=real):
                return real(self, request).exclude(name="a")

            with mock.patch.object(cls, "get_queryset", get_queryset):
                page = self.client.get(address(model))
                names = {name for _level, name in self.rows(page)}
                self.assertEqual(names, {"a1", "a2", "a3", "b", "c"})
                self.assertContains(page, "1 inside", 2)
                # Next to one of them would be inside the hidden one.
                refused = self.move(model, keys["c"], "after", keys["a1"])
                self.assertEqual(refused.status_code, 409)
                refused = self.move(model, keys["c"], "inside", keys["a"])
                self.assertContains(refused, "is gone", status_code=409)
                found = self.client.get(address(model), {"o": "1"})
                self.assertContains(found, "… › ")
            self.assertEqual(shape(model), "a(a1 a2(deep) a3) b(b1) c")

    def test_only_some_inside_are_visible(self):
        for model in self.each(BY_HAND):
            keys = plant(model)
            cls = type(admin.site._registry[model])
            real = cls.get_queryset

            def get_queryset(self, request, real=real):
                return real(self, request).exclude(name__in=["a1", "b1"])

            with mock.patch.object(cls, "get_queryset", get_queryset):
                page = self.client.get(address(model))
                self.assertContains(page, "2 inside", 1)
                self.assertNotContains(page, "1 inside")
                self.assertNotContains(page, f'id="branch-{keys["b"]}"')

    def test_a_queryset_that_counts_something(self):
        for model in self.each(BY_HAND + SORTED):
            keys = plant(model)
            cls = type(admin.site._registry[model])
            real = cls.get_queryset

            def get_queryset(self, request, real=real):
                return real(self, request).annotate(n=Count("pk")).filter(n=1)

            with mock.patch.object(cls, "get_queryset", get_queryset):
                page = self.client.get(address(model))
                self.assertEqual(self.rows(page), [(0, "a"), (0, "b"), (0, "c")])
                self.assertContains(page, "3 inside")
                found = self.ask(model, inside=keys["a"], _tree_level=1)
                self.assertEqual(self.rows(found), [(1, "a1"), (1, "a2"), (1, "a3")])
                answer = self.move(model, keys["b1"], "inside", keys["c"])
                self.assertEqual(answer.status_code, 200)

    def test_searching_and_sorting_show_paths(self):
        for model in [Topic, Shelf]:
            with self.subTest(model=model.__name__):
                plant(model)
                page = self.client.get(address(model), {"q": "deep"})
                self.assertOurs(page)
                self.assertContains(page, '<span class="br-path">a › a2 › </span>')
                self.assertNotContains(page, "br-handle")
                self.assertContains(page, "Select deep")
                self.assertNotContains(page, "Select b1")
        page = self.client.get(address(Topic), {"o": "-1"})
        self.assertEqual(self.rows(page)[0], (0, "deep"))
        self.assertContains(page, "Show as a tree")

    def test_names_that_say_what_is_around_them(self):
        def name(node):
            around = [parent.name for parent in node.get_ancestors()]
            return " > ".join([*around, node.name])

        keys = plant(Topic)
        with mock.patch.object(Topic, "__str__", name):
            page = self.client.get(address(Topic), {"q": "deep"})
            self.assertContains(page, '<span class="br-path"></span>', 0)
            data = {"_tree": "targets", "_tree_row": keys["c"], "_tree_term": "deep"}
            found = self.client.get(address(Topic), data).json()["results"]
            self.assertEqual([one["text"] for one in found], ["a > a2 > deep"])

    def test_a_bulk_action_reaches_a_row_in_a_branch(self):
        for model in self.each(BY_HAND + SORTED):
            keys = plant(model)
            data = {
                "action": "delete_selected",
                "_selected_action": keys["b1"],
                "index": "0",
                "select_across": "0",
            }
            page = self.client.post(address(model), data)
            self.assertContains(page, "<li>b1</li>")
            self.client.post(address(model), {**data, "post": "yes"})
            self.assertEqual(shape(model), "a(a1 a2(deep) a3) b c")

    def test_picking_one_in_a_pop_up(self):
        plant(Topic)
        page = self.client.get(address(Topic), {"_popup": "1"})
        self.assertEqual(page.text.count("data-level"), 3)
        self.assertContains(page, "br-pick#choose", 3)
        self.assertNotContains(page, "br-handle")

    def test_bad_requests(self):
        plant(Topic)
        for data in [{"_tree_open": "x:y,:,"}, {"_tree_inside": "nothing"}]:
            found = self.client.get(address(Topic), {"_tree": "rows", **data})
            self.assertEqual(found.status_code, 200)
        far = {"_tree": "targets", "_tree_page": "9" * 20}
        self.assertEqual(self.client.get(address(Topic), far).status_code, 200)
        found = self.ask(Topic, inside="1", _tree_level="x")
        self.assertIn(found.status_code, [200, 400])


class WhichListTests(TreeTestCase):
    def reasons(self, model, **attributes):
        made = type("ProjectAdmin", (type(admin.site._registry[model]),), attributes)
        with mock.patch.dict(admin.site._registry, {model: made(model, admin.site)}):
            return [
                p.msg
                for p in check_model_admins(None)
                if "TrackAdmin" not in str(p.obj)
            ]

    def test_a_project_with_rules_of_its_own(self):
        def move_node(self, request):
            """A project's."""

        self.assertEqual(self.reasons(Topic), [])
        [problem] = self.reasons(Topic, move_node=move_node)
        self.assertIn("can't show move_node.", problem)
        [problem] = self.reasons(
            Shelf, list_editable=["name"], list_display=["id", "name"]
        )
        self.assertIn("can't show list_editable.", problem)
        # For mptt, ours calls them.
        self.assertEqual(self.reasons(Shelf, move_node=move_node), [])

    def test_choosing_ours_never_skips_such_rules(self):
        def move_node(self, request):
            """A project's."""

        from backroom.trees import find

        cls = type(admin.site._registry[Topic])
        with mock.patch.object(cls, "move_node", move_node):
            self.assertFalse(find(admin.site._registry[Topic]).can_move)
        self.assertTrue(find(admin.site._registry[Topic]).can_move)

    def test_mptt_without_dragging(self):
        from mptt.admin import MPTTModelAdmin

        tree = trees.find(MPTTModelAdmin(Shelf, admin.site))
        self.assertFalse(tree.can_move)


class MoveTests(TreeTestCase):
    def test_moves_and_undo(self):
        start = "a(a1 a2(deep) a3) b(b1) c"
        for model in self.each(BY_HAND):
            keys = plant(model)
            for name, place, target, expected, said in [
                (
                    "a2",
                    "inside",
                    "b",
                    "a(a1 a3) b(b1 a2(deep)) c",
                    "Moved “a2” into “b”.",
                ),
                ("a1", "after", "a3", "a(a2(deep) a3 a1) b(b1) c", "below “a3”"),
                ("a3", "before", "a1", "a(a3 a1 a2(deep)) b(b1) c", "above “a1”"),
                ("c", "before", "a", "c a(a1 a2(deep) a3) b(b1)", "above “a”"),
                ("b1", "inside", "", "a(a1 a2(deep) a3) b c b1", "to the top level"),
                ("a", "inside", "", "b(b1) c a(a1 a2(deep) a3)", "to the top level"),
                ("deep", "after", "c", "a(a1 a2 a3) b(b1) c deep", "below “c”"),
            ]:
                before = LogEntry.objects.count()
                answer = self.move(model, keys[name], place, keys.get(target, ""))
                self.assertContains(answer, said)
                self.assertEqual(shape(model), expected)
                self.assertEqual(LogEntry.objects.count(), before + 1)
                self.assertEqual(LogEntry.objects.latest("pk").object_id, keys[name])
                answer = self.undo(model, answer)
                self.assertContains(answer, "back where it was")
                self.assertEqual(shape(model), start)
            # The package's own messages don't turn up on the next page.
            self.assertNotContains(
                self.client.get(address(model)), "successfully moved"
            )

    def test_a_tree_that_sorts_itself(self):
        for model in self.each(SORTED):
            keys = plant(model)
            answer = self.move(model, keys["a2"], "inside", keys["b"])
            self.assertEqual(shape(model), "a(a1 a3) b(a2(deep) b1) c")
            self.undo(model, answer)
            self.assertEqual(shape(model), "a(a1 a2(deep) a3) b(b1) c")
            answer = self.move(model, keys["a2"], "inside")
            self.assertEqual(shape(model), "a(a1 a3) a2(deep) b(b1) c")
            self.undo(model, answer)
            self.assertEqual(shape(model), "a(a1 a2(deep) a3) b(b1) c")
            self.assertEqual(
                self.move(model, keys["c"], "before", keys["a"]).status_code, 409
            )

    def test_not_into_itself(self):
        for model in self.each(BY_HAND + SORTED):
            keys = plant(model)
            before = shape(model)
            for target in ["a", "a2", "deep"]:
                answer = self.move(model, keys["a"], "inside", keys[target])
                self.assertEqual(answer.status_code, 409)
                self.assertRegex(answer.text, r"<span>[^<]+</span>")
            self.assertEqual(shape(model), before)

    def test_an_old_page(self):
        for model in self.each(BY_HAND):
            keys = plant(model)
            first = self.move(model, keys["a1"], "inside", keys["b"], was=keys["a"])
            self.assertEqual(first.status_code, 200)
            now = shape(model)
            # Someone else still sees it inside a.
            late = self.move(model, keys["a1"], "inside", keys["c"], was=keys["a"])
            self.assertContains(late, "Someone else", status_code=409)
            late = self.move(
                model, keys["c"], "after", keys["a1"], target_was=keys["a"]
            )
            self.assertEqual(late.status_code, 409)
            self.assertEqual(shape(model), now)
            # And if it moved among the same rows, it can't be put back.
            self.move(model, keys["a1"], "before", keys["b1"])
            now = shape(model)
            self.assertEqual(self.undo(model, first).status_code, 409)
            self.assertEqual(shape(model), now)

    def test_a_row_that_is_gone(self):
        keys = plant(Topic)
        Topic.objects.get(pk=keys["c"]).delete()
        for key, target in [("c", "a"), ("a", "c")]:
            answer = self.move(Topic, keys[key], "inside", keys[target])
            self.assertContains(answer, "is gone", status_code=409)
        for data in [{"place": "nowhere"}, {"place": "after", "target": ""}]:
            answer = self.client.post(address(Topic), {"_tree_move": keys["a"], **data})
            self.assertEqual(answer.status_code, 409)

    def test_permissions(self):
        for model in self.each(BY_HAND + SORTED):
            keys = plant(model)
            before = shape(model)
            name = model._meta.model_name
            self.login_with(f"view_{name}")
            page = self.client.get(address(model))
            self.assertEqual(page.text.count("data-level"), 3)
            self.assertNotContains(page, "br-handle")
            self.assertNotContains(page, 'id="move-row"')
            answer = self.move(model, keys["a1"], "inside", keys["b"])
            self.assertEqual(answer.status_code, 403)
            self.assertEqual(shape(model), before)
            User.objects.filter(username="limited").delete()
            User.objects.create_user("limited", password="pw", is_staff=True)
            self.client.force_login(User.objects.get(username="limited"))
            self.assertEqual(self.client.get(address(model)).status_code, 403)
            self.assertEqual(self.move(model, keys["c"], "inside").status_code, 403)
            User.objects.filter(username="limited").delete()
            self.client.force_login(self.user)

    def test_may_change_but_not_move(self):
        for model in self.each(BY_HAND + SORTED):
            keys = plant(model)
            before = shape(model)
            cls = type(admin.site._registry[model])

            def allowed(self, request, obj=None, key=keys["a2"]):
                return obj is None or str(obj.pk) != str(key)

            with mock.patch.object(cls, "has_move_permission", allowed, create=True):
                self.assertEqual(
                    self.move(model, keys["a2"], "inside").status_code, 409
                )
                self.assertEqual(shape(model), before)
                answer = self.move(model, keys["b1"], "inside", keys["a"])
                self.assertEqual(answer.status_code, 200)

    def test_may_not_change_the_new_parent(self):
        for model in self.each(BY_HAND + SORTED):
            keys = plant(model)
            before = shape(model)
            cls = type(admin.site._registry[model])

            def allowed(self, request, obj=None):
                return obj is None or obj.name != "b"

            with mock.patch.object(cls, "has_change_permission", allowed):
                for place, target in [("inside", "b"), ("after", "b1")]:
                    answer = self.move(model, keys["a1"], place, keys[target])
                    self.assertEqual(answer.status_code, 409)
                self.assertEqual(self.move(model, keys["b"], "inside").status_code, 409)
                page = self.client.get(address(model))
                self.assertContains(page, "br-handle", 2)
            self.assertEqual(shape(model), before)

    def test_rules_of_a_project_with_mptt(self):
        keys = plant(Shelf)
        cls = type(admin.site._registry[Shelf])
        if not hasattr(cls, "move_node"):
            self.skipTest("New in django-mptt 0.20 or so")

        def move_node(self, request, cut_item, pasted_on, position):
            raise InvalidMove("Not on a Friday.")

        with mock.patch.object(cls, "move_node", move_node):
            answer = self.move(Shelf, keys["a1"], "inside", keys["b"])
        self.assertContains(answer, "Not on a Friday.", status_code=409)

    def test_targets(self):
        for model in self.each([Topic, Shelf, Zone, Area]):
            keys = plant(model)
            found = self.client.get(
                address(model),
                {"_tree": "targets", "_tree_row": keys["a2"], "_tree_term": ""},
            ).json()
            names = [one["text"] for one in found["results"]]
            self.assertIn("b › b1", names)
            self.assertNotIn("a › a2", names)
            self.assertNotIn("a › a2 › deep", names)
            found = self.client.get(
                address(model),
                {"_tree": "targets", "_tree_row": keys["a2"], "_tree_term": "b1"},
            ).json()
            self.assertEqual(found["results"], [{"id": keys["b1"], "text": "b › b1"}])


class DeleteTests(TreeTestCase):
    def test_says_what_is_inside(self):
        for model in self.each(BY_HAND + SORTED):
            keys = plant(model)
            url = f"{address(model)}{keys['a']}/delete/"
            page = self.client.get(url)
            self.assertRegex(page.text, r"<li>[^<]*: 5</li>")
            self.assertContains(page, "deep")
            self.client.post(url, {"post": "yes"})
            self.assertEqual(shape(model), "b(b1) c")

    def test_a_projects_own_say_in_deleting(self):
        """It's asked about what Django would ask about, and is free to look further."""
        asked = []

        def mine(self, objs, request):
            asked.append([str(obj) for obj in objs])
            found = super(TopicAdmin, self).get_deleted_objects(objs, request)
            asked.append(list(found[1].values()))
            return (*found[:2], {"something else"}, found[3])

        keys = plant(Topic)
        url = f"{address(Topic)}{keys['a']}/delete/"
        with mock.patch.object(TopicAdmin, "get_deleted_objects", mine, create=True):
            page = self.client.get(url)
            self.assertEqual(self.client.post(url, {"post": "yes"}).status_code, 403)
        self.assertEqual(asked[:2], [["a"], [5]])
        self.assertContains(page, "something else")
        self.assertTrue(Topic.objects.filter(pk=keys["a"]).exists())

    def test_a_projects_own_say_in_deleting_several(self):
        """Here it protects what's inside a ticked row, which isn't ticked itself."""

        def mine(self, objs, request):
            found = super(TopicAdmin, self).get_deleted_objects(objs, request)
            kept = ["deep is kept"] if "deep" in str(found[0]) else []
            return (*found[:3], [*found[3], *kept])

        keys = plant(Topic)
        data = {"action": "delete_selected", "index": "0", "post": "yes"}
        with mock.patch.object(TopicAdmin, "get_deleted_objects", mine, create=True):
            ticked = {"_selected_action": [keys["a"], keys["c"]]}
            page = self.client.post(address(Topic), {**data, **ticked})
            self.assertContains(page, "deep is kept")
            self.assertEqual(shape(Topic), "a(a1 a2(deep) a3) b(b1) c")
            # The others can still go.
            ticked = {"_selected_action": [keys["b"], keys["c"]]}
            self.client.post(address(Topic), {**data, **ticked})
        self.assertEqual(shape(Topic), "a(a1 a2(deep) a3)")

    def test_protected_further_down(self):
        keys = plant(Topic)
        Lesson.objects.create(name="Knots", topic_id=keys["deep"])
        page = self.client.get(f"{address(Topic)}{keys['a']}/delete/")
        self.assertContains(page, "Knots")
        self.assertNotContains(page, "Yes, delete")
        page = self.client.post(f"{address(Topic)}{keys['a']}/delete/", {"post": "yes"})
        self.assertEqual(page.status_code, 422)
        self.assertEqual(Topic.objects.count(), 8)


class LiveTests(TreeTestCase):
    def test_a_row_keeps_its_place(self):
        for model in self.each(BY_HAND):
            keys = plant(model)
            page = self.client.get(address(model))
            note = re.search(r'data-br-live-note-value="([^"]+)"', page.text)[1]
            found = self.ask(model, [keys["a"]]).text
            marks = dict(re.findall(r'data-key="(\w+)"[^>]*data-mark="(\w+)"', found))
            self.assertEqual(len(marks), 6)

            def look(note=note, marks=marks):
                return self.client.post(
                    "/admin/live/",
                    {"note": unescape(note), "rows": marks},
                    content_type="application/json",
                    HTTP_X_BACKROOM_LIVE="1",
                ).text

            self.assertNotIn("<tr", look())
            self.assertNotIn("new", look().replace("news", ""))
            model.objects.filter(pk=keys["a2"]).update(name="renamed")
            answer = look()
            self.assertEqual(answer.count("<tr"), 1)
            self.assertIn(f'data-level="1" data-parent="{keys["a"]}"', answer)
            self.assertIn("br-handle", answer)
            # One that went elsewhere isn't drawn where it was.
            self.move(model, keys["a1"], "inside", keys["b"])
            answer = look()
            self.assertNotIn(f'id="row-{keys["a1"]}"', answer)
            self.assertIn("changed", answer)


class BrowserTests(BrowserTestCase):
    viewport = {"width": 1200, "height": 800}

    def new_context(self):
        return self.browser.new_context(
            base_url=self.live_server_url, viewport=self.viewport
        )

    def setUp(self):
        super().setUp()
        self.page.set_default_timeout(8000)

    def names(self):
        """Each row's name, indented by how deep it is."""
        return self.page.evaluate(
            """() => [...document.querySelectorAll('#tree-rows > tr[data-key]')].map(
                (row) => '-'.repeat(row.dataset.level)
                    + row.querySelector('.br-row-name a').textContent.trim())"""
        )

    def assertNames(self, *names):
        script = """(names) => names === [...document.querySelectorAll(
            '#tree-rows > tr[data-key]')].map((row) => '-'.repeat(row.dataset.level)
            + row.querySelector('.br-row-name a').textContent.trim()).join(' ')"""
        try:
            self.page.wait_for_function(script, arg=" ".join(names), timeout=4000)
        except Exception as error:
            raise AssertionError(f"{self.names()} != {list(names)}") from error

    def open_branch(self, name):
        self.page.get_by_role(
            "button", name=f"What’s inside {name}", exact=True
        ).click()

    def middle(self, name, part=0.5):
        box = self.page.locator(
            f"tr:has(input[aria-label='Select {name}'])"
        ).bounding_box()
        return box["y"] + box["height"] * part

    def drag(self, name, *ways, drop=True):
        page = self.page
        box = page.get_by_role("button", name=f"Move {name}", exact=True).bounding_box()
        x = box["x"] + box["width"] / 2
        page.mouse.move(x, box["y"] + box["height"] / 2)
        page.mouse.down()
        for target, part in ways:
            page.mouse.move(x + 20, self.middle(target, part), steps=6)
        if drop:
            page.mouse.up()

    def test_branches_stay_open(self):
        for model in [Topic, Shelf]:
            keys = plant(model)
            page = self.page
            page.goto(address(model))
            self.assertNames("a", "b", "c")
            self.open_branch("a")
            self.assertNames("a", "-a1", "-a2", "-a3", "b", "c")
            self.open_branch("a2")
            opened = ["a", "-a1", "-a2", "--deep", "-a3", "b", "c"]
            self.assertNames(*opened)
            page.reload()
            self.assertNames(*opened)
            page.get_by_role("link", name="deep", exact=True).click()
            self.expect(self.heading("deep")).to_be_visible()
            page.go_back()
            self.assertNames(*opened)
            self.open_branch("a")
            self.assertNames("a", "b", "c")
            page.reload()
            self.assertNames("a", "b", "c")
            self.assertTrue(keys)

    def test_the_rest_of_a_long_branch(self):
        root = add(Topic, "root")
        for number in range(105):
            add(Topic, f"n{number}", root)
        page = self.page
        page.goto(address(Topic))
        self.open_branch("root")
        page.get_by_role("button", name="Show more").click()
        self.expect(page.locator("#tree-rows > tr")).to_have_count(106)
        self.expect(page.get_by_role("button", name="Show more")).to_have_count(0)

    def test_dragging(self):
        for model in [Topic, Shelf]:
            plant(model)
            page = self.page
            page.goto(address(model))
            self.drag("c", ("a", 0.1))
            self.assertNames("c", "a", "b")
            self.expect(page.get_by_text("Moved “c” above “a”.")).to_be_visible()
            page.get_by_role("button", name="Undo").click()
            self.assertNames("a", "b", "c")
            self.assertEqual(shape(model), "a(a1 a2(deep) a3) b(b1) c")
            self.drag("c", ("b", 0.5))
            self.assertNames("a", "b", "-b1", "-c")
            self.assertEqual(shape(model), "a(a1 a2(deep) a3) b(b1 c)")
            # Not into itself, and Escape leaves it where it was.
            self.drag("b", ("c", 0.5))
            self.drag("b", ("a", 0.1), drop=False)
            page.keyboard.press("Escape")
            page.mouse.up()
            self.assertNames("a", "b", "-b1", "-c")
            self.assertEqual(shape(model), "a(a1 a2(deep) a3) b(b1 c)")
            self.expect(page.locator("dialog[open]")).to_have_count(0)
            # Below the last one is the top level.
            self.drag("b1", ("c", 1.6))
            self.assertNames("a", "b", "-c", "b1")

    def test_a_branch_opens_when_a_row_is_held_over_it(self):
        plant(Topic)
        self.page.goto(address(Topic))
        self.drag("c", ("a", 0.5), drop=False)
        self.assertNames("a", "-a1", "-a2", "-a3", "b", "c")
        self.page.mouse.move(100, self.middle("a2", 0.1), steps=4)
        self.page.mouse.up()
        self.assertNames("a", "-a1", "-c", "-a2", "-a3", "b")

    def test_by_keyboard(self):
        page = self.page
        # Stimulus reports what goes wrong in an action there.
        page.on(
            "console",
            lambda told: told.type == "error" and self.problems.append(told.text),
        )
        for model in [Topic, Genre]:
            plant(model)
            page.goto(address(model))
            handle = page.get_by_role("button", name="Move c", exact=True)
            handle.focus()
            page.keyboard.press("Enter")
            dialog = page.get_by_role("dialog", name="Move “c”")
            self.expect(dialog).to_be_visible()
            places = dialog.get_by_label("Where").locator("option")
            self.expect(places).to_have_count(4 if model is Topic else 2)
            move = dialog.get_by_role("button", name="Move", exact=True)
            self.expect(move).to_be_disabled()
            box = dialog.get_by_role("combobox", name="Which row")
            box.press_sequentially("b1")
            page.get_by_role("option", name="b › b1").wait_for()
            page.keyboard.press("ArrowDown")
            page.keyboard.press("Enter")
            self.expect(box).to_have_value("b › b1")
            self.expect(move).to_be_enabled()
            page.keyboard.press("Enter")
            self.expect(dialog).to_be_hidden()
            self.assertNames("a", "b")
            self.assertEqual(shape(model), "a(a1 a2(deep) a3) b(b1(c))")
            self.open_branch("b")
            self.assertNames("a", "b", "-b1", "--c")
            page.get_by_role("button", name="Move c", exact=True).press("Space")
            dialog.get_by_label("Where").select_option("To the top level")
            self.expect(box).to_be_hidden()
            move.click()
            self.assertNames("a", "b", "-b1", "c")
            self.expect(
                page.get_by_role("button", name="Move c", exact=True)
            ).to_be_focused()
            # The button for it is gone afterwards.
            page.locator("[data-undo]").press("Enter")
            self.assertNames("a", "b", "-b1", "--c")
            self.expect(
                page.get_by_role("button", name="Move c", exact=True)
            ).to_be_focused()
        self.assertEqual(self.problems, [])

    def test_ticks_and_refusals(self):
        keys = plant(Topic)
        page = self.page
        page.goto(address(Topic))
        self.open_branch("a")
        page.get_by_label("Select a1").check()
        page.get_by_label("Select a3").check()
        self.expect(page.get_by_text("2 selected")).to_be_visible()
        # Someone else was faster.
        Topic.objects.get(pk=keys["c"]).move(
            Topic.objects.get(pk=keys["b"]), "last-child"
        )
        self.drag("c", ("a", 0.1))
        self.expect(page.get_by_role("alert")).to_contain_text("Someone else")
        self.assertNames("a", "-a1", "-a2", "-a3", "b")
        self.expect(page.get_by_label("Select a1")).to_be_checked()
        self.open_branch("a")
        self.expect(page.get_by_text("2 selected")).to_be_hidden()

    def test_right_to_left_and_small(self):
        plant(Shelf)
        page = self.page
        page.set_viewport_size({"width": 390, "height": 800})
        for language in ["en", "he"]:
            with self.settings(LANGUAGE_CODE=language):
                page.goto(address(Shelf))
                if language == "en":  # They stay open for the other one.
                    page.locator("#tree-rows .br-expand").first.click()
                    page.locator("tr[data-level='1'] .br-expand").click()
                self.assertNames("a", "-a1", "-a2", "--deep", "-a3", "b", "c")
                wide = page.evaluate(
                    "document.documentElement.scrollWidth > window.innerWidth"
                )
                self.assertFalse(wide)
