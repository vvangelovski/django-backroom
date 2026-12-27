from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path

from backroom import site_urls

urlpatterns = [
    path("admin/", site_urls(admin.site, name="backroom")),
    path("django-admin/", admin.site.urls),
    *static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT),
]
