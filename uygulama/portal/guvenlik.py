from datetime import timedelta

from django.conf import settings
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.core.exceptions import PermissionDenied
from django.dispatch import receiver
from django.shortcuts import redirect
from django.utils import timezone

from .models import Kayit

HATA_SINIRI, HATA_SURESI = 10, timedelta(minutes=15)


def yaz(istek, eylem, nesne="", hesap=None, eposta=""):
    hesap = hesap or (istek.user if istek.user.is_authenticated else None)
    # Vekil sunucunun eklediği son adres; öncekileri istemci uydurabilir.
    ip = istek.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[-1].strip() or istek.META.get("REMOTE_ADDR", "")
    Kayit.objects.create(eylem=eylem, nesne=str(nesne)[:300], ip=ip[:45],
                         eposta=hesap.eposta if hesap else str(eposta).strip().lower()[:254],
                         musteri_no=hesap.musteri_id if hesap else None)


class IkiFaktorZorunlu:
    """Açıkça serbest bırakılmayan her sayfa, tamamlanmış iki adımlı doğrulama ister."""
    SERBEST = {"login", "saglik", "davet", "aktarim_durum", "aktarim_belge", "aktarim_kayitlar"}
    KURULUM = SERBEST | {"setup", "qr", "cikis"}

    def __init__(self, sonraki):
        self.sonraki = sonraki

    def __call__(self, istek):
        y = self.sonraki(istek)
        y.headers.setdefault("Cache-Control", "no-store, private")
        return y

    def process_view(self, istek, gorunum, args, kwargs):
        ad, k = istek.resolver_match.url_name, istek.user
        if ad in self.SERBEST:
            return None
        if not k.is_authenticated:
            return redirect(settings.LOGIN_URL)
        if not k.is_verified() and ad not in self.KURULUM:
            return redirect("two_factor:setup")
        return None


class KilitBackend:
    def authenticate(self, request, username=None, **_):
        if Kayit.objects.filter(eylem="GIRIS_HATA", eposta=str(username or "").strip().lower()[:254],
                                zaman__gte=timezone.now() - HATA_SURESI).count() >= HATA_SINIRI:
            if request is not None:
                request.giris_kilitli = True
            raise PermissionDenied
        return None


@receiver(user_logged_in)
def _girdi(sender, request, user, **_):
    yaz(request, "GIRIS", hesap=user)


@receiver(user_logged_out)
def _cikti(sender, request, user, **_):
    if user:
        yaz(request, "CIKIS", hesap=user)


@receiver(user_login_failed)
def _hatali(sender, credentials, request=None, **_):
    if request is not None:
        yaz(request, "GIRIS_KILITLI" if getattr(request, "giris_kilitli", False) else "GIRIS_HATA",
            eposta=credentials.get("username") or "")
