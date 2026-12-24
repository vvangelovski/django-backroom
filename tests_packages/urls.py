from django.contrib import admin
from django.urls import include, path

from backroom import site_urls

urlpatterns = [
    path("admin/", site_urls(admin.site)),
    path("hijack/", include("hijack.urls")),
    path("django-admin/", admin.site.urls),
]
