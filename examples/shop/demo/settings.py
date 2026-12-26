"""The shop as a public demo, with one account that everyone shares. See README.md here.

Made for the container in ``deploy/``, where only ``/data`` can be written to, and where
everything in it is gone after a restart.
"""

import os

from config.settings import *  # noqa: F403
from config.settings import BACKROOM, INSTALLED_APPS, MIDDLEWARE
from django.core.management.utils import get_random_secret_key
from django.utils.csp import CSP

DEBUG = False
# A new one each time. The accounts start afresh then too.
SECRET_KEY = get_random_secret_key()
# Tailscale's addresses, unless you have a domain of your own.
ALLOWED_HOSTS = os.environ.get("DEMO_HOST", ".ts.net").split(",")
# For visits.py. It stays the same, or a visitor would be a new one every hour.
DEMO_SALT = os.environ.get("DEMO_SALT") or SECRET_KEY
ROOT_URLCONF = "demo.urls"
WSGI_APPLICATION = "demo.wsgi.application"

# Before Backroom, because it has a page to log in of its own.
INSTALLED_APPS = ["demo", *INSTALLED_APPS]
MIDDLEWARE = [
    MIDDLEWARE[0],
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "demo.visits.count_visits",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    *MIDDLEWARE[1:],
]
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": "/data/db.sqlite3",
        "OPTIONS": {"transaction_mode": "IMMEDIATE"},
    }
}
STATIC_ROOT = "/srv/static"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
    },
}

# The one account. Its password is no secret: the page to log in shows it.
DEMO_USERNAME = "demo"
DEMO_PASSWORD = "demo"
AUTHENTICATION_BACKENDS = ["demo.account.DemoBackend"]
FILE_UPLOAD_HANDLERS = ["demo.uploads.NoUploads"]

# The tunnel sets both headers itself, whatever a visitor sends, and nothing else can reach
# the shop. By way of a socket, the usual header for the address always says "localhost".
USE_X_FORWARDED_HOST = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_CSP = {
    "default-src": [CSP.SELF],
    "img-src": [CSP.SELF, "data:"],
    # For the bar that Turbo shows while a page loads. Scripts stay strict.
    "style-src": [CSP.SELF, CSP.UNSAFE_INLINE],
    "object-src": [CSP.NONE],
    "base-uri": [CSP.SELF],
    "form-action": [CSP.SELF],
    "frame-ancestors": [CSP.SELF],
}
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {
        "django": {"handlers": ["console"], "level": "ERROR"},
        "demo.visits": {"handlers": ["console"], "level": "INFO"},
    },
}

BACKROOM = {
    **BACKROOM,
    "ENVIRONMENT": "Demo",
    "SIDEBAR": [
        *(part for part in BACKROOM["SIDEBAR"] if part["title"] != "Access"),
        {
            "title": "Compare",
            "items": [{"label": "Django’s own admin", "url": "/django-admin/"}],
        },
    ],
}
