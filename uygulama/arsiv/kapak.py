"""Karekodlu kapak ve ayraç sayfaları: üretme ve taramada tanıma."""
import io
import uuid
from pathlib import Path

import pypdfium2 as pdfium
import segno
import zxingcpp
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

ON_EK, AYRAC = "ARSIV1:", "AYRAC"
_FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")


def _sayfa(kod, baslik, satirlar):
    if "DejaVu" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("DejaVu", str(_FONT)))
    qr, cikti = io.BytesIO(), io.BytesIO()
    segno.make(ON_EK + kod, error="h").save(qr, kind="png", scale=12, border=4)
    qr.seek(0)
    c = canvas.Canvas(cikti, pagesize=A4)
    en, boy = A4
    c.setFont("DejaVu", 26)
    c.drawCentredString(en / 2, boy - 35 * mm, baslik)
    c.drawImage(ImageReader(qr), en / 2 - 45 * mm, boy - 140 * mm, 90 * mm, 90 * mm)
    c.setFont("DejaVu", 13)
    for i, s in enumerate(satirlar):
        c.drawCentredString(en / 2, boy - (160 + 9 * i) * mm, s[:75])
    c.save()
    return cikti.getvalue()


def kapak_pdf(k):
    d = k.dosya
    satirlar = [f"Dosya: {d.no}", f"Müvekkil: {d.muvekkil.ad}"]
    if d.esas_no:
        satirlar.append(f"Esas no: {d.esas_no}")
    if k.tur:
        satirlar.append(f"Belge türü: {k.tur.ad}")
    return _sayfa(str(k.id), "DOSYA KAPAĞI", satirlar + ["Bu sayfayı dosyanın en önüne koyun."])


def ayrac_pdf():
    return _sayfa(AYRAC, "BELGE AYRACI", ["Aynı dosyadaki iki belgenin arasına koyun.",
                                          "Tekrar tekrar kullanılabilir."])


def isaretler(yol):
    """Her sayfa için None, AYRAC veya kapak UUID'si."""
    sonuc = []
    with pdfium.PdfDocument(yol) as pdf:
        for i in range(len(pdf)):
            sayfa = pdf[i]
            # Dev boyutlu sayfa belleği tüketmesin diye ölçek sınırlanır.
            olcek = min(150 / 72, 2500 / max(sayfa.get_size()))
            resim = sayfa.render(scale=olcek, grayscale=True).to_pil()
            sayfa.close()
            isaret = None
            for b in zxingcpp.read_barcodes(resim, formats=zxingcpp.BarcodeFormat.QRCode):
                if b.text.startswith(ON_EK):
                    kod = b.text[len(ON_EK):]
                    try:
                        isaret = AYRAC if kod == AYRAC else uuid.UUID(kod)
                    except ValueError:
                        continue
                    break
            sonuc.append(isaret)
    return sonuc
