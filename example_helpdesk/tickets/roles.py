"""
What each role may do. Which tickets they may do it with is in ``models.py``.

An agency admin is a superuser and needs no group.
"""

from django.contrib.auth.models import Group, Permission

AGENTS = [
    "view_client",
    "view_project",
    "view_ticket",
    "add_ticket",
    "change_ticket",
    "view_reply",
    "add_reply",
]
# Nobody can add a reply to a ticket without the permission to change it, so clients have
# that too. TicketAdmin.get_readonly_fields() leaves them nothing else to change.
CLIENTS = [
    "view_project",
    "view_ticket",
    "add_ticket",
    "change_ticket",
    "view_reply",
    "add_reply",
]


def make_groups():
    groups = []
    for name, codenames in (("Agents", AGENTS), ("Clients", CLIENTS)):
        group, _created = Group.objects.get_or_create(name=name)
        group.permissions.set(
            Permission.objects.filter(
                content_type__app_label="tickets", codename__in=codenames
            )
        )
        groups.append(group)
    return groups
