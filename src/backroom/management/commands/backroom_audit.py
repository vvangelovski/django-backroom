import json
import sys
from contextlib import redirect_stdout

from django.core.management.base import BaseCommand, CommandError

from ... import audit


class Command(BaseCommand):
    help = (
        "List every page of every registered model, and whether Backroom or Django's "
        "admin draws it. Opens no page and reads no objects."
    )
    # They have a command of their own, and an error there shouldn't stop this one.
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--format", choices=["text", "json"], default="text")

    def handle(self, *args, **options):
        # Whatever the project's code prints mustn't end up in the JSON.
        with redirect_stdout(sys.stderr):
            problems = audit.load_addresses()
            found = audit.report(problems=problems)
        if options["format"] == "json":
            self.stdout.write(json.dumps(found, indent=2))
        else:
            self.stdout.write(audit.as_text(found))
        if not found["complete"]:
            count = len(found["errors"])
            raise CommandError(
                f"The list isn't complete, because of {count} error"
                f"{'' if count == 1 else 's'}. The first was: {problems[0]!r}"
            ) from problems[0]
