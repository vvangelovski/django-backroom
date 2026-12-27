#!/usr/bin/env python
"""A project with one of everything that a form can hold. Only for the tests."""

import os
import sys
from pathlib import Path

if __name__ == "__main__":
    # For the helpers in tests/, which are at the top of the repository.
    sys.path.append(str(Path(__file__).resolve().parent.parent))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "settings")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)
