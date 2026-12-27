"""Excel/CSV dosyasından toplu müşteri aktarma: oku -> karşılaştır -> (onaydan sonra) uygula."""
import csv
import io
import re
import unicodedata
import zipfile

from django.db import transaction
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from openpyxl.worksheet.datavalidation import DataValidation

from .iller import IL_SECENEK, ILLER
from .metin import kucult, sadelestir
from .models import Musteri

DOSYA_SINIRI = 10 * 1024 ** 2
ACILMIS_SINIR = 300 * 1024 ** 2  # sıkıştırma bombasına karşı
SATIR_SINIRI = 50_000
SUTUN_SINIRI = 60
BOS_SATIR_SINIRI = 1000  # biçimlendirilmiş ama boş yüz binlerce satır taranmasın

AD_BASLIK = {"musteri", "musteri adi", "musteri unvani", "musteri unvan", "ad", "adi", "ad soyad", "adi soyadi", "unvan",
             "unvani", "ticari unvan", "firma", "firma adi", "firma unvani", "sirket", "sirket adi", "cari", "cari adi",
             "cari unvan", "cari unvani", "cari hesap adi"}
IL_BASLIK = {"il", "ili", "il adi", "sehir", "sehir adi", "plaka", "plaka kodu", "il kodu", "city"}

IL_ADLARI = {sadelestir(i["ad"]): i["plaka"] for i in ILLER} | {
    "afyon": 3, "antep": 27, "g antep": 27, "gantep": 27, "maras": 46, "k maras": 46, "kmaras": 46, "urfa": 63,
    "s urfa": 63, "surfa": 63, "icel": 33, "izmit": 41, "adapazari": 54, "antakya": 31}


class AktarimHatasi(Exception):
    """Kullanıcıya olduğu gibi gösterilir."""


def _metin(h):
    if h is None or isinstance(h, bool):
        return ""
    if isinstance(h, float) and h.is_integer():
        h = int(h)
    s = unicodedata.normalize("NFC", str(h))
    return " ".join("".join(c if c.isprintable() else " " for c in s).split())


def _baslik(h):
    return " ".join(re.findall(r"[a-z0-9]+", sadelestir(_metin(h))))


def anahtar(ad):
    """Büyük/küçük harf ve boşluk farkı aynı müşteridir; diğer farklar değildir."""
    return kucult(_metin(ad))


def plaka_bul(s):
    """'İstanbul', 'ISTANBUL', 34, 'TR-34', 'Kadıköy/İstanbul' -> 34. Emin değilse None."""
    def tek(p):
        if m := re.fullmatch(r"(?:tr[ -]?)?0?(\d{1,2})", p):
            return int(m[1]) if 1 <= int(m[1]) <= 81 else None
        return IL_ADLARI.get(" ".join(re.findall(r"[a-z0-9]+", p)))
    s = sadelestir(_metin(s))
    if bulunan := tek(s):
        return bulunan
    bulunan = {tek(p.strip()) for p in re.split(r"[/\\,;|()–-]", s)} - {None}
    return bulunan.pop() if len(bulunan) == 1 else None


def _xlsx(veri):
    try:
        with zipfile.ZipFile(io.BytesIO(veri)) as z:
            if sum(i.file_size for i in z.infolist()) > ACILMIS_SINIR:
                raise AktarimHatasi("Dosyanın içeriği çok büyük. Yalnızca müşteri listesini içeren bir dosya deneyin.")
        kitap = load_workbook(io.BytesIO(veri), read_only=True, data_only=True, keep_links=False)
        for sayfa in kitap.worksheets:
            if sayfa.sheet_state == "visible":
                sayfa.reset_dimensions()  # bazı programlar boyutu yanlış yazar
                yield sayfa.iter_rows(max_col=SUTUN_SINIRI, values_only=True)
    except AktarimHatasi:
        raise
    except Exception as h:  # openpyxl bozuk dosyada çok çeşitli hata verir
        raise AktarimHatasi("Excel dosyası okunamadı. Dosyayı Excel'de açıp yeniden .xlsx olarak kaydedin.") from h


def _csv(veri):
    try:
        metin = veri.decode("utf-8-sig")
    except UnicodeDecodeError:
        metin = veri.decode("cp1254", errors="replace")
    ilk = metin.lstrip().split("\n", 1)[0]
    ayirac = max(";\t,", key=ilk.count)
    try:
        yield from [list(csv.reader(io.StringIO(metin, newline=""), delimiter=ayirac))]
    except csv.Error as h:
        raise AktarimHatasi("CSV dosyası okunamadı. Dosyayı .xlsx olarak kaydedip deneyin.") from h


def oku(veri):
    """[[satır no, ad, il metni]]. Başlık ilk 20 satırda, herhangi bir sayfada aranır."""
    if len(veri) > DOSYA_SINIRI:
        raise AktarimHatasi(f"Dosya en çok {DOSYA_SINIRI // 1024 ** 2} MB olabilir.")
    if veri.startswith(b"\xd0\xcf\x11\xe0"):
        raise AktarimHatasi("Bu dosya eski Excel biçiminde (.xls) veya parolalı. "
                            "Excel'de parolasız olarak .xlsx biçiminde kaydedip yeniden yükleyin.")
    if not veri.startswith(b"PK") and b"\0" in veri[:4096]:
        raise AktarimHatasi("Yalnızca .xlsx ve .csv dosyaları okunabilir.")
    gorulen = []
    for satirlar in (_xlsx if veri.startswith(b"PK") else _csv)(veri):
        sutun, sonuc, bos = None, [], 0
        for no, satir in enumerate(satirlar, 1):
            if sutun is None:
                basliklar = [_baslik(h) for h in satir]
                ad = next((i for i, b in enumerate(basliklar) if b in AD_BASLIK), None)
                il = next((i for i, b in enumerate(basliklar) if b in IL_BASLIK), None)
                if ad is not None and (il is not None or sum(map(bool, basliklar)) > 1 or basliklar[ad] != "ad"):
                    sutun = ad, il
                elif no >= 20:
                    break
                elif not gorulen:
                    gorulen = [_metin(h) for h in satir if _metin(h)][:8]
                continue
            deger = [_metin(satir[i]) if i is not None and i < len(satir) else "" for i in sutun]
            if not any(deger):
                bos += 1
                if bos >= BOS_SATIR_SINIRI:
                    break
                continue
            bos = 0
            if len(sonuc) >= SATIR_SINIRI:
                raise AktarimHatasi(f"Bir seferde en çok {SATIR_SINIRI} satır aktarılabilir. Dosyayı bölün.")
            sonuc.append([no, *deger])
        if sonuc:
            return sonuc
        if sutun:
            raise AktarimHatasi("Başlık bulundu ama altında müşteri satırı yok.")
    ek = f" Dosyada görülen ilk satır: {', '.join(gorulen)}." if gorulen else ""
    raise AktarimHatasi("Müşteri adı sütunu bulunamadı. Sütun başlığı “Müşteri adı” veya “Unvan” olmalı." + ek)


def karsilastir(satirlar, kullanici):
    """Dosyayı kayıtlı müşterilerle karşılaştırır; hiçbir şey yazmaz."""
    s = {"yeni": [], "il_eklenecek": [], "il_farkli": [], "il_taninmadi": [], "atlanan": [], "ayni": 0}
    dosyadaki = {}
    for no, ad, il in satirlar:
        plaka = plaka_bul(il) if il else None
        if not ad or ad.startswith("#"):  # #YOK, #REF! gibi Excel hataları
            s["atlanan"].append((no, ad, "Müşteri adı boş veya hatalı"))
            continue
        if len(ad) > 200:
            s["atlanan"].append((no, ad[:80] + "…", "Ad 200 karakterden uzun"))
            continue
        if il and plaka is None:
            s["il_taninmadi"].append((no, ad, il))
        onceki = dosyadaki.get(anahtar(ad))
        if onceki is None:
            dosyadaki[anahtar(ad)] = [no, ad, plaka]
        elif plaka and onceki[2] and plaka != onceki[2]:
            s["atlanan"].append((no, ad, f"{onceki[0]}. satırla aynı müşteri, farklı il; ilk satır alındı"))
        else:
            onceki[2] = onceki[2] or plaka
            s["atlanan"].append((no, ad, f"{onceki[0]}. satırın tekrarı"))
    kayitli = {}
    for m in Musteri.objects.order_by("pk"):
        kayitli.setdefault(anahtar(m.ad), m)
    # Engelli müşteri değiştirilmez ve ayrıca belirtilmez.
    gorunur = set(Musteri.objects.gorunur(kullanici).values_list("pk", flat=True))
    il_adi = dict(IL_SECENEK)
    for k, (no, ad, plaka) in dosyadaki.items():
        m = kayitli.get(k)
        if m is None:
            s["yeni"].append({"no": no, "ad": ad, "plaka": plaka, "il": il_adi.get(plaka, "")})
        elif not plaka or m.il == plaka or m.pk not in gorunur:
            s["ayni"] += 1
        else:
            s["il_farkli" if m.il else "il_eklenecek"].append(
                {"no": no, "ad": m.ad, "plaka": plaka, "il": il_adi[plaka], "eski": il_adi.get(m.il, ""), "kayit": m})
    return s


def uygula(satirlar, kullanici, ili_degistir=False):
    """Onay anındaki verilerle yeniden karşılaştırıp yazar. Denetim için özet döndürür."""
    with transaction.atomic():
        s = karsilastir(satirlar, kullanici)
        Musteri.objects.bulk_create([Musteri(ad=y["ad"], il=y["plaka"]) for y in s["yeni"]], batch_size=1000)
        degisen = s["il_eklenecek"] + (s["il_farkli"] if ili_degistir else [])
        for d in degisen:
            d["kayit"].il = d["plaka"]
        Musteri.objects.bulk_update([d["kayit"] for d in degisen], ["il"], batch_size=1000)
    return {"yeni": len(s["yeni"]), "il_eklenen": len(s["il_eklenecek"]),
            "il_degisen": len(s["il_farkli"]) if ili_degistir else 0, "atlanan": len(s["atlanan"])}


def sablon():
    kitap = Workbook()
    sayfa = kitap.active
    sayfa.title = "Müşteriler"
    sayfa.append(["Müşteri adı", "İl"])
    iller = kitap.create_sheet("İller")
    for _, ad in IL_SECENEK:
        iller.append([ad])
    kural = DataValidation(type="list", formula1=f"'İller'!$A$1:$A${len(IL_SECENEK)}", allow_blank=True)
    sayfa.add_data_validation(kural)
    kural.add(f"B2:B{SATIR_SINIRI + 1}")
    for h in sayfa[1]:
        h.font = Font(bold=True)
    sayfa.column_dimensions["A"].width, sayfa.column_dimensions["B"].width = 55, 22
    sayfa.freeze_panes = "A2"
    cikti = io.BytesIO()
    kitap.save(cikti)
    return cikti.getvalue()
