import django


def site_urls(site, name=None):
    """
    Return URL patterns serving ``site`` (an ``AdminSite``) with this interface.

        path("admin/", site_urls(admin.site))

    URL names match Django's (``admin:library_book_change`` and so on), so
    existing ``reverse()`` calls keep working. To run beside Django's own admin
    while migrating, mount this one with a different ``name``.
    """
    from django.apps import apps
    from django.core.exceptions import ImproperlyConfigured

    if not apps.is_installed("backroom"):
        raise ImproperlyConfigured('Add "backroom" to INSTALLED_APPS.')

    from .site import BackroomSite

    return BackroomSite(site, name=name).urls


if django.VERSION < (3, 2):
    # Later versions find it by themselves, and would warn about this.
    default_app_config = "backroom.apps.BackroomConfig"

__all__ = ["site_urls"]
