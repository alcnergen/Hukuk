"""Arama katmanı. OpenSearch'e geçişte yalnızca bu dosya değişecek."""
import re

from django.contrib.postgres.search import SearchQuery, SearchVector
from django.db.models import Case, F, IntegerField, Q, Value, When
from django.utils.html import format_html

from .iller import bolge_plakalari
from .metin import indeks_metinleri, sadelestir, sorgu_terimleri
from .models import Belge, BelgeTuru, Sayfa


def vektor(metin):
    kok, sade = indeks_metinleri(metin)
    return SearchVector(Value(kok), config="turkish") + SearchVector(Value(sade), config="simple")


def meta_guncelle(belgeler):
    """Belgenin kendi metninde geçmese de müşteri, dosya no vb. ile bulunmasını sağlar."""
    for b in belgeler.select_related("dosya__musteri", "dosya__sorumlu", "tur").iterator(chunk_size=500):
        d = b.dosya
        parcalar = [b.baslik, d.no, d.musteri.ad, d.konu, d.mahkeme, d.esas_no, d.karar_no, d.karsi_taraf,
                    d.sorumlu.get_full_name(), b.tur.ad if b.tur else "",
                    b.tarih.strftime("%d.%m.%Y") if b.tarih else ""]
        Belge.objects.filter(pk=b.pk).update(meta=vektor(" . ".join(parcalar)))


def _sorgu(parcalar, tirnakli):
    # Parçalar yalnızca harf ve rakam içerir (bkz. metin._parcala); ham sorguya konması güvenlidir.
    sade = " <-> ".join(f"'{sadelestir(p)}'" for p in parcalar)
    if tirnakli:
        return SearchQuery(sade, config="simple", search_type="raw")
    q = SearchQuery(sade + ":*", config="simple", search_type="raw")
    if len(parcalar) == 1:
        q = q | SearchQuery(parcalar[0], config="turkish", search_type="plain")
    return q


def filtre_cikar(q):
    """"2022 fatura X" -> ({'yil': 2022, 'tur': <Fatura>}, "X"). Tırnak içine dokunmaz."""
    turler = {sadelestir(t.ad): t for t in BelgeTuru.objects.all()}
    bulunan, kalan = {}, []
    for parca in re.findall(r'"[^"]*"|[^\s"]+', q):
        if "yil" not in bulunan and re.fullmatch(r"(19|20)\d{2}", parca):
            bulunan["yil"] = int(parca)
        elif "tur" not in bulunan and sadelestir(parca) in turler:
            bulunan["tur"] = turler[sadelestir(parca)]
        else:
            kalan.append(parca)
    return bulunan, " ".join(kalan)


def ara(kullanici, q="", yil=None, tur=None, musteri=None, bolge="", il=None, dosya_no="", esas_no="",
        ilk=None, son=None):
    belgeler = Belge.objects.gorunur(kullanici).select_related("dosya__musteri", "tur")
    if yil:
        belgeler = belgeler.filter(tarih__year=yil)
    if tur:
        belgeler = belgeler.filter(tur=tur)
    if musteri:
        belgeler = belgeler.filter(dosya__musteri=musteri)
    if bolge:
        belgeler = belgeler.filter(dosya__musteri__il__in=bolge_plakalari(bolge))
    if il:
        belgeler = belgeler.filter(dosya__musteri__il=il)
    if dosya_no:
        belgeler = belgeler.filter(dosya__no__iexact=dosya_no.strip())
    if esas_no:
        belgeler = belgeler.filter(dosya__esas_no__icontains=re.sub(r"\s+", "", esas_no))
    if ilk:
        belgeler = belgeler.filter(tarih__gte=ilk)
    if son:
        belgeler = belgeler.filter(tarih__lte=son)
    hepsi_meta = Q()
    for parcalar, tirnakli in sorgu_terimleri(q):
        s = _sorgu(parcalar, tirnakli)
        # VEYA yerine birleşim: iki tarafın da GIN dizini kullanılabilsin.
        belgeler = belgeler.filter(pk__in=Belge.objects.filter(meta=s).values("pk").union(
            Sayfa.objects.filter(vektor=s).values("belge")))
        hepsi_meta &= Q(meta=s)
    if hepsi_meta:
        belgeler = belgeler.annotate(oncelik=Case(When(hepsi_meta, then=0), default=1,
                                                  output_field=IntegerField()))
        return belgeler.order_by("oncelik", F("tarih").desc(nulls_last=True), "-zaman", "id")
    return belgeler.order_by(F("tarih").desc(nulls_last=True), "-zaman", "id")


def alinti(belge, q, uzunluk=220):
    """Eşleşen ilk sayfa ve vurgulu alıntı: (sayfa no, html)."""
    terimler = sorgu_terimleri(q)
    if not terimler:
        return 1, ""
    kosul = Q()
    for t in terimler:
        kosul |= Q(vektor=_sorgu(*t))
    s = Sayfa.objects.filter(kosul, belge=belge).order_by("no").first()
    if not s:
        return 1, ""
    sade = sadelestir(s.metin)
    for parcalar, _ in terimler:
        kelime = sadelestir(parcalar[0]).replace("x", "/") if "x" in parcalar[0] and parcalar[0][0].isdigit() \
            else sadelestir(parcalar[0])
        # Kökten eşleşmede kelime aynen geçmeyebilir; kısa önekle de denenir.
        for aday in (kelime, kelime[:5]):
            i = sade.find(aday)
            if i >= 0:
                bas = max(0, i - uzunluk // 3)
                return s.no, format_html("{}<mark>{}</mark>{}", s.metin[bas:i], s.metin[i:i + len(aday)],
                                         s.metin[i + len(aday):bas + uzunluk])
    return s.no, format_html("{}", s.metin[:uzunluk])
