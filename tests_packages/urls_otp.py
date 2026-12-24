"""An admin that asks for a second step, with django-otp's class for it."""

from django.contrib import admin
from django.urls import path
from django_otp.admin import OTPAdminSite

from backroom import site_urls

site = OTPAdminSite()
for model, model_admin in admin.site._registry.items():
    if model not in site._registry:
        site.register([model], type(model_admin))
urlpatterns = [path("admin/", site_urls(site))]
