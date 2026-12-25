"""The smaller example projects, each with its own settings. Run with ``tox -e examples``."""

import tempfile
from io import StringIO

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db.models import QuerySet
from django.test import TestCase, override_settings
from django.urls import reverse


class ExampleTestCase(TestCase):
    """Filled by the example's own command, which makes an account for each role."""

    seed = ""
    options = {}

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.enterClassContext(override_settings(MEDIA_ROOT=folder.name))
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        # The command refuses to run without it, and tests run without it.
        with override_settings(DEBUG=True):
            call_command(cls.seed, stdout=StringIO(), **cls.options)

    def log_in(self, name):
        self.user = get_user_model().objects.get(username=name)
        self.client.force_login(self.user)

    def url(self, model, page="changelist", *args):
        return reverse(
            f"admin:{model._meta.label_lower.replace('.', '_')}_{page}", args=args
        )

    def open_everything(self, name):
        """The home page, and the list and a form of each model this account may see."""
        self.log_in(name)
        request = self.client.get(reverse("admin:index")).wsgi_request
        opened = []
        for model, model_admin in admin.site._registry.items():
            if not model_admin.has_view_or_change_permission(request):
                continue
            self.assertEqual(self.client.get(self.url(model)).status_code, 200, model)
            if model_admin.has_add_permission(request):
                self.assertEqual(
                    self.client.get(self.url(model, "add")).status_code, 200
                )
            obj = model_admin.get_queryset(request).first()
            if obj is not None:
                page = self.client.get(self.url(model, "change", obj.pk))
                self.assertEqual(page.status_code, 200, model)
            opened.append(model.__name__)
        return opened

    def form_data(self, address, **changes):
        """What a browser would send for the form as it is, with these changes."""
        page = self.client.get(address)
        self.assertEqual(page.status_code, 200)
        forms = [page.context["form"]]
        for section in [
            *page.context["above"],
            *page.context["tabs"],
            *page.context["below"],
        ]:
            if section.kind == "inline":
                formset = section.formset
                forms += [formset.management_form, *formset.forms]
        data = {}
        for form in forms:
            for field in form:
                value = field.value()
                widget = field.field.widget
                if value is None or value is False:
                    continue
                if value is True:
                    data[field.html_name] = "on"
                elif hasattr(widget, "decompress") and hasattr(widget, "widgets"):
                    parts = (
                        value if isinstance(value, list) else widget.decompress(value)
                    )
                    for number, part in enumerate(parts):
                        data[f"{field.html_name}_{number}"] = str(part or "")
                elif not getattr(widget, "needs_multipart_form", False):
                    # Several related objects come as such, or as their numbers.
                    if isinstance(value, (list, QuerySet)):
                        value = [str(getattr(item, "pk", item)) for item in value]
                        data[field.html_name] = value
                        continue
                    shown = widget.format_value(value)
                    is_many = isinstance(shown, (list, tuple))
                    data[field.html_name] = (
                        [str(v) for v in shown] if is_many else shown
                    )
        data.update(changes)
        return {name: value for name, value in data.items() if value not in (None, [])}

    def save(self, address, **changes):
        return self.client.post(address, self.form_data(address, **changes))

    def press(self, obj, name):
        return self.client.post(
            self.url(type(obj), "action", "object", name, obj.pk), follow=True
        )

    def messages(self, response):
        return [str(message) for message in response.context["messages"]]
