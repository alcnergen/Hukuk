from datetime import timedelta

from django.conf import settings
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.core.exceptions import PermissionDenied
from django.dispatch import receiver
from django.shortcuts import redirect
from django.utils import timezone

from . import denetim
from .models import Denetim

HATA_SINIRI, HATA_SURESI = 10, timedelta(minutes=15)


class IkiFaktorZorunlu:
    """Açıkça serbest bırakılmayan her sayfa, tamamlanmış 2FA ister."""
    SERBEST = {"login", "saglik", "saglik_isci"}
    KURULUM = SERBEST | {"setup", "qr", "cikis"}

    def __init__(self, sonraki):
        self.sonraki = sonraki

    def __call__(self, istek):
        return self.sonraki(istek)

    def process_view(self, istek, gorunum, args, kwargs):
        ad, k = istek.resolver_match.url_name, istek.user
        if istek.resolver_match.namespaces not in ([], ["two_factor"]):
            ad = None  # yönetim panelindeki aynı adlı sayfalar serbest sayılmasın
        if not k.is_authenticated:
            return None if ad in self.SERBEST else redirect(settings.LOGIN_URL)
        if not k.is_verified() and ad not in self.KURULUM:
            return redirect("two_factor:setup")
        return None


class KilitBackend:
    """Bir kullanıcı adında çok sayıda hatalı şifre denenirse girişi geçici durdurur."""

    def authenticate(self, request, username=None, **_):
        hatalar = Denetim.objects.filter(eylem="GIRIS_HATA", nesne=str(username or "")[:200],
                                         zaman__gte=timezone.now() - HATA_SURESI)
        if hatalar.count() >= HATA_SINIRI:
            if request is not None:
                request.giris_kilitli = True
            raise PermissionDenied
        return None


@receiver(user_logged_in)
def _girdi(sender, request, user, **_):
    denetim.yaz(request, "GIRIS", kullanici=user.get_username())


@receiver(user_logged_out)
def _cikti(sender, request, user, **_):
    if user:
        denetim.yaz(request, "CIKIS", kullanici=user.get_username())


@receiver(user_login_failed)
def _hatali(sender, credentials, request=None, **_):
    eylem = "GIRIS_KILITLI" if getattr(request, "giris_kilitli", False) else "GIRIS_HATA"
    denetim.yaz(request, eylem, credentials.get("username") or "", kullanici="")
