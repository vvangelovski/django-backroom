#!/usr/bin/env python
"""A small project that uses the packages Backroom has pages for."""

import os
import sys
from pathlib import Path

if __name__ == "__main__":
    # For the helpers in tests/, which are at the top of the repository.
    sys.path.append(str(Path(__file__).resolve().parent.parent))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "settings")
    from django import get_version
    from django.core.management import execute_from_command_line

    # Installing a package can bring a newer Django with it.
    assert get_version().startswith(os.environ.get("DJANGO", "")), get_version()

    execute_from_command_line(sys.argv)
