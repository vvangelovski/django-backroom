"""Settings for the national parks example, which its tests also use. Local use only."""

from pathlib import Path

import django

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = "example-only"
DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
ROOT_URLCONF = "config.urls"
USE_TZ = True
TIME_ZONE = "Europe/Lisbon"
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
    "django.contrib.gis",
    "treebeard",
    "guide",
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
        "ENGINE": "django.contrib.gis.db.backends.spatialite",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}
if django.VERSION >= (5, 1):
    # Two people saving at once wait for each other, instead of getting an error.
    DATABASES["default"]["OPTIONS"] = {"transaction_mode": "IMMEDIATE"}
SPATIALITE_LIBRARY_PATH = "mod_spatialite"

BACKROOM = {
    "ACCENT": "#2f5d3a",
    "HOME": "guide.dashboard.home",
    "MAP": {"center": [62.0, 9.5], "zoom": 6},
    "SIDEBAR": [
        {"title": "Guide", "items": ["guide.Place", "guide.Trail", "guide.Hut"]},
        {"title": "Today", "items": ["guide.Notice"]},
        {"title": "Access", "items": ["auth.User", "auth.Group"]},
    ],
}
