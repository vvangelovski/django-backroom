import time
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError

from chain.models import Place
from chain.simulation import Simulation, catch_up


class Command(BaseCommand):
    help = "Let temperatures drift, doors stay open and trucks drive, until Ctrl C."

    def add_arguments(self, parser):
        parser.add_argument(
            "--speed",
            type=float,
            default=20,
            help="How many times as fast trucks drive.",
        )
        parser.add_argument(
            "--every", type=float, default=5, help="Seconds between two steps."
        )
        parser.add_argument(
            "--trouble", metavar="PLACE", help="Its cooling breaks down right away."
        )
        parser.add_argument(
            "--steps", type=int, help="Stop after so many, instead of going on."
        )

    def handle(self, *, speed, every, trouble, steps, **options):
        if not Place.objects.exists():
            raise CommandError(
                "There’s nothing to watch yet. Run seed_coldchain first."
            )
        catch_up()
        simulation = Simulation(speed)
        if trouble:
            place = Place.objects.filter(kind__in=Place.COOLED, name__iexact=trouble)
            if not place:
                raise CommandError(f"There’s no room or truck called {trouble}.")
            simulation.break_down(place[0])
            self.stdout.write(f"The cooling of {place[0]} has broken down.")
        self.stdout.write("Watch the control room. Ctrl C stops this.")
        stored = None
        count = 0
        try:
            while steps is None or count < steps:
                count += 1
                # Kept twice a minute. What's shown is newer.
                is_due = stored is None or simulation.now - stored >= timedelta(
                    seconds=30
                )
                for event in simulation.step(every, store=is_due):
                    self.stdout.write(f"{simulation.now:%H:%M:%S} {event}")
                if is_due:
                    stored = simulation.now
                time.sleep(every if steps is None else 0)
        except KeyboardInterrupt:
            self.stdout.write("Stopped.")
