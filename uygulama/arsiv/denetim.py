import hashlib
import json
from datetime import timezone as tz

from django.db import connection, transaction
from django.utils import timezone

from .models import Denetim

KILIT = 7201  # aynı anda iki kaydın zinciri çatallamasını önler
BASLANGIC = "0" * 64


def ip_adresi(istek):
    if istek is None:
        return ""
    # Vekil sunucunun eklediği son adres; öncekileri istemci uydurabilir.
    zincir = istek.META.get("HTTP_X_FORWARDED_FOR", "")
    return (zincir.split(",")[-1].strip() or istek.META.get("REMOTE_ADDR", ""))[:45]


def ozet(d):
    govde = [d.onceki, d.zaman.astimezone(tz.utc).isoformat(), d.kullanici, d.ip,
             d.eylem, d.nesne, d.ayrinti]
    return hashlib.sha256(json.dumps(govde, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def yaz(istek, eylem, nesne="", kullanici=None, **ayrinti):
    if kullanici is None:
        k = getattr(istek, "user", None)
        kullanici = k.get_username() if k is not None and k.is_authenticated else ""
    with transaction.atomic():
        with connection.cursor() as c:
            c.execute("SELECT pg_advisory_xact_lock(%s)", [KILIT])
        son = Denetim.objects.order_by("-id").values_list("ozet", flat=True).first()
        d = Denetim(zaman=timezone.now(), kullanici=str(kullanici)[:150], ip=ip_adresi(istek), eylem=eylem,
                    nesne=str(nesne)[:200], ayrinti=ayrinti, onceki=son or BASLANGIC)
        d.ozet = ozet(d)
        d.save(force_insert=True)
    return d


def dogrula():
    """(kayıt sayısı, son kayıt, bozuk kaydın no'su veya None)"""
    onceki, sayi, son = BASLANGIC, 0, None
    for d in Denetim.objects.order_by("id").iterator(chunk_size=2000):
        if d.onceki != onceki or d.ozet != ozet(d):
            return sayi, son, d.id
        onceki, son, sayi = d.ozet, d, sayi + 1
    return sayi, son, None
