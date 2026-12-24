"""Our interface mounted in place of Django's, as after a finished migration."""

from django.contrib import admin
from django.urls import path

from backroom import site_urls

urlpatterns = [path("admin/", site_urls(admin.site))]
