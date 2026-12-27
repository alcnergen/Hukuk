"""Arka plan işleri: yüklemeyi belgelere bölme ve OCR."""
import hashlib
import logging
import shutil
import socket
import struct
import subprocess
import tempfile
from datetime import timedelta
from pathlib import Path

import img2pdf
import pikepdf
import pypdfium2 as pdfium
from django.conf import settings
from django.core.files import File
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from . import kapak
from .arama import meta_guncelle, vektor
from .metin import oner
from .models import Belge, BelgeTuru, Dosya, Kapak, Sayfa, Yukleme

log = logging.getLogger("arsiv")
OCR_SURESI = 30 * 60
BIRAKILMIS = timedelta(hours=1)  # OCR_SURESI'nden uzun olmalı
DENEME = 3
BEKLEME = timedelta(minutes=5)  # geçici arıza (ör. virüs tarayıcı açılıyor) geçsin diye


class KaliciHata(Exception):
    """Yeniden denemenin çözmeyeceği, kullanıcıya gösterilecek hata."""


def _indir(alan, hedef):
    with alan.open("rb") as k, open(hedef, "wb") as h:
        shutil.copyfileobj(k, h, 1024 * 1024)


def _ozet(yol):
    with open(yol, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def virus_tara(yol):
    """ClamAV INSTREAM. Tarayıcı ayarlı ama yanıt vermiyorsa işlem durur."""
    if not settings.CLAMAV:
        return
    sunucu, port = settings.CLAMAV.rsplit(":", 1)
    with socket.create_connection((sunucu, int(port)), 120) as s, open(yol, "rb") as f:
        s.sendall(b"zINSTREAM\0")
        while parca := f.read(65536):
            s.sendall(struct.pack("!I", len(parca)) + parca)
        s.sendall(struct.pack("!I", 0))
        yanit = b""
        while parca := s.recv(4096):
            yanit += parca
    if b"FOUND" in yanit:
        raise KaliciHata("Dosyada zararlı yazılım bulundu; işlenmedi.")
    if not yanit.rstrip(b"\0\n").endswith(b"OK"):
        raise RuntimeError("virüs taraması tamamlanamadı")


def _pdf_yap(kaynak, hedef):
    with open(kaynak, "rb") as f:
        bas = f.read(8)
    if bas.startswith(b"%PDF-"):
        shutil.copyfile(kaynak, hedef)
        return
    try:
        with open(hedef, "wb") as h:
            h.write(img2pdf.convert(str(kaynak), rotation=img2pdf.Rotation.ifvalid))
    except Exception as e:
        raise KaliciHata("Resim okunamadı veya desteklenmiyor.") from e


def _bol(y, isaret):
    """[(dosya, tür, sayfa listesi)]; kapak ve ayraçlar belgeye girmez."""
    kapaklar = Kapak.objects.select_related("dosya", "tur").in_bulk(
        {i for i in isaret if i and i != kapak.AYRAC})
    izinli = Dosya.objects.gorunur(y.yukleyen) if y.yukleyen.yukleyebilir else Dosya.objects.none()
    dosya, tur, gruplar, yeni = y.dosya, y.tur, [], True
    if dosya and not izinli.filter(pk=dosya.pk).exists():
        raise KaliciHata("Bu dosyaya yükleme yetkiniz yok.")
    for no, i in enumerate(isaret):
        if i is None:
            if dosya is None:
                raise KaliciHata(f"Sayfa {no + 1} hangi dosyaya ait belli değil: önünde kapak yok ve "
                                 "yüklerken dosya seçilmedi.")
            if yeni:
                gruplar.append((dosya, tur, []))
                yeni = False
            gruplar[-1][2].append(no)
            continue
        yeni = True
        if i != kapak.AYRAC:
            k = kapaklar.get(i)
            # Var olmayan ve yetkisiz kapak aynı mesajı alır; dosyanın varlığı sızmaz.
            if k is None or not izinli.filter(pk=k.dosya_id).exists():
                raise KaliciHata(f"Sayfa {no + 1}: kapak tanınmadı veya dosyaya yetkiniz yok.")
            dosya, tur = k.dosya, k.tur
    if not gruplar:
        raise KaliciHata("Yüklemede kapak dışında sayfa yok.")
    return gruplar


def yuklemeyi_isle(y):
    with tempfile.TemporaryDirectory() as t:
        ham, pdf = Path(t, "ham"), Path(t, "tum.pdf")
        _indir(y.icerik, ham)
        if _ozet(ham) != y.sha256:
            raise KaliciHata("Dosyanın parmak izi tutmuyor; depoda bozulmuş olabilir.")
        virus_tara(ham)
        _pdf_yap(ham, pdf)
        try:
            isaret = kapak.isaretler(pdf)
        except pdfium.PdfiumError as e:
            raise KaliciHata("PDF açılamadı: bozuk veya şifreli.") from e
        gruplar = _bol(y, isaret)
        bolundu = any(isaret)
        kok = Path(y.ad).stem[:280]
        with transaction.atomic():
            for sira, (dosya, tur, sayfalar) in enumerate(gruplar, 1):
                b = Belge(yukleme=y, dosya=dosya, tur=tur, tarih=y.tarih, sayfa_sayisi=len(sayfalar),
                          baslik=f"{kok} – {sira}" if len(gruplar) > 1 else kok)
                if bolundu:
                    parca = Path(t, "parca.pdf")
                    with pikepdf.open(pdf) as k, pikepdf.new() as h:
                        for s in sayfalar:
                            h.pages.append(k.pages[s])
                        h.save(parca)
                    b.sha256 = _ozet(parca)
                    with open(parca, "rb") as f:
                        b.asil.save(f"belge/{b.id.hex[:2]}/{b.id}.pdf", File(f), save=False)
                else:  # bölünmediyse asıl, yüklenen dosyanın kendisidir (e-imza bozulmaz)
                    b.asil, b.sha256 = y.icerik.name, y.sha256
                b.save()
            Yukleme.objects.filter(pk=y.pk).update(durum=Yukleme.HAZIR, hata="")


def belgeyi_isle(b):
    with tempfile.TemporaryDirectory() as t:
        ham, pdf, cikti = Path(t, "ham"), Path(t, "g.pdf"), Path(t, "c.pdf")
        _indir(b.asil, ham)
        _pdf_yap(ham, pdf)
        # Çıktı yalnızca arama kopyasıdır; asıl dosyaya dokunulmaz.
        s = subprocess.run(
            ["ocrmypdf", "-l", "tur", "--skip-text", "--rotate-pages", "--deskew", "--output-type", "pdf",
             "--invalidate-digital-signatures", "--jobs", str(settings.OCR_ISLEMCI), "--quiet",
             str(pdf), str(cikti)], capture_output=True, text=True, timeout=OCR_SURESI)
        if s.returncode:
            log.error("ocrmypdf %s: kod %s: %s", b.pk, s.returncode, s.stderr[-500:])
            raise RuntimeError(f"OCR başarısız (kod {s.returncode})")
        with pdfium.PdfDocument(cikti) as p:
            metinler = [p[i].get_textpage().get_text_bounded().replace("\x00", "") for i in range(len(p))]
        az = [i for i, m in enumerate(metinler, 1) if len(m.strip()) < 20]
        turler = list(BelgeTuru.objects.values_list("id", "ad"))
        eski = b.aranabilir.name
        with open(cikti, "rb") as f:
            b.aranabilir.save(f"aranabilir/{b.id.hex[:2]}/{b.id}.pdf", File(f), save=False)
        with transaction.atomic():
            Sayfa.objects.filter(belge=b).delete()
            for no, m in enumerate(metinler, 1):
                Sayfa.objects.create(belge=b, no=no, metin=m, vektor=vektor(m))
            # update: OCR sürerken kullanıcının yaptığı etiket düzeltmesi ezilmesin.
            Belge.objects.filter(pk=b.pk).update(
                aranabilir=b.aranabilir.name, sayfa_sayisi=len(metinler), durum=Belge.HAZIR, hata="",
                oneri=oner("\n".join(metinler[:2]), turler),
                uyari=("Metin çok az okundu, sayfa: " + ", ".join(map(str, az[:15]))) if az else "")
            meta_guncelle(Belge.objects.filter(pk=b.pk))
        if eski and eski != b.aranabilir.name:
            b.aranabilir.storage.delete(eski)


def _al(model):
    """Sıradaki işi kilitleyip alır. Birden çok işçi aynı işi alamaz."""
    with transaction.atomic():
        i = (model.objects.select_for_update(skip_locked=True)
             .filter(Q(durum=model.BEKLIYOR, alindi=None)
                     | Q(durum=model.BEKLIYOR, alindi__lt=timezone.now() - BEKLEME)
                     | Q(durum=model.ISLENIYOR, alindi__lt=timezone.now() - BIRAKILMIS))
             .order_by("zaman").first())
        if i is None:
            return None
        if i.deneme >= DENEME:  # işçi her denemede çökmüş
            model.objects.filter(pk=i.pk).update(durum=model.HATA, hata="İşlem tekrar tekrar yarıda kaldı.")
            return False
        model.objects.filter(pk=i.pk).update(durum=model.ISLENIYOR, alindi=timezone.now(),
                                             deneme=F("deneme") + 1)
        i.refresh_from_db()
        return i


def bir_is():
    """Bir iş yapar; iş yoksa False döner."""
    for model, islev in ((Yukleme, yuklemeyi_isle), (Belge, belgeyi_isle)):
        i = _al(model)
        if i is None:
            continue
        if i is False:
            return True
        try:
            islev(i)
        except KaliciHata as e:
            model.objects.filter(pk=i.pk).update(durum=model.HATA, hata=str(e)[:300])
        except Exception as e:
            log.exception("%s %s işlenemedi", model.__name__, i.pk)
            son = i.deneme >= DENEME
            model.objects.filter(pk=i.pk).update(
                durum=model.HATA if son else model.BEKLIYOR,
                hata=f"İşlenemedi ({type(e).__name__}). Sistem yöneticisine bildirin." if son else "")
        return True
    return False
