import os

from django.conf import settings
from django.core.wsgi import get_wsgi_application
from whitenoise import WhiteNoise

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "demo.settings")
# The sample pictures. Nobody can add any, so it's enough to look for them once.
application = WhiteNoise(
    get_wsgi_application(), root=settings.MEDIA_ROOT, prefix="media/"
)
