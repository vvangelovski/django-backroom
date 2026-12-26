from django.conf import settings
from django.contrib.auth.models import Permission, User
from django.core.management.base import BaseCommand

from demo.account import PERMISSIONS


class Command(BaseCommand):
    help = "Make the account that all visitors of the demo share."

    def handle(self, **options):
        user = User(username=settings.DEMO_USERNAME, is_staff=True)
        user.set_unusable_password()
        user.save()
        for name in PERMISSIONS:
            app, codename = name.split(".")
            user.user_permissions.add(
                Permission.objects.get(content_type__app_label=app, codename=codename)
            )
