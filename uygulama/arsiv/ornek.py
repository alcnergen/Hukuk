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


# Gerçek dağılım değildir; haritanın dolu görünmesi için kabaca seçilmiş ağırlıklar.
IL_AGIRLIK = {34: 90, 6: 42, 35: 36, 16: 22, 7: 20, 41: 14, 1: 13, 27: 12, 42: 11, 33: 9, 20: 8, 48: 8, 55: 7, 61: 7,
              38: 7, 26: 6, 59: 6, 54: 6, 10: 5, 9: 5, 45: 5, 21: 5, 31: 4, 44: 4, 23: 3, 25: 3, 65: 3, 63: 3, 17: 3,
              67: 3, 52: 3, 28: 2, 53: 2, 58: 2, 66: 2, 3: 2, 43: 2, 39: 2, 22: 2, 14: 2, 81: 2, 46: 2, 80: 1, 47: 1,
              72: 1, 5: 1, 60: 1, 19: 1, 24: 1, 36: 1, 32: 1, 15: 1, 51: 1, 50: 1, 40: 1, 77: 1, 11: 1, 78: 1}


def musteri_dagit(adet, tohum=7):
    """[(ad, plaka)]: aynı tohum aynı dağılımı verir."""
    import random
    secilen = random.Random(tohum).choices(list(IL_AGIRLIK), IL_AGIRLIK.values(), k=adet)
    return [(f"Örnek Müşteri {i:04d}", il) for i, il in enumerate(secilen, 1)]
