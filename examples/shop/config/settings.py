"""Settings for the example project, which the tests also use. Local use only."""

import os
from pathlib import Path

import django

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = "example-only"
DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
ROOT_URLCONF = "config.urls"
USE_TZ = True
TIME_ZONE = "Europe/Skopje"
X_FRAME_OPTIONS = "DENY"
STATIC_URL = "/static/"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

INSTALLED_APPS = [
    "backroom",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "shop",
    "desk",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": str(BASE_DIR / "db.sqlite3"),
    }
}
if django.VERSION >= (5, 1):
    # Two people saving at once wait for each other, instead of getting an error.
    DATABASES["default"]["OPTIONS"] = {"transaction_mode": "IMMEDIATE"}
if "PGDATABASE" in os.environ:
    # The other PG* variables, such as PGHOST, are read by PostgreSQL's own library.
    DATABASES["default"] = {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ["PGDATABASE"],
    }

# Everything here is optional.
BACKROOM = {
    "STYLES": ["shop/shop.css"],
    "ACCENT": "#7a2e3b",
    "HOME": "shop.dashboard.home",
    "HISTORY_VALUES": True,
    "SIDEBAR": [
        {"title": "Sales", "items": ["shop.Order", "shop.Customer", "shop.Shipper"]},
        {"title": "Order desk", "items": ["desk.DeskOrder"]},
        {
            "title": "Catalogue",
            "items": ["shop.Product", "shop.Category", "shop.Tag", "shop.Supplier"],
        },
        {
            "title": "Access",
            "items": [
                "auth.User",
                "auth.Group",
                {
                    "label": "Django’s own admin",
                    "url": "/django-admin/",
                    "permission": "auth.view_user",
                },
            ],
        },
    ],
}
