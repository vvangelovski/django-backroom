"""
The tests are written for the newest Django. This adds what older ones lack in their
tools for testing. It changes nothing about what's tested.
"""

import copy
from contextlib import contextmanager

import django
from django.contrib.auth.models import UserManager
from django.db import connections, models
from django.http import HttpResponse
from django.http.response import HttpResponseBase
from django.test import RequestFactory, TestCase

if django.VERSION < (5, 2):
    HttpResponse.text = property(lambda self: self.content.decode(self.charset))

if django.VERSION < (4, 2):
    generic = RequestFactory.generic

    def generic_with_headers(self, *args, headers=None, **extra):
        for name, value in (headers or {}).items():
            extra[f"HTTP_{name.upper().replace('-', '_')}"] = value
        return generic(self, *args, **extra)

    RequestFactory.generic = generic_with_headers

if django.VERSION < (3, 2):

    class Headers:
        def __init__(self, response):
            self.response = response

        def __getitem__(self, name):
            return self.response[name]

        def __contains__(self, name):
            return self.response.has_header(name)

    HttpResponseBase.headers = property(Headers)

    @contextmanager
    def capture(using="default", execute=False):
        callbacks = []
        start = len(connections[using].run_on_commit)
        yield callbacks
        callbacks += [entry[1] for entry in connections[using].run_on_commit[start:]]
        if execute:
            for callback in callbacks:
                callback()

    TestCase.captureOnCommitCallbacks = staticmethod(capture)

    # Each test gets its own copy of what setUpTestData() made.
    run = TestCase.run

    def run_with_copies(self, result=None):
        memo = {}
        for cls in reversed(type(self).__mro__):
            for name, value in list(vars(cls).items()):
                if isinstance(value, models.Model):
                    setattr(self, name, copy.deepcopy(value, memo))
        return run(self, result)

    TestCase.run = run_with_copies

if django.VERSION < (3, 0):
    create_superuser = UserManager.create_superuser

    def create_without_email(self, username, email=None, password=None, **fields):
        return create_superuser(self, username, email, password, **fields)

    UserManager.create_superuser = create_without_email
