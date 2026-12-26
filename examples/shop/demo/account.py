from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.utils.crypto import constant_time_compare

# What the account may do. Not deleting whole orders or products, so that there's something
# left for the next visitor, and no pictures, because those are uploads.
MODELS = [
    "shop.category",
    "shop.customer",
    "shop.order",
    "shop.orderline",
    "shop.product",
    "shop.shipper",
    "shop.supplier",
    "shop.tag",
    "desk.deskorder",
    "desk.note",
    "desk.packedline",
]
PERMISSIONS = [
    *(
        f"{app}.{verb}_{model}"
        for app, model in (name.split(".") for name in MODELS)
        for verb in ["view", "add", "change"]
    ),
    "shop.delete_orderline",
    "shop.view_photo",
]


class DemoBackend(ModelBackend):
    """
    Lets the one account in with the password from the settings.

    The account itself has no password in the database. Django's form to change it asks for
    the current one first, so nobody can, and Backroom has no link to it.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username != settings.DEMO_USERNAME or not constant_time_compare(
            password or "", settings.DEMO_PASSWORD
        ):
            return None
        user = get_user_model().objects.filter(username=username).first()
        return user if user and self.user_can_authenticate(user) else None
