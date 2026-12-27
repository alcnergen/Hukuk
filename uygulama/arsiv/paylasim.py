"""Müşteri portalı: neyin paylaşıldığı burada seçilir, seçilenlerin kopyası portala gönderilir.

Bağlantıyı her zaman bu taraf açar. Portal ana sisteme istek gönderemez.
"""
import hashlib
import json
import logging
import secrets
import tempfile
import time
import urllib.error
import urllib.request
from datetime import timedelta

from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from portal.imza import imzala

from . import denetim
from .models import Akis, Belge, Musteri, Paylasim, PortalDurumu, PortalErisimi, PortalHesabi

log = logging.getLogger("arsiv.portal")
VARSAYILAN_GUN, DAVET_SURESI = 30, timedelta(hours=72)

# Müşteri davanın karşı tarafı olabilir: esas numarası olan dosyadan hiçbir şey paylaşılamaz.
BELGE_KURALI = Q(onayli=True, tur__paylasilabilir=True, dosya__esas_no="")
AKIS_KURALI = Q(dosya__esas_no="")


def paylasilabilir_belgeler(kullanici, musteri):
    return (Belge.objects.gorunur(kullanici).filter(BELGE_KURALI, dosya__musteri=musteri, durum=Belge.HAZIR)
            .select_related("tur", "dosya", "paylasim").order_by("-tarih", "-zaman"))


def paylasilabilir_akislar(dosyalar):
    return Akis.objects.filter(AKIS_KURALI, dosya__in=dosyalar).select_related("dosya", "paylasim").order_by("-zaman")


def temizle():
    """Süresi dolan veya artık kurala uymayan paylaşımları kaldırır; koşul düzelse de kendiliğinden geri gelmez."""
    uygun = (Q(belge__in=Belge.objects.filter(BELGE_KURALI), belge__dosya__musteri=F("musteri"))
             | Q(akis__in=Akis.objects.filter(AKIS_KURALI), akis__dosya__musteri=F("musteri")))
    kalan = Paylasim.objects.filter(uygun, bitis__gte=timezone.localdate()).values("pk")
    with transaction.atomic():
        for p in Paylasim.objects.select_for_update().exclude(pk__in=kalan):
            denetim.yaz(None, "PORTAL_PAYLASIM_BITTI", p.belge_id or f"akis:{p.akis_id}", kullanici="sistem",
                        musteri=p.musteri_id, bitis=str(p.bitis))
            p.delete()


def durum(musteri):
    """Portalın bu müşteri için göstereceği her şey. Ana sistemdeki önizleme de bundan üretilir."""
    paylasimlar = Paylasim.objects.filter(musteri=musteri, bitis__gte=timezone.localdate())
    belgeler = [{"id": p.id, "baslik": p.belge.baslik, "tur": p.belge.tur.ad, "tarih": p.belge.tarih, "bitis": p.bitis,
                 "indirilebilir": p.indirilebilir, "sha256": p.sha256}
                for p in paylasimlar.filter(Q(belge__in=Belge.objects.filter(BELGE_KURALI, dosya__musteri=musteri)))
                .select_related("belge__tur").order_by(F("belge__tarih").desc(nulls_last=True), "belge__baslik", "pk")]
    akislar = []
    for p in (paylasimlar.filter(akis__in=Akis.objects.filter(AKIS_KURALI, dosya__musteri=musteri))
              .select_related("akis").prefetch_related("akis__adimlar").order_by("-akis__zaman")):
        adimlar, sirada = [], True
        for a in p.akis.adimlar.all():  # çalışan adı ve bağlı belgeler gönderilmez
            adimlar.append({"ad": a.ad, "durum": "bitti" if a.bitti else "sirada" if sirada else "bekliyor",
                            "tarih": timezone.localtime(a.bitti).strftime("%d.%m.%Y") if a.bitti else ""})
            sirada = sirada and bool(a.bitti)
        akislar.append({"ad": p.akis.ad, "bitis": p.bitis, "adimlar": adimlar})
    return {"musteri": musteri.pk, "ad": musteri.ad, "belgeler": belgeler, "akislar": akislar}


def _gonderilecek(musteri):
    d = durum(musteri)
    d["hesaplar"] = [{"id": h.id, "ad": h.ad, "eposta": h.eposta, "davet": h.davet, "davet_bitis": h.davet_bitis}
                     for h in musteri.portal_hesaplari.filter(aktif=True).order_by("pk")]
    d["belgeler"] = [b for b in d["belgeler"] if b["sha256"]]
    if not d["hesaplar"]:  # görecek kimse yoksa portalda kopya da durmaz
        d["belgeler"], d["akislar"] = [], []
    return json.loads(json.dumps(d, cls=DjangoJSONEncoder))


def _imza(d):
    return hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()


def guncel_mi(musteri):
    p = PortalDurumu.objects.filter(musteri=musteri).first()
    hazirlanan = Paylasim.objects.filter(musteri=musteri, sha256="", belge__isnull=False).exists()
    return p, bool(p and not p.hata and not hazirlanan and p.gonderilen == _imza(_gonderilecek(musteri)))


def davet_uret(hesap):
    """Bağlantı yalnızca bir kez gösterilir; veritabanında özeti kalır."""
    anahtar = secrets.token_urlsafe(32)
    hesap.davet = hashlib.sha256(anahtar.encode()).hexdigest()
    hesap.davet_bitis, hesap.aktif = timezone.now() + DAVET_SURESI, True
    hesap.save()
    return f"{settings.PORTAL_ADRES or 'https://portal-adresi'}/davet/{anahtar}/"


class _Yonlenmez(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None


def _iste(yol, veri, ozet, uzunluk, tur="application/json"):
    istek = urllib.request.Request(settings.PORTAL_ADRES + yol, data=veri, method="POST", headers={
        "Content-Type": tur, "Content-Length": str(uzunluk), **imzala(settings.PORTAL_ANAHTAR, "POST", yol, ozet)})
    with urllib.request.build_opener(_Yonlenmez).open(istek, timeout=120) as y:
        return json.loads(y.read(50 * 1024 ** 2) or b"null")


def _json_gonder(yol, d):
    ham = json.dumps(d).encode()
    return _iste(yol, ham, hashlib.sha256(ham).hexdigest(), len(ham))


def _kopya_hazirla(musteri):
    """Portala asıl değil, okunabilir PDF kopyası gider."""
    for p in Paylasim.objects.filter(musteri=musteri, belge__isnull=False).exclude(
            kopya=F("belge__aranabilir")).select_related("belge"):
        h = hashlib.sha256()
        with p.belge.aranabilir.open("rb") as f:
            while parca := f.read(1024 * 1024):
                h.update(parca)
        Paylasim.objects.filter(pk=p.pk).update(kopya=p.belge.aranabilir.name, sha256=h.hexdigest())


def _musteri_esitle(m):
    _kopya_hazirla(m)
    d = _gonderilecek(m)
    imza = _imza(d)
    kayit, _ = PortalDurumu.objects.get_or_create(musteri=m)
    if kayit.gonderilen == imza and not kayit.hata:
        return False
    eksik = _json_gonder("/aktarim/durum/", {**d, "surum": time.time_ns()})["eksik"]
    for p in Paylasim.objects.filter(musteri=m, pk__in=eksik).select_related("belge"):
        with tempfile.TemporaryFile() as t, p.belge.aranabilir.open("rb") as f:
            while parca := f.read(1024 * 1024):
                t.write(parca)
            uzunluk = t.tell()
            t.seek(0)
            _iste(f"/aktarim/belge/{p.pk}/", t, p.sha256, uzunluk, "application/pdf")
    PortalDurumu.objects.filter(pk=m.pk).update(gonderilen=imza, zaman=timezone.now(), hata="")
    return True


def kayitlari_al():
    """Müşterinin portaldaki hareketlerini alır. Aldığını bildirene kadar portal kaydı tutar."""
    while True:
        alinan = list(PortalErisimi.objects.filter(onaylandi=False).values_list("id", flat=True)[:500])
        gelen = _json_gonder("/aktarim/kayitlar/", {"alinan": [str(i) for i in alinan]})["kayitlar"]
        PortalErisimi.objects.filter(id__in=alinan).update(onaylandi=True)
        if not gelen:
            return
        bilinen = set(Musteri.objects.filter(pk__in={g["musteri"] for g in gelen}).values_list("pk", flat=True))
        for g in gelen:
            with transaction.atomic():
                _, yeni = PortalErisimi.objects.get_or_create(id=g["id"], defaults={
                    "musteri_id": g["musteri"], "zaman": parse_datetime(g["zaman"]), "eposta": g["eposta"][:254],
                    "eylem": g["eylem"][:30], "nesne": g["nesne"][:300]}) if g["musteri"] in bilinen else (None, False)
                if yeni:
                    denetim.yaz(None, f"PORTAL_{g['eylem']}"[:30], g["nesne"], kullanici=g["eposta"],
                                musteri=g["musteri"], portal_ip=g["ip"], portal_zamani=g["zaman"])
        if not bilinen:
            return


def esitle():
    """Değişen müşterileri portala gönderir. Bir müşterideki hata diğerlerini durdurmaz."""
    temizle()
    if not settings.PORTAL_ADRES:
        return 0
    sayi = 0
    for m in Musteri.objects.filter(pk__in=PortalHesabi.objects.values("musteri")):
        try:
            sayi += _musteri_esitle(m)
        except Exception as h:
            log.exception("müşteri %s portala gönderilemedi", m.pk)
            neden = f"Portal isteği reddetti ({h.code})" if isinstance(h, urllib.error.HTTPError) else \
                "Portala ulaşılamadı" if isinstance(h, OSError) else f"Beklenmeyen hata ({type(h).__name__})"
            PortalDurumu.objects.update_or_create(musteri=m, defaults={"hata": neden})
    kayitlari_al()
    return sayi
