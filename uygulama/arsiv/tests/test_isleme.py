import hashlib
import io
import socket
import threading
from datetime import date, timedelta
from unittest import mock

import pypdfium2 as pdfium
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from arsiv import arama, isle, ornek
from arsiv.kapak import ayrac_pdf, kapak_pdf
from arsiv.models import Belge, Kapak, Yukleme

from .ortak import Temel


class IslemeTest(Temel):
    def yukle(self, k, icerik, ad="t.pdf", **alan):
        return self.giris(k).post("/yukle/", {"dosyalar": [SimpleUploadedFile(ad, icerik)], **alan}, follow=True)

    def kapak(self, dosya, **k):
        return kapak_pdf(Kapak.objects.create(dosya=dosya, olusturan=self.ortak, **k))

    def bol(self):
        """Yalnızca bölme adımı; OCR çalıştırmaz."""
        isle.bir_is()
        return Yukleme.objects.latest("zaman")

    def test_taramadan_aramaya(self):
        """Kapaklı tarama -> bölme -> gerçek OCR -> öneri -> arama -> onay."""
        tarama = ornek.tara(self.kapak(self.d1), ornek.yazi_pdf(ornek.FATURA), ayrac_pdf(),
                            ornek.yazi_pdf(ornek.IHTARNAME))
        self.yukle(self.ayse, tarama)
        while isle.bir_is():
            pass
        f, i = Belge.objects.order_by("baslik")
        self.assertEqual([b.durum for b in (f, i)], [Belge.HAZIR] * 2, f.hata)
        self.assertEqual((f.dosya, f.sayfa_sayisi, i.sayfa_sayisi), (self.d1, 1, 1))
        self.assertEqual(f.oneri, {"tarih": "2022-03-14", "tur": self.fatura.pk})
        self.assertEqual(i.oneri["tarih"], "2021-11-03")
        self.assertEqual([b.pk for b in arama.ara(self.ayse, "danışmanlık")], [f.pk])
        self.assertEqual([b.pk for b in arama.ara(self.ayse, "sözleşme tahliye")], [i.pk])
        c = self.giris(self.ayse)
        y = c.get(reverse("belge", args=[f.pk]))
        self.assertContains(y, "sistem önerisi", count=2)
        self.assertContains(y, 'value="2022-03-14"')
        c.post(reverse("belge", args=[f.pk]), {"dosya_no": "2022-017", "tur": self.fatura.pk,
                                               "tarih": "2022-03-14", "baslik": "Mart faturası"})
        self.assertEqual([b.baslik for b in arama.ara(self.ayse, "şahin", yil=2022, tur=self.fatura)],
                         ["Mart faturası"])

    def test_kapaksiz_yuklemede_asil_degismez(self):
        icerik = ornek.yazi_pdf("Bir", "İki")
        self.yukle(self.ayse, icerik, dosya_no="2022-017")
        self.bol()
        b = Belge.objects.get()
        self.assertEqual(b.asil.read(), icerik)
        self.assertEqual(b.sha256, hashlib.sha256(icerik).hexdigest())

    def test_resim_yukleme(self):
        with pdfium.PdfDocument(ornek.yazi_pdf(ornek.KARAR)) as p:
            r, c = p[0].render(scale=2).to_pil(), io.BytesIO()
        r.save(c, "PNG", dpi=(144, 144))
        self.yukle(self.ayse, c.getvalue(), "k.png", dosya_no="2022-017")
        while isle.bir_is():
            pass
        self.assertEqual(Belge.objects.get().oneri["esas_no"], "2022/145")

    def test_yetkisiz_kapak_ve_kapaksiz_tarama_reddedilir(self):
        self.yukle(self.ayse, ornek.tara(self.kapak(self.d2), ornek.yazi_pdf("x")))
        self.assertIn("yetkiniz yok", self.bol().hata)
        self.yukle(self.ayse, ornek.yazi_pdf("y"))
        self.assertIn("belli değil", self.bol().hata)
        self.assertFalse(Belge.objects.exists())

    def test_yetki_islemeden_once_kalkarsa(self):
        self.yukle(self.ayse, ornek.yazi_pdf("y"), dosya_no="2022-017")
        self.d1.sorumlu = self.can
        self.d1.save()
        self.assertEqual(self.bol().durum, Yukleme.HATA)

    def test_form_yetkisiz_dosyayi_ve_yanlis_turu_reddeder(self):
        self.yukle(self.ayse, ornek.yazi_pdf("y"), dosya_no="2021-004")
        y = self.yukle(self.ayse, b"MZ zararli", "fatura.pdf", dosya_no="2022-017")
        self.assertContains(y, "yalnızca PDF")
        self.assertFalse(Yukleme.objects.exists())

    def test_mukerrer(self):
        icerik = ornek.yazi_pdf("y")
        self.yukle(self.ayse, icerik, dosya_no="2022-017")
        self.assertContains(self.yukle(self.ayse, icerik, dosya_no="2022-017"), "zaten arşivde")
        # Göremediği dosyada aynı belgenin bulunduğu Can'a söylenmez.
        self.assertNotContains(self.yukle(self.can, icerik, dosya_no="2021-004"), "zaten arşivde")

    def test_bozuk_pdf(self):
        self.yukle(self.ayse, b"%PDF-1.4 bozuk", dosya_no="2022-017")
        self.assertIn("bozuk veya şifreli", self.bol().hata)

    def test_gecici_hata_uc_kez_denenir_birakilan_is_alinir(self):
        b = self.belge(self.d1, durum=Belge.BEKLIYOR)
        with mock.patch("arsiv.isle.subprocess.run", side_effect=OSError), self.assertLogs("arsiv"):
            for beklenen in (Belge.BEKLIYOR, Belge.BEKLIYOR, Belge.HATA):
                with mock.patch("arsiv.isle._pdf_yap"):
                    isle.bir_is()
                b.refresh_from_db()
                self.assertEqual(b.durum, beklenen)
                self.assertIsNone(isle._al(Belge))  # hemen yeniden denenmez
                Belge.objects.update(alindi=timezone.now() - timedelta(minutes=6))
        call_command("yeniden_dene", stdout=io.StringIO())
        b.refresh_from_db()
        self.assertEqual((b.durum, b.deneme), (Belge.BEKLIYOR, 0))
        Belge.objects.update(durum=Belge.ISLENIYOR, deneme=1, alindi=timezone.now())
        self.assertIsNone(isle._al(Belge))
        Belge.objects.update(alindi=timezone.now() - timedelta(hours=2))
        self.assertEqual(isle._al(Belge).pk, b.pk)

    def test_ocr_sirasindaki_duzeltme_ezilmez(self):
        self.yukle(self.ayse, ornek.yazi_pdf(ornek.FATURA), dosya_no="2022-017")
        self.bol()
        b = isle._al(Belge)
        Belge.objects.filter(pk=b.pk).update(baslik="Elle", tarih=date(2020, 1, 1))
        isle.belgeyi_isle(b)
        b.refresh_from_db()
        self.assertEqual((b.baslik, b.tarih, b.durum), ("Elle", date(2020, 1, 1), Belge.HAZIR))

    def test_virus_taramasi(self):
        def sunucu(yanit):
            s = socket.create_server(("127.0.0.1", 0))

            def calis():
                b, _ = s.accept()
                veri = b""
                while not veri.endswith(b"\0\0\0\0"):
                    veri += b.recv(65536)
                b.sendall(yanit)
                b.close()
                s.close()
            threading.Thread(target=calis, daemon=True).start()
            return f"127.0.0.1:{s.getsockname()[1]}"
        yol = isle.__file__
        for yanit, hata in ((b"stream: OK\0", None), (b"stream: Eicar FOUND\0", isle.KaliciHata),
                            (b"INSTREAM size limit exceeded. ERROR\0", RuntimeError)):
            with override_settings(CLAMAV=sunucu(yanit)):
                if hata:
                    self.assertRaises(hata, isle.virus_tara, yol)
                else:
                    isle.virus_tara(yol)

    def test_saglik(self):
        self.assertEqual(self.client.get("/saglik/").status_code, 200)
        self.assertEqual(self.client.get("/saglik/isci/").status_code, 503)
