from django.contrib import admin
from django.urls import path

from backroom import site_urls

# There's no address for uploaded files. See TicketAdmin.attachment().
urlpatterns = [path("admin/", site_urls(admin.site))]
