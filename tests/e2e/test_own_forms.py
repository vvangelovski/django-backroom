"""Forms of a project's own that stay on the page after they were sent."""

import time

from django.contrib import admin
from django.http import HttpResponse, HttpResponseRedirect
from django.template import engines
from django.template.response import TemplateResponse
from django.test import override_settings
from django.urls import path

from backroom import site_urls

from .browser import BrowserTestCase

PAGE = """
{% extends "backroom/base.html" %}
{% block head %}{{ block.super }}
<meta name="turbo-refresh-method" content="morph">{% endblock %}
{% block content %}
<h1>Tally</h1><p id="count">{{ count }}</p>
{% for kind in kinds %}<form method="post">{% csrf_token %}
<button class="br-button" name="kind" value="{{ kind }}">{{ kind }}</button>
</form>{% endfor %}
{% endblock %}
"""
STREAM = """<turbo-stream action="update" target="count">
<template>{}</template></turbo-stream>"""


class OwnFormTests(BrowserTestCase):
    def setUp(self):
        self.count = 0

        def tally(request):
            if request.method == "POST":
                self.count += 1
                if request.POST["kind"] == "stream":
                    return HttpResponse(
                        STREAM.format(self.count),
                        content_type="text/vnd.turbo-stream.html",
                    )
                return HttpResponseRedirect(request.path)
            if self.count:
                time.sleep(self.delay)
            template = engines["django"].from_string(PAGE)
            context = {"count": self.count, "kinds": ["stream", "morph"]}
            return TemplateResponse(request, template, {"title": "Tally", **context})

        self.delay = 0

        class Urls:
            urlpatterns = [
                path("admin/tally/", admin.site.admin_view(tally)),
                path("admin/", site_urls(admin.site)),
            ]

        override = override_settings(ROOT_URLCONF=Urls)
        override.enable()
        self.addCleanup(override.disable)
        super().setUp()

    def test_can_be_sent_again(self):
        self.page.goto("/admin/tally/")
        shown = self.page.locator("#count")
        for number, kind in enumerate(["stream"] * 3 + ["morph"] * 3 + ["stream"], 1):
            self.page.get_by_role("button", name=kind).click()
            self.expect(shown).to_have_text(str(number))
            self.page.wait_for_load_state("networkidle")

    def test_not_while_the_answer_is_on_its_way(self):
        self.page.goto("/admin/tally/")
        self.delay = 1
        # Turbo turns the button off meanwhile, but Enter in a box doesn't need it.
        press = "form => form.requestSubmit(form.querySelector('button'))"
        form = self.page.locator("main form").nth(1)
        form.evaluate(press)
        self.page.wait_for_timeout(300)
        form.evaluate("form => form.requestSubmit()")
        self.expect(self.page.locator("#count")).to_have_text("1")
        self.page.wait_for_timeout(1300)
        self.assertEqual(self.count, 1)
