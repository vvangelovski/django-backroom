from config.urls import urlpatterns as shop_urls
from django.urls import path
from django.views.generic import RedirectView

urlpatterns = [
    path("", RedirectView.as_view(url="/admin/")),
    # Only ours says what the password is.
    path(
        "django-admin/login/",
        RedirectView.as_view(url="/admin/login/", query_string=True),
    ),
    *shop_urls,
]
