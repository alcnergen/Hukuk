"""Açılış ekranının sayıları. Yalnızca kullanıcının görebildiği kayıtlardan hesaplanır."""
from collections import Counter

from .iller import BOLGELER, ILLER, bolge_merkezi
from .models import Belge, Dosya, Musteri, Rol

BASAMAK = 5


def _bicim(n):
    return f"{n:,}".replace(",", ".")


def basamaklar(en_cok, esit=False):
    """Üst sınırlar. İl sayıları çok çarpık dağıldığından aralıklar katlanarak, bölgelerde eşit büyür."""
    if not en_cok:
        return []
    if esit:
        return sorted({-(-en_cok * k // BASAMAK) for k in range(1, BASAMAK + 1)})
    sinir = {max(1, round((en_cok + 1) ** (k / BASAMAK)) - 1) for k in range(1, BASAMAK)} | {en_cok}
    return sorted(sinir)


def _seviye(n, sinirlar):
    if not n:
        return 0
    # Az sayıda aralık varsa koyu uçtan başlanır; en yüksek değer hep en belirgin renktir.
    return BASAMAK - len(sinirlar) + 1 + next(i for i, s in enumerate(sinirlar) if n <= s)


def _lejant(sinirlar):
    alt, sonuc = 1, []
    for s in sinirlar:
        sonuc.append({"seviye": _seviye(s, sinirlar), "ad": _bicim(s) if s == alt else f"{_bicim(alt)}–{_bicim(s)}"})
        alt = s + 1
    return sonuc


def _cubuklar(satirlar):
    en_cok = max((n for *_, n in satirlar), default=0)
    return [{"anahtar": a, "ad": ad, "sayi": _bicim(n), "yuzde": round(100 * n / en_cok) if en_cok else 0}
            for a, ad, n in satirlar]


def ozet(k):
    belgeler = Belge.objects.gorunur(k)
    dosyalar = Dosya.objects.filter(pk__in=belgeler.values("dosya")) if k.rol == Rol.MUHASEBE \
        else Dosya.objects.gorunur(k)
    musteriler = Musteri.objects.gorunur(k)
    sayilar = Counter(musteriler.values_list("il", flat=True))
    toplam, ilsiz = sum(sayilar.values()), sayilar.pop(None, 0)
    bolge_sayisi = Counter()
    for i in ILLER:
        bolge_sayisi[i["bolge"]] += sayilar[i["plaka"]]
    il_sinir = basamaklar(max(sayilar.values(), default=0))
    bolge_sinir = basamaklar(max(bolge_sayisi.values(), default=0), esit=True)
    sirali = sorted((i for i in ILLER if sayilar[i["plaka"]]), key=lambda i: (-sayilar[i["plaka"]], i["plaka"]))
    etiketli = {i["plaka"] for i in sirali[:8]}
    return {
        "toplam": _bicim(toplam), "ilsiz": _bicim(ilsiz) if ilsiz else "", "il_sayisi": len(sirali),
        "dosya": _bicim(dosyalar.count()), "belge": _bicim(belgeler.count()),
        "bekleyen": _bicim(belgeler.filter(onayli=False).count()),
        "iller": [{**i, "bolge_ad": BOLGELER[i["bolge"]], "adet": sayilar[i["plaka"]],
                   "sayi": _bicim(sayilar[i["plaka"]]), "bolge_sayi": _bicim(bolge_sayisi[i["bolge"]]),
                   "s": _seviye(sayilar[i["plaka"]], il_sinir), "b": _seviye(bolge_sayisi[i["bolge"]], bolge_sinir),
                   "etiket": i["plaka"] in etiketli} for i in ILLER],
        "bolge_etiket": [{"ad": ad, "sayi": _bicim(bolge_sayisi[a]), "x": bolge_merkezi(a)[0],
                          "y": bolge_merkezi(a)[1]} for a, ad in BOLGELER.items()],
        "bolgeler": _cubuklar(sorted(((a, ad, bolge_sayisi[a]) for a, ad in BOLGELER.items()), key=lambda s: -s[2])),
        "ilk_iller": _cubuklar([(i["plaka"], i["ad"], sayilar[i["plaka"]]) for i in sirali[:6]]),
        "tablo": [{"ad": i["ad"], "bolge": BOLGELER[i["bolge"]], "sayi": _bicim(sayilar[i["plaka"]])} for i in sirali],
        "il_lejant": _lejant(il_sinir), "bolge_lejant": _lejant(bolge_sinir),
    }
