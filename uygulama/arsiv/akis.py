"""Müşteri iş akışları: şablondan başlatma, ilerletme ve diyagram verisi."""
from collections import defaultdict

from django.db import transaction
from django.utils import timezone

from .models import Akis, AkisAdimi, Belge


def baslat(sablon, dosya, kullanici):
    with transaction.atomic():
        a = Akis.objects.create(dosya=dosya, ad=sablon.ad, baslatan=kullanici)
        AkisAdimi.objects.bulk_create(AkisAdimi(akis=a, sira=n, ad=s.ad, tur=s.tur)
                                      for n, s in enumerate(sablon.adimlar.select_related("tur"), 1))
    return a


def ilerlet(akis, sira, kullanici, geri=False):
    """Yalnızca sıradaki adım tamamlanır, yalnızca son tamamlanan geri alınır. Durum değiştiyse None."""
    with transaction.atomic():
        Akis.objects.select_for_update().get(pk=akis.pk)
        adim = akis.adimlar.filter(bitti__isnull=False).last() if geri else akis.adimlar.filter(bitti=None).first()
        if adim is None or adim.sira != sira:  # başka biri ilerletmiş veya çift tıklanmış
            return None
        adim.bitti, adim.bitiren = (None, None) if geri else (timezone.now(), kullanici)
        adim.save(update_fields=["bitti", "bitiren"])
    return adim


def diyagramlar(dosyalar, kullanici):
    akislar = list(Akis.objects.filter(dosya__in=dosyalar).select_related("dosya", "baslatan")
                   .prefetch_related("adimlar__tur", "adimlar__bitiren").order_by("-zaman"))
    turler = {d.tur_id for a in akislar for d in a.adimlar.all() if d.tur_id}
    belgeler = defaultdict(list)
    for b in (Belge.objects.gorunur(kullanici).filter(dosya__in={a.dosya_id for a in akislar}, tur__in=turler)
              .only("id", "baslik", "dosya_id", "tur_id", "tarih").order_by("-tarih", "-zaman")):
        belgeler[b.dosya_id, b.tur_id].append(b)
    for a in akislar:
        a.liste = list(a.adimlar.all())
        a.siradaki = next((d for d in a.liste if d.bitti is None), None)
        a.son = next((d for d in reversed(a.liste) if d.bitti), None)
        for d in a.liste:
            d.durum = "bitti" if d.bitti else "sirada" if d is a.siradaki else "bekliyor"
            hepsi = belgeler[a.dosya_id, d.tur_id] if d.tur_id else []
            d.belgeler, d.fazla = hepsi[:2], max(0, len(hepsi) - 2)
    return akislar
