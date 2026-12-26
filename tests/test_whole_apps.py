"""An admin that is an application for everyone, not only for staff."""

import re

from django.contrib import admin
from django.contrib.auth import views as auth
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.test import override_settings
from django.urls import path, reverse, reverse_lazy
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from shop.models import Category, Product

from backroom import site_urls
from backroom.actions import action
from backroom.checks import check_model_admins, check_settings

from .test_overrides import OverrideTestCase, Urls, own_templates


def heading(page):
    found = re.search(r"<h1.*?</h1>", page.text, re.S)[0]
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", found)).strip()


def tab_title(page):
    return re.search(r"<title>(.*?)</title>", page.text)[1]


class WordsTests(OverrideTestCase):
    def setUp(self):
        super().setUp()
        self.list_url = "/admin/shop/category/"
        self.url = f"{self.list_url}{self.category.pk}/change/"

    def with_labels(self, **labels):
        class Named(admin.ModelAdmin):
            page_labels = labels

        self.mount((Category, Named))

    def test_a_title_is_all_of_the_heading(self):
        class Titled(admin.ModelAdmin):
            extra = {"title": "Your days off"}

            def change_view(self, request, object_id, form_url="", extra_context=None):
                return super().change_view(request, object_id, form_url, self.extra)

            def delete_view(self, request, object_id, extra_context=None):
                return super().delete_view(request, object_id, self.extra)

        self.mount((Category, Titled))
        name = str(self.category)
        delete = f"{self.list_url}{self.category.pk}/delete/"
        for url, extra, below in [
            # As in Django, whose page to delete something only has the title.
            (self.url, {}, name),
            (delete, {}, None),
            (self.url, {"subtitle": None}, None),
            (self.url, {"subtitle": "Invoice 42"}, "Invoice 42"),
            (delete, {"subtitle": "Invoice 42"}, "Invoice 42"),
        ]:
            with self.subTest(url=url, extra=extra):
                Titled.extra = {"title": "Your days off", **extra}
                page = self.client.get(url)
                self.assertEqual(heading(page), "Your days off")
                tab = f"Your days off: {below} |" if below else "Your days off |"
                self.assertTrue(tab_title(page).startswith(tab))
                found = re.findall(
                    r'<p class="[^"]*text-muted[^"]*">(.*?)</p>', page.text
                )
                self.assertEqual(
                    [t for t in found if t in (name, "Invoice 42")],
                    [below] if below else [],
                )
        Titled.extra = {"subtitle": "Invoice 42"}
        page = self.client.get(self.url)
        self.assertEqual(heading(page), "Change category")
        self.assertContains(page, "Invoice 42</p>")

    def test_other_words(self):
        self.with_labels(
            add="Ask for days off",
            change="Request",
            list="All requests",
            history="Log",
            save="Send",
            save_and_continue="Keep",
            save_and_add_another="Send and ask again",
            delete="Withdraw",
        )
        self.assertContains(self.client.get(self.list_url), "Ask for days off</a>")
        page = self.client.get(f"{self.list_url}add/")
        self.assertEqual(heading(page), "Ask for days off")
        page = self.client.get(self.url)
        self.assertEqual(heading(page), f"Request: {self.category}")
        for text in ("All requests</a>", "Log</a>", "Send</button>", "Keep</button>"):
            self.assertContains(page, text)
        self.assertContains(page, "Send and ask again</button>")
        self.assertContains(page, "Withdraw</a>")
        Product.objects.all().delete()
        page = self.client.get(f"{self.list_url}{self.category.pk}/delete/")
        self.assertEqual(heading(page), f"Withdraw: {self.category}")
        self.assertContains(page, "Withdraw</button>")

    def test_left_out(self):
        names = ("add", "change", "list", "history", "save", "delete")
        more = ("save_and_continue", "save_and_add_another")
        self.with_labels(**dict.fromkeys(names + more))
        page = self.client.get(self.url)
        self.assertEqual(heading(page), str(self.category))
        self.assertTrue(tab_title(page).startswith(f"{self.category} |"))
        for text in ("br-up", "/history/", 'name="_save"', "/delete/"):
            self.assertNotContains(page, text)
        for name in ("_continue", "_addanother"):
            self.assertNotContains(page, f'name="{name}"')
        self.assertNotContains(self.client.get(self.list_url), f"{self.list_url}add/")
        # It's still there for who may add.
        self.assertEqual(self.client.get(f"{self.list_url}add/").status_code, 200)

    def test_by_user_and_object(self):
        class Named(admin.ModelAdmin):
            def get_page_labels(self, request, obj=None):
                labels = super().get_page_labels(request, obj)
                return {**labels, "save": f"Send {obj}" if obj else "New"}

        self.mount((Category, Named))
        self.assertContains(self.client.get(self.url), f"Send {self.category}</button>")
        self.assertContains(self.client.get(f"{self.list_url}add/"), "New</button>")

    def test_unknown_word(self):
        class Named(admin.ModelAdmin):
            page_labels = {"sav": "Send"}

        site = self.mount((Category, Named))
        found = [p for p in check_model_admins(None) if p.id == "backroom.E013"]
        self.assertEqual(len(found), 1)
        self.assertIn("sav", found[0].msg)
        del site

    def test_buttons_while_adding(self):
        class Sending(admin.ModelAdmin):
            def get_add_buttons(self, request):
                return [("_send", "Save and send")]

            def response_add(self, request, obj, post_url_continue=None):
                if "_send" in request.POST:
                    return redirect("/sent/")
                return super().response_add(request, obj, post_url_continue)

        self.mount((Category, Sending))
        url = f"{self.list_url}add/"
        self.assertContains(self.client.get(url), 'name="_send"')
        self.assertNotContains(self.client.get(self.url), 'name="_send"')
        data = {"name": "Coffee", "slug": "coffee", "_send": "1"}
        answer = self.client.post(url, data)
        self.assertRedirects(answer, "/sent/", fetch_redirect_response=False)

    def test_main_action(self):
        class Approving(admin.ModelAdmin):
            object_actions = ["approve", "decline"]

            @action(description="Yes", primary=True)
            def approve(self, request, obj): ...

            @action(description="No")
            def decline(self, request, obj): ...

        self.mount((Category, Approving))
        text = self.client.get(self.url).text
        (yes, no) = re.findall(r'<button class="([^"]*)" form="object-action"', text)
        self.assertIn("br-button-primary", yes)
        self.assertNotIn("br-button-primary", no)

    def test_first_name_in_the_menu(self):
        self.superuser.first_name = "Anna"
        self.superuser.save()
        self.assertContains(self.client.get("/admin/"), ">Anna</span>")


def no_menu(request):
    return None if request.user.is_superuser else False


def no_tools(request):
    return () if request.user.is_superuser else ("search",)


class MenuTests(OverrideTestCase):
    @override_settings(BACKROOM={"SIDEBAR": f"{__name__}.no_menu"})
    def test_nobody_but_the_boss_has_a_menu(self):
        self.assertContains(self.client.get("/admin/"), "br-sidebar")
        self.login_with("view_category")
        for url in ("/admin/", "/admin/shop/category/"):
            page = self.client.get(url)
            self.assertEqual(page.status_code, 200)
            self.assertNotContains(page, "<aside")
            self.assertNotContains(page, "br-palette")
            self.assertContains(page, "md:col-span-full")

    @override_settings(BACKROOM={"SIDEBAR_TOOLS": f"{__name__}.no_tools"})
    def test_tools_by_user(self):
        page = self.client.get("/admin/")
        for text in ("br-palette", "Find a page", "br-theme"):
            self.assertNotContains(page, text)
        self.login_with("view_category")
        page = self.client.get("/admin/")
        self.assertContains(page, "br-palette")
        self.assertNotContains(page, "Find a page")

    def test_checks(self):
        with override_settings(BACKROOM={"SIDEBAR_TOOLS": ["serch"]}):
            self.assertEqual([p.id for p in check_settings(None)], ["backroom.E012"])
        with override_settings(BACKROOM={"SIDEBAR_TOOLS": [], "LIVE_IDLE": None}):
            self.assertEqual(check_settings(None), [])

    def test_when_pages_stop(self):
        self.assertContains(self.client.get("/admin/"), 'idle" content="900"')
        with override_settings(BACKROOM={"LIVE_IDLE": None}):
            self.assertNotContains(self.client.get("/admin/"), "backroom-idle")


class SignInForm(AuthenticationForm):
    """Django's own for an admin only lets staff in."""


class EveryoneSite(admin.AdminSite):
    login_form = SignInForm

    def has_permission(self, request):
        return request.user.is_active

    def get_urls(self):
        page = {"template_name": "password.html"}
        return [
            path(
                "password/forgotten/",
                auth.PasswordResetView.as_view(
                    **page,
                    success_url=reverse_lazy("admin:password_sent"),
                    email_template_name="password.txt",
                    extra_context={"title": "Forgotten your password?"},
                ),
                name="admin_password_reset",
            ),
            path(
                "password/sent/",
                auth.PasswordResetDoneView.as_view(
                    **page, extra_context={"title": "Look in your mail"}
                ),
                name="password_sent",
            ),
            path(
                "password/<uidb64>/<token>/",
                auth.PasswordResetConfirmView.as_view(
                    **page,
                    success_url=reverse_lazy("admin:index"),
                    post_reset_login=True,
                    extra_context={"title": "Choose a password"},
                ),
                name="password_new",
            ),
            path("wall/", self.admin_view(self.wall), name="wall"),
            path("secret/", self.admin_view(self.secret), name="secret"),
            path("open/", self.secret, name="open"),
            *super().get_urls(),
        ]

    def wall(self, request):
        return TemplateResponse(request, "wall.html", {"title": "Today"})

    def secret(self, request):
        raise PermissionDenied


PAGES = {
    "password.html": """
{% extends "backroom/card.html" %}{% load backroom %}
{% block card %}{% if form %}<form method="post" data-turbo="false">{% csrf_token %}
{% form form %}<button class="br-button br-button-primary">Send</button></form>
{% endif %}{% endblock %}""",
    "password.txt": "{% url 'admin:password_new' uidb64=uid token=token %}",
    "wall.html": '{% extends "backroom/plain.html" %}'
    "{% block content %}<h1>{{ title }}</h1>{% endblock %}",
}


class EveryoneTests(OverrideTestCase):
    def setUp(self):
        super().setUp()
        site = EveryoneSite()
        site.register(Category)
        # At the root, as a whole app would be.
        override = override_settings(ROOT_URLCONF=Urls(path("", site_urls(site))))
        override.enable()
        self.addCleanup(override.disable)
        self.marko = User.objects.create_user("marko", "marko@example.com", "old-pass")
        self.client.logout()

    def test_someone_who_is_not_staff(self):
        self.assertRedirects(self.client.get("/"), "/login/?next=/")
        data = {"username": "marko", "password": "old-pass", "next": "/"}
        self.assertRedirects(self.client.post("/login/", data), "/")
        self.assertEqual(self.client.get("/shop/category/").status_code, 403)

    def test_a_forgotten_password(self):
        with own_templates(PAGES):
            page = self.client.get("/password/forgotten/")
            self.assertEqual(heading(page), "Forgotten your password?")
            self.assertContains(page, "br-field")
            self.assertContains(page, "Django administration</p>")
            sent = self.client.post(
                "/password/forgotten/", {"email": "marko@example.com"}, follow=True
            )
            self.assertEqual(heading(sent), "Look in your mail")
            link = mail.outbox[0].body.strip()
            page = self.client.get(link, follow=True)
            self.assertEqual(heading(page), "Choose a password")
            new = {"new_password1": "a-new-one-9", "new_password2": "a-new-one-9"}
            url = page.redirect_chain[-1][0]
            self.assertRedirects(self.client.post(url, new), "/")

    def test_an_invitation(self):
        ana = User.objects.create_user("ana")
        uid = urlsafe_base64_encode(force_bytes(ana.pk))
        token = default_token_generator.make_token(ana)
        kwargs = {"uidb64": uid, "token": token}
        with own_templates(PAGES):
            page = self.client.get(reverse("admin:password_new", kwargs=kwargs))
            new = {"new_password1": "a-new-one-9", "new_password2": "a-new-one-9"}
            self.assertRedirects(self.client.post(page["Location"], new), "/")
        ana.refresh_from_db()
        self.assertTrue(ana.check_password("a-new-one-9"))

    def test_the_log_in_page_leads_to_it(self):
        self.assertContains(self.client.get("/login/"), 'href="/password/forgotten/"')

    def test_a_card_while_logged_in(self):
        self.client.force_login(self.marko)
        with own_templates(PAGES):
            page = self.client.get("/password/sent/")
            self.assertNotContains(page, "<aside")
            page = self.client.get("/wall/")
            self.assertNotContains(page, "<aside")
            self.assertEqual(heading(page), "Today")

    def test_refused_by_a_page_of_the_project(self):
        self.client.force_login(self.marko)
        page = self.client.get("/secret/")
        self.assertContains(page, "br-sidebar", status_code=403)
        self.assertContains(page, "have permission for this", status_code=403)
        # One that's for everybody answers strangers in the project's own way.
        self.client.logout()
        page = self.client.get("/open/")
        self.assertNotContains(page, "br-", status_code=403)
