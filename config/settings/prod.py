"""Production settings for IHMS."""

import os

from .base import *  # noqa: F401,F403
from .base import env

DEBUG = False

# Security hardening -------------------------------------------------------
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_BROWSER_XSS_FILTER = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

CSRF_COOKIE_HTTPONLY = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"

# Email: EMAIL_BACKEND is taken from the environment (base defaults to the
# console backend). Set it to django.core.mail.backends.smtp.EmailBackend with
# EMAIL_HOST/EMAIL_HOST_USER/EMAIL_HOST_PASSWORD to send real mail.

# Vercel hostnames ---------------------------------------------------------
# Vercel provides the deployment hostname at runtime. Include it (and the
# wildcard used by preview deployments) so requests are not rejected.
if os.environ.get("VERCEL"):
    ALLOWED_HOSTS = list(ALLOWED_HOSTS)  # noqa: F405
    for host in (
        "*.vercel.app",
        env("VERCEL_URL"),
        env("VERCEL_PROJECT_PRODUCTION_URL"),
    ):
        if host and host not in ALLOWED_HOSTS:
            ALLOWED_HOSTS.append(host)

    CSRF_TRUSTED_ORIGINS = list(CSRF_TRUSTED_ORIGINS)  # noqa: F405
    for host in (
        "*.vercel.app",
        env("VERCEL_URL"),
        env("VERCEL_PROJECT_PRODUCTION_URL"),
    ):
        if not host:
            continue
        origin = f"https://{host}"
        if origin not in CSRF_TRUSTED_ORIGINS:
            CSRF_TRUSTED_ORIGINS.append(origin)

# Media storage: Supabase Storage (S3-compatible) --------------------------
# Vercel's filesystem is ephemeral, so uploads must live in object storage.
# Without the Supabase variables we keep the local filesystem backend, which is
# useful for local production checks.
if all(
    env(key)
    for key in (
        "SUPABASE_STORAGE_URL",
        "SUPABASE_BUCKET_NAME",
        "SUPABASE_ACCESS_KEY",
        "SUPABASE_SECRET_KEY",
    )
):
    STORAGES["default"] = {  # noqa: F405
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "access_key": env("SUPABASE_ACCESS_KEY"),
            "secret_key": env("SUPABASE_SECRET_KEY"),
            "bucket_name": env("SUPABASE_BUCKET_NAME"),
            "endpoint_url": env("SUPABASE_STORAGE_URL"),
            "region_name": env("SUPABASE_REGION_NAME", "ap-southeast-1"),
            "signature_version": "s3v4",
            "addressing_style": "path",
            "default_acl": None,
            "file_overwrite": False,
            "querystring_auth": True,
            "querystring_expire": 3600,
        },
    }

# Use the manifest compressed storage for cache-busted static assets.
STORAGES["staticfiles"] = {  # noqa: F405
    "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
}
