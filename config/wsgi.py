"""WSGI config for IHMS."""

import os

from django.core.wsgi import get_wsgi_application

# Vercel sets the VERCEL env var. Always use production settings there, even if
# the project's environment injects DJANGO_SETTINGS_MODULE=config.settings.dev.
if os.environ.get("VERCEL"):
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings.prod"
else:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.prod")

application = get_wsgi_application()
