"""Settings for the help desk example, which its tests also use. Local use only."""

from pathlib import Path

import django

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = "example-only"
DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
ROOT_URLCONF = "config.urls"
USE_TZ = True
TIME_ZONE = "Europe/Skopje"
STATIC_URL = "static/"
# No MEDIA_URL: whoever knew the address of an attachment could open it.
MEDIA_ROOT = BASE_DIR / "uploads"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "tickets.User"

INSTALLED_APPS = [
    "backroom",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "tickets",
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
        "NAME": BASE_DIR / "db.sqlite3",
    }
}
if django.VERSION >= (5, 1):
    # So that people see who else has a ticket open. See docs/guides/live.md.
    DATABASES["default"]["OPTIONS"] = {"transaction_mode": "IMMEDIATE"}

# Everything here is optional.
BACKROOM = {
    "ACCENT": "#4338a8",
    "HOME": "tickets.dashboard.home",
    "HISTORY_VALUES": True,
    "SIDEBAR": [
        {"title": "Help desk", "items": ["tickets.Ticket", "tickets.Project"]},
        {"title": "Agency", "items": ["tickets.Client", "tickets.User", "auth.Group"]},
    ],
    "ICONS": {
        "tickets.Ticket": "ticket",
        "tickets.Project": "folder",
        "tickets.Client": "building-2",
    },
}
