"""Sahte belge üretir. Testler ve ornek_veri komutu kullanır; gerçek veri içermez."""
import io

import pypdfium2 as pdfium
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from .kapak import _FONT


def yazi_pdf(*sayfalar):
    pdfmetrics.registerFont(TTFont("DejaVu", str(_FONT)))
    cikti = io.BytesIO()
    c = canvas.Canvas(cikti, pagesize=A4)
    for s in sayfalar:
        for i, satir in enumerate(s.splitlines()):
            c.setFont("DejaVu", 20 if i == 0 else 13)
            c.drawString(60, 770 - 26 * i, satir)
        c.showPage()
    c.save()
    return cikti.getvalue()


def tara(*pdfler, dpi=200):
    """PDF'leri metin katmanı olmayan tek bir resim PDF'ine çevirir (tarayıcı taklidi)."""
    resimler = []
    for p in pdfler:
        with pdfium.PdfDocument(p) as belge:
            resimler += [belge[i].render(scale=dpi / 72).to_pil().convert("L") for i in range(len(belge))]
    cikti = io.BytesIO()
    resimler[0].save(cikti, "PDF", resolution=dpi, save_all=True, append_images=resimler[1:])
    return cikti.getvalue()


FATURA = """FATURA
Fatura Tarihi: 14.03.2022
Fatura No: SHN2022000000341
Sayın Şahin İnşaat Anonim Şirketi
Hukuki danışmanlık hizmet bedeli
Vergiler dahil toplam: 24.000,00 TL"""
IHTARNAME = """İHTARNAME
Keşideci: Şahin İnşaat Anonim Şirketi
Tarih: 3 Kasım 2021
Kira sözleşmesinin feshi hakkında ihtar edilir.
Taşınmazın otuz gün içinde tahliyesi gerekmektedir."""
KARAR = """MAHKEME KARARI
İstanbul 3. Asliye Ticaret Mahkemesi
ESAS NO: 2022/145
Karar tarihi: 21.06.2023
Davanın kısmen kabulüne karar verilmiştir."""
