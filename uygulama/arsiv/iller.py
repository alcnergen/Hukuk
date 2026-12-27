"""İl ve bölge bilgisi. Harita çizimleri veri/iller.json içindedir (lisans: veri/LISANS.txt)."""
import json
from pathlib import Path

ILLER = json.loads((Path(__file__).parent / "veri" / "iller.json").read_text(encoding="utf-8"))
BOLGELER = {"marmara": "Marmara", "ege": "Ege", "akdeniz": "Akdeniz", "ic-anadolu": "İç Anadolu",
            "karadeniz": "Karadeniz", "dogu-anadolu": "Doğu Anadolu", "guneydogu-anadolu": "Güneydoğu Anadolu"}
_ALFABE = {h: i for i, h in enumerate("abcçdefgğhıijklmnoöprsştuüvyz")}


def _sira(ad):
    return [_ALFABE.get(h, 99) for h in ad.replace("İ", "i").replace("I", "ı").lower()]


IL_SECENEK = [(i["plaka"], i["ad"]) for i in sorted(ILLER, key=lambda i: _sira(i["ad"]))]


def bolge_plakalari(bolge):
    return [i["plaka"] for i in ILLER if i["bolge"] == bolge]


def bolge_merkezi(bolge):
    """Yüzölçümüne göre ağırlıklı orta nokta: harita etiketinin yeri."""
    iller = [i for i in ILLER if i["bolge"] == bolge]
    toplam = sum(i["alan"] for i in iller)
    return tuple(round(sum(i[e] * i["alan"] for i in iller) / toplam) for e in "xy")
