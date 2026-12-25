"""
What each role may do. Which goods and reports they may see is in ``models.py``, and whose
alarms they may work on is in ``AlarmAdmin``.

An administrator is a superuser and needs no group.
"""

from django.contrib.auth.models import Group, Permission

ROLES = {
    # In the control room, day and night.
    "Operators": {
        "alarm": "view change manage",
        "note": "view add",
        "place": "view",
        "truck": "view change",
        "trip": "view add change",
        "sensor": "view",
        "reading": "view",
        "range": "view",
        "duty": "view add change delete",
        "goods": "view add change",
        "stay": "view add change",
        "customer": "view",
        "user": "view",
    },
    # On the road, with a phone.
    "Technicians": {
        "alarm": "view change",
        "note": "view add",
        "place": "view",
        "truck": "view",
        "trip": "view",
        "sensor": "view change",
        "reading": "view",
        "range": "view",
        "duty": "view",
        "user": "view",
    },
    # Answers for what customers and inspectors are told.
    "Quality": {
        "alarm": "view",
        "note": "view",
        "place": "view add change delete",
        "truck": "view",
        "trip": "view",
        "sensor": "view add change",
        "reading": "view",
        "range": "view add change",
        "duty": "view",
        "goods": "view",
        "stay": "view",
        "customer": "view",
        "report": "view add change delete sign",
        "user": "view",
    },
    "Customers": {"goods": "view", "stay": "view", "report": "view"},
}


def make_groups():
    groups = {}
    for role, rights in ROLES.items():
        names = [
            f"{right}_{model}"
            for model, listed in rights.items()
            for right in listed.split()
        ]
        found = Permission.objects.filter(
            content_type__app_label="chain", codename__in=names
        )
        groups[role], _created = Group.objects.get_or_create(name=role)
        groups[role].permissions.set(found)
    return groups
