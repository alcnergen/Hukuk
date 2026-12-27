"""Müşteri portalı ayarları. Ayrı sunucuda, ayrı veritabanıyla çalışır; ana arşivin kodu yüklü değildir.

Çalıştırma: DJANGO_SETTINGS_MODULE=ayar.portal
"""
from .settings import *  # noqa: F403
from .settings import DEBUG, INSTALLED_APPS, KOK, MIDDLEWARE, ortam

INSTALLED_APPS = ["portal"] + [u for u in INSTALLED_APPS if u != "arsiv" and "admin" not in u]
MIDDLEWARE = [m.replace("arsiv.guvenlik", "portal.guvenlik") for m in MIDDLEWARE]
ROOT_URLCONF = "ayar.portal_urls"
AUTH_USER_MODEL = "portal.Hesap"
AUTHENTICATION_BACKENDS = ["portal.guvenlik.KilitBackend", "django.contrib.auth.backends.ModelBackend"]
STATICFILES_DIRS = [KOK / "arsiv" / "static"]
SESSION_COOKIE_NAME, CSRF_COOKIE_NAME = "portal_oturum", "portal_csrf"
OTP_TOTP_ISSUER = "Müşteri Portalı"
PORTAL_ANAHTAR = ortam("ARSIV_PORTAL_ANAHTAR", "yalnizca-gelistirme-icin-portal-anahtari" if DEBUG else None)
if len(PORTAL_ANAHTAR) < 32:
    raise ValueError("ARSIV_PORTAL_ANAHTAR en az 32 karakter olmalı")
