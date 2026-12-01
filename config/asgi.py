"""ASGI config for IHMS."""

import os

from django.core.asgi import get_asgi_application

# Vercel sets the VERCEL env var. Use production settings there when
# DJANGO_SETTINGS_MODULE is unset or left as dev, without clobbering a custom
# settings module if one is injected by the runtime.
if os.environ.get("VERCEL"):
    if os.environ.get("DJANGO_SETTINGS_MODULE") in (None, "", "config.settings.dev"):
        os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings.prod"
else:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.prod")

application = get_asgi_application()
