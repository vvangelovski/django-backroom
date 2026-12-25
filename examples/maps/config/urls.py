from django.contrib import admin
from django.urls import path

from backroom import site_urls

urlpatterns = [
    path("admin/", site_urls(admin.site, name="backroom")),
    # Django's own admin, beside ours for comparison.
    path("django-admin/", admin.site.urls),
]
