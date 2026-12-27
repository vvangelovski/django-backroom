from datetime import date, datetime
from importlib.util import find_spec
from pathlib import Path

from django import VERSION

SECRET_KEY = "tests-only"
DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
ROOT_URLCONF = "urls"
USE_TZ = True
STATIC_URL = "/static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
INSTALLED_APPS = [
    "modeltranslation",  # Has to come before the admin.
    "backroom",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.sites",
    "django.contrib.staticfiles",
    "adminsortable2",
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.github",
    "axes",
    "constance",
    "django_celery_results",
    "django_countries",
    "django_otp",
    "django_otp.plugins.otp_email",
    "django_otp.plugins.otp_static",
    "django_otp.plugins.otp_totp",
    "djmoney",
    "guardian",
    "hijack",
    "hijack.contrib.admin",
    "impersonate",
    "import_export",
    "mptt",
    "oauth2_provider",
    "ordered_model",
    "phonenumber_field",
    "rest_framework",
    "rest_framework.authtoken",
    "rest_framework_api_key",
    "reversion",
    "simple_history",
    "solo",
    "admin_auto_filters",
    "dal",
    "dal_select2",
    "taggit",
    "treebeard",
    "waffle",
    "library",
]
# Not for every version of Django yet. See ``tox -e packages60``.
if VERSION < (3, 2):
    # Settings of django-constance are an app of their own in the versions for these.
    INSTALLED_APPS.insert(0, "constance.backends.database")
if find_spec("django_celery_beat"):
    INSTALLED_APPS.append("django_celery_beat")
if find_spec("allauth.mfa"):  # Since django-allauth 0.56.
    INSTALLED_APPS.append("allauth.mfa")
if find_spec("weasyprint"):  # Only with new versions of Django and Python.
    INSTALLED_APPS = ["notes", "shop", *INSTALLED_APPS]
    PRIVATE_ROOT = Path(__file__).parent / "private"
AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesBackend",
    "django.contrib.auth.backends.ModelBackend",
    "guardian.backends.ObjectPermissionBackend",
]
MIDDLEWARE = [
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "simple_history.middleware.HistoryRequestMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "hijack.middleware.HijackUserMiddleware",
    "impersonate.middleware.ImpersonateMiddleware",
]
if find_spec("allauth.account.middleware"):
    MIDDLEWARE.append("allauth.account.middleware.AccountMiddleware")
MIDDLEWARE.append("axes.middleware.AxesMiddleware")
SITE_ID = 1
AXES_ENABLED = False  # Except in its own tests.
AXES_FAILURE_LIMIT = 3
PHONENUMBER_DEFAULT_REGION = "GB"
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
        "NAME": str(Path(__file__).parent / "db.sqlite3"),
    }
}
LANGUAGE_CODE = "en"
USE_I18N = True
LOGIN_REDIRECT_URL = "/admin/"
LOGOUT_REDIRECT_URL = "/admin/"
IMPERSONATE = {"REDIRECT_URL": "/", "REQUIRE_SUPERUSER": True}
CONSTANCE_BACKEND = "constance.backends.database.DatabaseBackend"
CONSTANCE_SUPERUSER_ONLY = False
CONSTANCE_ADDITIONAL_FIELDS = {
    "greeting": [
        "django.forms.ChoiceField",
        {
            "widget": "django.forms.Select",
            "choices": [("hello", "Hello"), ("hi", "Hi")],
        },
    ],
}
CONSTANCE_CONFIG = {
    "SHOP_NAME": ("Harbour", "On every invoice", str),
    "GREETING": ("hello", "How letters begin", "greeting"),
    "OPEN": (True, "Whether orders are taken"),
    "MOST_ITEMS": (20, "In one order"),
    "CLOSED_FROM": (date(2026, 12, 24), "The first day off"),
    "BACK_AT": (datetime(2027, 1, 4, 8, 30), "When we open again"),
}
CONSTANCE_CONFIG_FIELDSETS = (
    ("Shop", ("SHOP_NAME", "GREETING", "OPEN", "MOST_ITEMS")),
    ("Holidays", {"fields": ("CLOSED_FROM", "BACK_AT"), "collapse": True}),
)
LANGUAGES = [("en", "English"), ("de", "German"), ("he", "Hebrew")]
MODELTRANSLATION_DEFAULT_LANGUAGE = "en"

# Off by default. On here, so that each package's fields are tried with it.
BACKROOM = {"HISTORY_VALUES": True}
