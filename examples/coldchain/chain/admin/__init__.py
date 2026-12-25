"""
The control room's pages.

What nobody may do is as important here as what they may: readings can't be changed, a signed
report stays as it is, and customers find nothing but their own goods.
"""

from django.contrib import admin

from . import alarms, goods, people, places, reports, sensors  # noqa: F401

admin.site.site_header = "Frostline"
admin.site.index_title = "Overview"
admin.site.site_url = None  # There are no public pages.
