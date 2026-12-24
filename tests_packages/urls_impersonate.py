"""An admin whose list of users has the column of django-impersonate."""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import User
from django.http import HttpResponse
from django.urls import include, path
from impersonate.admin import ImpersonationLogAdmin, UserAdminImpersonateMixin
from impersonate.models import ImpersonationLog

from backroom import site_urls


class PeopleAdmin(UserAdminImpersonateMixin, UserAdmin):
    open_new_window = True


site = admin.AdminSite()
site.register(User, PeopleAdmin)
site.register(ImpersonationLog, ImpersonationLogAdmin)
urlpatterns = [
    path("admin/", site_urls(site)),
    path("impersonate/", include("impersonate.urls")),
    path("", lambda request: HttpResponse(f"Hello {request.user}")),
]
