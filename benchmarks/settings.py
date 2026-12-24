"""The example shop on PostgreSQL. See docs/project/speed.md."""

import os

from config.settings import *  # noqa: F403

DEBUG = False
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("BENCHMARK_DB", "backroom_benchmark"),
        "HOST": os.environ.get("BENCHMARK_HOST", ""),
        "PORT": os.environ.get("BENCHMARK_PORT", ""),
        "USER": os.environ.get("BENCHMARK_USER", ""),
    }
}
