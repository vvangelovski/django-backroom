from django.contrib import admin
from django.urls import path

from backroom import site_urls

# There's no address for photos and exported files. See AlarmAdmin.photo() and exports.py.
urlpatterns = [path("admin/", site_urls(admin.site))]
