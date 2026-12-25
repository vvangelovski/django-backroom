"""Settings for the cold chain example, which its tests also use. Local use only."""

from pathlib import Path

import django

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = "example-only"
DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
ROOT_URLCONF = "config.urls"
USE_TZ = True
TIME_ZONE = "Europe/Skopje"
# Days before months, and hours up to 24.
FORMAT_MODULE_PATH = "config.formats"
STATIC_URL = "/static/"
# Photos of alarms and exported files have no address of their own. Views check who asks.
MEDIA_ROOT = BASE_DIR / "uploads"
AUTH_USER_MODEL = "chain.User"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

INSTALLED_APPS = [
    "backroom",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "treebeard",
    "chain",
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
    # Two people saving at once wait for each other, instead of getting an error.
    DATABASES["default"]["OPTIONS"] = {"transaction_mode": "IMMEDIATE"}

BACKROOM = {
    "ACCENT": "#0b5a7a",
    "HOME": "chain.dashboard.home",
    # The control room follows the readings, which come every few seconds.
    "HOME_REFRESH": 5,
    "STYLES": ["chain/chain.css"],
    "SIDEBAR": [
        {
            "title": "Watch",
            "items": [
                "chain.Alarm",
                "chain.Place",
                "chain.Truck",
                {
                    "label": "Map",
                    "url": "/admin/chain/truck/map/",
                    "icon": "map",
                    "permission": "chain.view_truck",
                },
                "chain.Duty",
            ],
        },
        {"title": "Prove", "items": ["chain.Goods", "chain.Report", "chain.Reading"]},
        {
            "title": "Set up",
            "items": ["chain.Sensor", "chain.Range", "chain.Customer"],
        },
        {"title": "Access", "items": ["chain.User", "auth.Group"]},
    ],
}

# Whom an alarm is passed on to is only written to the console here.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"chain": {"handlers": ["console"], "level": "INFO"}},
}
