import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from django.utils.csp import CSP

KOK = Path(__file__).resolve().parent.parent


def ortam(ad, varsayilan=None):
    deger = os.environ.get(ad, varsayilan)
    if deger is None:
        raise ImproperlyConfigured(f"{ad} ortam değişkeni gerekli")
    return deger


DEBUG = ortam("ARSIV_GELISTIRME", "0") == "1"
SECRET_KEY = ortam("ARSIV_GIZLI_ANAHTAR", "yalnizca-gelistirme-icin" if DEBUG else None)
ALAN_ADI = ortam("ARSIV_ALAN_ADI", "localhost")
ALLOWED_HOSTS = [ALAN_ADI, "localhost", "127.0.0.1"]
CSRF_TRUSTED_ORIGINS = [f"https://{ALAN_ADI}"]

INSTALLED_APPS = [
    "arsiv",
    "django.contrib.admin.apps.SimpleAdminConfig",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "django_otp",
    "django_otp.plugins.otp_static",
    "django_otp.plugins.otp_totp",
    "two_factor",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "arsiv.guvenlik.IkiFaktorZorunlu",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "ayar.urls"
WSGI_APPLICATION = "ayar.wsgi.application"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [KOK / "ortak"],  # ana sistem ile portalın ortak kullandığı parçalar
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]

DATABASES = {"default": {
    "ENGINE": "django.db.backends.postgresql",
    "NAME": ortam("ARSIV_DB_AD", "arsiv"),
    "USER": ortam("ARSIV_DB_KULLANICI", "arsiv"),
    "PASSWORD": ortam("ARSIV_DB_SIFRE", "arsiv" if DEBUG else None),
    "HOST": ortam("ARSIV_DB_SUNUCU", "127.0.0.1"),
    "PORT": ortam("ARSIV_DB_PORT", "5432"),
    "CONN_MAX_AGE": 60,
    "CONN_HEALTH_CHECKS": True,
}}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Belgeler: S3 kovası verilmişse orada, yoksa yerel klasörde durur.
# İki durumda da doğrudan adresleri yoktur; yalnızca yetki denetimli
# görünümlerden sunulurlar.
BELGE_KLASORU = ortam("ARSIV_BELGE_KLASORU", str(KOK / "belgeler"))
if ortam("ARSIV_S3_KOVA", ""):
    _depo = {"BACKEND": "storages.backends.s3.S3Storage", "OPTIONS": {
        "bucket_name": ortam("ARSIV_S3_KOVA"),
        "endpoint_url": ortam("ARSIV_S3_ADRES"),
        "access_key": ortam("ARSIV_S3_ANAHTAR"),
        "secret_key": ortam("ARSIV_S3_GIZLI"),
        "file_overwrite": False,
        "default_acl": None,
    }}
else:
    _depo = {"BACKEND": "django.core.files.storage.FileSystemStorage",
             "OPTIONS": {"location": BELGE_KLASORU}}
STORAGES = {
    "default": _depo,
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage" if DEBUG
                    else "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
STATIC_URL = "static/"
STATIC_ROOT = KOK / "static_toplu"

AUTH_USER_MODEL = "arsiv.Kullanici"
AUTHENTICATION_BACKENDS = [
    "arsiv.guvenlik.KilitBackend",
    "django.contrib.auth.backends.ModelBackend",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]
LOGIN_URL = "two_factor:login"
LOGIN_REDIRECT_URL = "genel"
LOGOUT_REDIRECT_URL = "two_factor:login"
OTP_TOTP_ISSUER = "Müşteri Arşivi"

# 30 dakika hareketsizlikte oturum kapanır.
SESSION_COOKIE_AGE = 30 * 60
SESSION_SAVE_EVERY_REQUEST = True
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = SECURE_SSL_REDIRECT = not DEBUG
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_REDIRECT_EXEMPT = [r"^saglik"]
SECURE_HSTS_SECONDS = 0 if DEBUG else 31536000
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CSP = {
    "default-src": [CSP.SELF],
    "img-src": [CSP.SELF, "data:"],
    "object-src": [CSP.NONE],
    "base-uri": [CSP.NONE],
    "form-action": [CSP.SELF],
    "frame-ancestors": [CSP.SELF],
}

LANGUAGE_CODE = "tr"
TIME_ZONE = "Europe/Istanbul"
USE_I18N = USE_TZ = True

YUKLEME_SINIRI = int(ortam("ARSIV_YUKLEME_SINIRI_MB", "100")) * 1024 * 1024
DATA_UPLOAD_MAX_NUMBER_FILES = 100
CLAMAV = ortam("ARSIV_CLAMAV", "")  # "sunucu:port"; boşsa virüs taraması yapılmaz
# Müşteri portalı. Adres boşsa seçimler kaydedilir ama dışarıya hiçbir şey gönderilmez.
PORTAL_ADRES = ortam("ARSIV_PORTAL_ADRES", "").rstrip("/")
PORTAL_ANAHTAR = ortam("ARSIV_PORTAL_ANAHTAR", "")
if PORTAL_ADRES and not DEBUG and not PORTAL_ADRES.startswith("https://"):
    raise ImproperlyConfigured("ARSIV_PORTAL_ADRES https:// ile başlamalı")
OCR_ISLEMCI = int(ortam("ARSIV_OCR_ISLEMCI", "2"))

LOGGING = {
    "version": 1, "disable_existing_loggers": False,
    "handlers": {"konsol": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["konsol"], "level": "WARNING"},
    "loggers": {"arsiv": {"level": "INFO"}},
}
