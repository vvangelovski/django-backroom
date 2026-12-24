"""Packages that work as they are: nothing in Backroom knows about them."""

import re
from datetime import timedelta

from django.apps import apps
from django.contrib import admin
from django.contrib.admin.utils import quote
from django.contrib.auth.models import User
from django.test import Client, override_settings
from django.utils import timezone
from library.models import Branch, Desk, Step

from tests_packages.test_packages import PackageTestCase

APPS = {
    "account",
    "authtoken",
    "axes",
    "django_celery_results",
    "mfa",
    "oauth2_provider",
    "rest_framework_api_key",
    "socialaccount",
    "taggit",
}


def create(label, **values):
    """Leaves out fields that the installed version of the package doesn't have."""
    model = apps.get_model(label)
    names = {field.name for field in model._meta.fields}
    return model._base_manager.create(
        **{name: value for name, value in values.items() if name in names}
    )


class ReadyTestCase(PackageTestCase):
    def setUp(self):
        super().setUp()
        self.ann = User.objects.create_user("ann", "ann@example.com", "pw")

    def act(self, address, name, *objects):
        data = {"action": name, "_selected_action": [obj.pk for obj in objects]}
        return self.client.post(address, {"index": 0, **data}, follow=True)


class EveryPageTests(ReadyTestCase):
    def objects(self):
        ann, now = self.ann, timezone.now()
        later = now + timedelta(days=1)
        address = create("account.emailaddress", user=ann, email=ann.email)
        app = create("socialaccount.socialapp", provider="github", name="GitHub")
        account = create(
            "socialaccount.socialaccount", user=ann, provider="github", uid="1"
        )
        application = create(
            "oauth2_provider.application",
            name="Till",
            user=ann,
            client_type="confidential",
            authorization_grant_type="client-credentials",
        )
        oauth = {"user": ann, "application": application, "expires": later}
        visit = {"username": "ann", "ip_address": "10.0.0.1", "path_info": "/"}
        result = {"content_type": "application/json", "content_encoding": "utf-8"}
        found = [
            address,
            app,
            account,
            application,
            create("socialaccount.socialtoken", app=app, account=account, token="t"),
            create("oauth2_provider.accesstoken", token="a", **oauth),
            create("oauth2_provider.refreshtoken", token="r", **oauth),
            create("oauth2_provider.grant", code="g", **oauth),
            create("oauth2_provider.idtoken", **oauth),
            create("authtoken.token", user=ann, key="k" * 40),
            create("axes.accessattempt", failures_since_start=1, **visit),
            create("axes.accesslog", **visit),
            create("django_celery_results.taskresult", task_id="t", **result),
            create("taggit.tag", name="red", slug="red"),
            apps.get_model("rest_framework_api_key.apikey").objects.create_key(
                name="Till"
            )[0],
        ]
        # These came with later versions of their packages.
        if apps.is_installed("allauth.mfa"):
            found.append(create("mfa.authenticator", user=ann, type="totp", data={}))
        models = apps.get_app_config("django_celery_results").models
        if "groupresult" in models:
            found.append(
                create("django_celery_results.groupresult", group_id="g", **result)
            )
        models = apps.get_app_config("axes").models
        if "accessfailurelog" in models:
            found.append(create("axes.accessfailurelog", **visit))
        return found

    def test_every_page(self):
        opened = set()
        for obj in self.objects():
            opts = obj._meta
            name, key = opts.model_name, obj.pk
            if name == "token":  # Its addresses name the user, to keep the token out.
                name, key = "tokenproxy", self.ann.pk
            url = f"/admin/{opts.app_label}/{name}/"
            for page in ["", f"{quote(key)}/change/", f"{quote(key)}/history/"]:
                with self.subTest(url + page):
                    self.assertOurs(self.client.get(url + page))
            with self.subTest(url + "add/"):
                page = self.client.get(url + "add/")
                if page.status_code != 403:  # Logs can't be added.
                    self.assertOurs(page)
            opened.add((opts.app_label, name))
        registered = {
            (model._meta.app_label, model._meta.model_name)
            for model in admin.site._registry
            if model._meta.app_label in APPS
        }
        self.assertEqual(registered - opened, set())


class AllauthTests(ReadyTestCase):
    def test_verify_an_address(self):
        address = create("account.emailaddress", user=self.ann, email="ann@example.com")
        self.act("/admin/account/emailaddress/", "make_verified", address)
        address.refresh_from_db()
        self.assertTrue(address.verified)


class RestFrameworkTests(ReadyTestCase):
    def test_token(self):
        url = "/admin/authtoken/tokenproxy/"
        self.client.post(url + "add/", {"user": self.ann.pk})
        token = apps.get_model("authtoken.token").objects.get(user=self.ann)
        page = self.client.get(url)
        self.assertContains(page, f"{url}{self.ann.pk}/change/")
        self.assertNotContains(page, f"{token.key}/change/")
        self.client.post(f"{url}{self.ann.pk}/delete/", {"post": "yes"})
        self.assertFalse(type(token).objects.exists())

    def test_api_key_is_shown_once(self):
        url = "/admin/rest_framework_api_key/apikey/"
        page = self.client.post(url + "add/", {"name": "Till"}, follow=True)
        key = re.search(r"The API key for Till is: (\S+?)\. ", page.text)[1]
        model = apps.get_model("rest_framework_api_key.apikey")
        self.assertTrue(model.objects.is_valid(key))
        self.assertNotContains(self.client.get(url), key)
        obj = model.objects.get()
        change = f"{url}{quote(obj.pk)}/change/"
        self.client.post(change, {"name": "Till", "revoked": "on"})
        self.assertFalse(model.objects.is_valid(key))
        self.assertNotContains(self.client.get(change), 'name="name"')


class OauthTests(ReadyTestCase):
    def test_revoke_tokens(self):
        token = create(
            "oauth2_provider.accesstoken",
            user=self.ann,
            token="not-for-anyone-to-see",
            expires=timezone.now() + timedelta(days=1),
        )
        url = "/admin/oauth2_provider/accesstoken/"
        if not hasattr(admin.site._registry[type(token)], "revoke_tokens"):
            self.skipTest("Older versions neither hide nor revoke tokens.")
        self.assertNotContains(self.client.get(url), token.token)
        self.act(url, "revoke_tokens", token)
        self.assertFalse(type(token).objects.exists())


class AxesTests(ReadyTestCase):
    @override_settings(AXES_ENABLED=True)
    def test_locked_out_and_let_in_again(self):
        client, login = Client(), "/admin/login/"
        User.objects.filter(pk=self.ann.pk).update(is_staff=True)
        for _ in range(3):
            client.post(login, {"username": "ann", "password": "wrong"})
        right = {"username": "ann", "password": "pw"}
        self.assertIn(client.post(login, right).status_code, (403, 429))
        url = "/admin/axes/accessattempt/"
        attempts = apps.get_model("axes.accessattempt").objects.all()
        self.assertContains(self.client.get(url), "ann")
        data = {"action": "delete_selected", "post": "yes", "index": 0}
        self.client.post(
            url, {**data, "_selected_action": [obj.pk for obj in attempts]}
        )
        self.assertEqual(client.post(login, right).status_code, 302)


class OrderedModelTests(ReadyTestCase):
    def move_up(self, page):
        self.assertContains(page, 'class="br-sidebar"')
        link = re.findall(r'href="([^"]*move-up/[^"]*)"', page.text)[-1]
        page = self.client.get(link.replace("&amp;", "&"), follow=True)
        self.assertContains(page, 'class="br-sidebar"')

    def test_list(self):
        for title in ("first", "second"):
            Step.objects.create(title=title)
        self.move_up(self.client.get("/admin/library/step/"))
        self.assertEqual([s.title for s in Step.objects.all()], ["second", "first"])

    def test_inline(self):
        branch = Branch.objects.create(name="Quay")
        for label in ("one", "two"):
            Desk.objects.create(branch=branch, label=label)
        self.move_up(self.client.get(f"/admin/library/branch/{branch.pk}/change/"))
        self.assertEqual([d.label for d in branch.desk_set.all()], ["two", "one"])


class FieldTests(ReadyTestCase):
    """django-countries, django-phonenumber-field and django-taggit."""

    def setUp(self):
        super().setUp()
        self.branch = Branch.objects.create(
            name="Quay", country="NZ", ships_to=["NZ", "AU"], phone="+441212345678"
        )
        self.branch.tags.add("red", "blue")
        self.url = f"/admin/library/branch/{self.branch.pk}/"

    def send(self, **changed):
        return self.client.post(
            self.url + "change/",
            {
                "name": "Quay",
                "country": "NZ",
                "ships_to": ["NZ", "AU"],
                "phone": "+441212345678",
                "tags": "blue, red",
                "desk_set-TOTAL_FORMS": 0,
                "desk_set-INITIAL_FORMS": 0,
                **changed,
            },
        )

    def test_save(self):
        page = self.client.get(self.url + "change/")
        self.assertOurs(page)
        self.assertRegex(page.text, r'<select[^>]*name="ships_to"[^>]*multiple')
        self.assertContains(page, 'value="blue, red"')
        page = self.send(
            country="FR",
            ships_to=["FR", "DE"],
            phone="0121 234 9999",
            tags='green, "two words"',
        )
        self.assertEqual(page.status_code, 302)
        self.branch.refresh_from_db()
        self.assertEqual(self.branch.country.code, "FR")
        self.assertEqual({c.code for c in self.branch.ships_to}, {"FR", "DE"})
        self.assertEqual(str(self.branch.phone), "+441212349999")
        self.assertEqual(set(self.branch.tags.names()), {"green", "two words"})
        page = self.client.get(self.url + "history/")
        self.assertContains(page, "France, Germany")

    def test_wrong_number(self):
        page = self.send(phone="12")
        self.assertOurs(page, status=422)
        self.assertContains(page, "valid phone number", status_code=422)

    def test_list_and_filters(self):
        Branch.objects.create(name="Hill", country="FR")
        page = self.client.get("/admin/library/branch/")
        self.assertOurs(page)
        self.assertContains(page, "New Zealand")
        tag = self.branch.tags.get(name="red")
        for query in ({"country__exact": "NZ"}, {"tags__id__exact": tag.pk}):
            page = self.client.get("/admin/library/branch/", query)
            self.assertContains(page, "Select Quay")
            self.assertNotContains(page, "Select Hill")

    def test_only_look(self):
        self.login_with("view_branch")
        page = self.client.get(self.url + "change/")
        self.assertOurs(page)
        self.assertRegex(page.text, "red, blue|blue, red")

    def test_merge_tags(self):
        url = "/admin/taggit/tag/"
        model = apps.get_model("taggit.tag")
        if not hasattr(admin.site._registry[model], "render_tag_form"):
            self.skipTest("Came with django-taggit 5.")
        page = self.act(url, "render_tag_form", *model.objects.all())
        form = page.redirect_chain[-1][0]
        page = self.client.post(form, {"new_tag_name": "purple"}, follow=True)
        self.assertOurs(page)
        self.assertEqual(list(self.branch.tags.names()), ["purple"])
