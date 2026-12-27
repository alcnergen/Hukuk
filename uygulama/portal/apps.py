from django.apps import AppConfig


class PortalConfig(AppConfig):
    name = "portal"
    verbose_name = "Müşteri portalı"

    def ready(self):
        from . import guvenlik  # noqa: F401  (giriş sinyalleri)
