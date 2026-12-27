"""Türkçe metin sadeleştirme, arama sorgusu parçalama ve bilgi önerme."""
import re
from datetime import date

_KUCUK = str.maketrans("Iİ", "ıi")
_SADE = str.maketrans("ıçğöşüâîû", "icgosuaiu")
# Esas/karar numarası (2022/145) tek parça olarak indekslenir.
_NUMARA = re.compile(r"(?<![\d/.])((?:19|20)\d{2})\s*/\s*(\d{1,6})(?![\d/])")


def kucult(s):
    return s.translate(_KUCUK).lower()


def sadelestir(s):
    """Türkçe harf farklarını kaldırır; uzunluğu değiştirmez."""
    return kucult(s).translate(_SADE)


def _parcala(s):
    return re.findall(r"[^\W_]+", _NUMARA.sub(r" \1x\2 ", s))


def indeks_metinleri(s):
    """(kök bulma için Türkçe metin, birebir arama için sade metin)"""
    s = s.replace("\x00", " ")
    return " ".join(_parcala(kucult(s))), " ".join(_parcala(sadelestir(s)))


def sorgu_terimleri(q):
    """Her terim parça listesidir; tırnaklı ifade tek terim sayılır."""
    terimler = []
    q = _NUMARA.sub(r"\1/\2", q)  # "2022 / 145" boşlukları birleşsin
    for tirnakli, kelime in re.findall(r'"([^"]+)"|([^\s"]+)', q):
        parcalar = _parcala(kucult(tirnakli or kelime))
        if parcalar:
            terimler.append((parcalar, bool(tirnakli)))
    return terimler[:10]


AYLAR = {a: i for i, a in enumerate(
    "ocak subat mart nisan mayis haziran temmuz agustos eylul ekim kasim aralik".split(), 1)}
_TARIH = re.compile(r"(?<!\d)(\d{1,2})\s*[./-]\s*(\d{1,2})\s*[./-]\s*((?:19|20)\d{2})(?!\d)"
                    r"|(?<!\d)(\d{1,2})\s+(" + "|".join(AYLAR) + r")\s+((?:19|20)\d{2})(?!\d)")
_ESAS = re.compile(r"(?:esas\s*(?:no|numarasi)?\s*[:.]*\s*((?:19|20)\d{2})\s*/\s*(\d+))"
                   r"|((?:19|20)\d{2})\s*/\s*(\d+)\s*(?:e\b|esas)")


# Belgenin başlığında tür adı aynen geçmeyebilir.
_TUR_IPUCU = {"dava dilekcesi": ("hakimligine",), "mahkeme karari": ("gerekceli karar", "turk milleti adina")}


def oner(metin, turler):
    """Metinden tarih, esas no ve tür önerir. Yalnızca öneridir; insan onaylar."""
    s = " ".join(sadelestir(metin).split())  # satır sonunda bölünen ifadeler birleşsin
    oneri = {}
    for m in _TARIH.finditer(s):
        g, a, y = (m[1], m[2], m[3]) if m[1] else (m[4], AYLAR[m[5]], m[6])
        try:
            t = date(int(y), int(a), int(g))
        except ValueError:
            continue
        if t <= date.today():
            oneri["tarih"] = t.isoformat()
            break
    if m := _ESAS.search(s):
        oneri["esas_no"] = f"{m[1] or m[3]}/{m[2] or m[4]}"
    # Başlık sayfanın üstündedir: metinde en önce geçen tür adı kazanır.
    adaylar = [(s.find(ifade), kimlik) for kimlik, ad in turler
               for ifade in (sadelestir(ad), *_TUR_IPUCU.get(sadelestir(ad), ()))]
    adaylar = [a for a in adaylar if a[0] >= 0]
    if adaylar:
        oneri["tur"] = min(adaylar)[1]
    return oneri
