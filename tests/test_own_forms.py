import re
from datetime import date, datetime, time
from decimal import Decimal

from django import forms
from django.contrib.admin.widgets import AdminDateWidget, AdminSplitDateTime
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import QueryDict
from django.template import Context, Template
from django.test import TestCase
from django.utils.timezone import make_aware

from .__init__ import since


class Everything(forms.Form):
    name = forms.CharField(help_text="As on the <em>door</em>.")
    day = forms.DateField()
    local_day = forms.DateField(input_formats=["%d/%m/%Y"], required=False)
    at = forms.TimeField()
    moment = forms.DateTimeField()
    checked = forms.SplitDateTimeField(widget=AdminSplitDateTime)
    theirs = forms.DateField(widget=AdminDateWidget)
    boxes = forms.DecimalField()
    photo = forms.FileField(required=False)
    kind = forms.ChoiceField(choices=[("a", "A"), ("b", "B")], widget=forms.RadioSelect)
    groups = forms.ModelMultipleChoiceField(Group.objects.all(), required=False)
    token = forms.CharField(widget=forms.HiddenInput)

    def clean(self):
        if self.cleaned_data.get("name") == "Nobody":
            raise forms.ValidationError("Nobody lives here.")


def draw(form):
    return Template("{% load backroom %}{% form form %}").render(
        Context({"form": form})
    )


class OwnFormTests(TestCase):
    initial = {
        "name": "Ana",
        "day": date(2026, 12, 24),
        "at": time(9, 30),
        "moment": make_aware(datetime(2026, 12, 24, 9, 30, 15)),
        "checked": datetime(2026, 12, 24, 9, 30),
        "theirs": date(2026, 12, 24),
        "boxes": Decimal("1.5"),
        "kind": "b",
        "token": "secret",
    }

    def sent(self, html):
        """What a browser would send for this page."""
        data = QueryDict(mutable=True)
        for tag in re.findall(r"<input[^>]*>", html):
            found = dict(re.findall(r'([\w-]+)="([^"]*)"', tag))
            if found["type"] in ("radio", "checkbox") and " checked" not in tag:
                continue
            if found["type"] != "file" and "name" in found:
                data.appendlist(found["name"], found.get("value", ""))
        return data

    def test_looks_like_our_own_forms(self):
        html = draw(Everything(initial=self.initial))
        self.assertEqual(html.count('class="br-field'), 11)
        self.assertInHTML('<label for="id_name" class="br-required">Name</label>', html)
        self.assertIn("As on the <em>door</em>.", html)
        self.assertRegex(html, r'type="date" name="day" value="2026-12-24"')
        self.assertRegex(html, r'type="text" name="local_day"')
        self.assertRegex(html, r'type="time" name="at" value="09:30:00"')
        self.assertRegex(html, r'type="date" name="theirs"')
        self.assertRegex(html, r'type="hidden" name="token" value="secret"')

    def test_the_form_reads_what_the_page_sends(self):
        data = self.sent(draw(Everything(initial=self.initial)))
        form = Everything(data, initial=self.initial)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.changed_data, [])

    @since(3, 1)
    def test_date_and_time_in_one_box(self):
        html = draw(Everything(initial=self.initial))
        self.assertRegex(html, r'type="datetime-local" name="moment"')

    def test_mistakes(self):
        form = Everything({"name": "Nobody", "day": "2026-12-24"})
        html = draw(form)
        self.assertIn("Nobody lives here.", html)
        self.assertRegex(html, r'type="date" name="day" value="2026-12-24"')
        self.assertIn("br-field-invalid", html)
        # Nobody would see one on a field that's hidden.
        self.assertRegex(html, r"Token: <ul class=\"errorlist\"")

    def test_a_widget_that_was_set_up_stays(self):
        class Own(forms.Form):
            day = forms.DateField(widget=forms.DateInput(format="%d.%m.%Y"))
            week = forms.DateField(widget=forms.DateInput({"type": "week"}))

        html = draw(Own(initial={"day": date(2026, 12, 24)}))
        self.assertRegex(html, r'type="text" name="day" value="24.12.2026"')
        self.assertRegex(html, r'type="week" name="week"')

    def test_a_new_file(self):
        form = Everything({}, {"photo": SimpleUploadedFile("a.txt", b"a")})
        draw(form)
        self.assertNotIn("photo", form.errors)
