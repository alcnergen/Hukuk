import io
from datetime import timedelta
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from openpyxl import Workbook, load_workbook

from arsiv import aktar
from arsiv.models import Denetim, Musteri, MusteriAktarim, Yetki

from .ortak import Temel


def excel(*satirlar, onceki_sayfa=None):
    k = Workbook()
    if onceki_sayfa:
        k.active.append(onceki_sayfa)
        k.create_sheet("Liste")
    for s in satirlar:
        k.worksheets[-1].append(s)
    b = io.BytesIO()
    k.save(b)
    return b.getvalue()


class OkumaTest(Temel):
    def test_il_yazimlari(self):
        for deger, plaka in (("İstanbul", 34), ("ISTANBUL", 34), ("istanbul ", 34), (34, 34), (6.0, 6), ("06", 6), ("TR-34", 34),
                             ("Kadıköy/İstanbul", 34), ("34 - İstanbul", 34), ("İstanbul (Avrupa)", 34), ("I\u0307zmir", 35),
                             ("Ş.Urfa", 63), ("K.Maraş", 46), ("Hakkari", 30), ("İçel", 33), ("AFYON", 3),
                             ("Ankara/İzmir", None), ("Berlin", None), (82, None), (0, None), ("", None)):
            self.assertEqual(aktar.plaka_bul(deger), plaka, deger)

    def test_baslik_ust_satirlarda_ve_baska_sayfada_bulunur(self):
        v = excel(["2026 müşteri raporu"], [], ["Kod", "CARİ ÜNVANI", "Tel", "Şehir"], [1, " Ak  Ltd. ", "0212", "Bursa"],
                  [], [2, "Bak A.Ş."], onceki_sayfa=["Kapak"])
        self.assertEqual(aktar.oku(v), [[4, "Ak Ltd.", "Bursa"], [6, "Bak A.Ş.", ""]])

    def test_csv(self):
        for kod in ("utf-8-sig", "cp1254"):
            for a in ";,\t":
                v = f"Unvan{a}İl\r\nŞişli Gıda{a}Iğdır\r\n".encode(kod)
                self.assertEqual(aktar.oku(v), [[2, "Şişli Gıda", "Iğdır"]])

    def test_anlasilir_hatalar(self):
        for v, ileti in ((excel(["Kod", "Telefon"], [1, 2]), "Kod, Telefon"), (excel(["Unvan", "İl"]), "müşteri satırı yok"),
                         (b"\xd0\xcf\x11\xe0eski", ".xls"), (b"PKbozuk", "okunamadı"), (b"%PDF\0\0", "Yalnızca"),
                         (b"", "bulunamadı"), (b"x" * (aktar.DOSYA_SINIRI + 1), "MB")):
            with self.assertRaisesMessage(aktar.AktarimHatasi, ileti):
                aktar.oku(v)
        with mock.patch.object(aktar, "ACILMIS_SINIR", 100), self.assertRaisesMessage(aktar.AktarimHatasi, "çok büyük"):
            aktar.oku(excel(["Unvan"], ["a"]))
        with mock.patch.object(aktar, "SATIR_SINIRI", 1), self.assertRaisesMessage(aktar.AktarimHatasi, "en çok 1 satır"):
            aktar.oku(excel(["Unvan", "İl"], ["a", ""], ["b", ""]))

    def test_sablon_geri_okunur(self):
        k = load_workbook(io.BytesIO(aktar.sablon()))
        k.worksheets[0].append(["Deneme", "Iğdır"])
        b = io.BytesIO()
        k.save(b)
        self.assertEqual(aktar.oku(b.getvalue()), [[2, "Deneme", "Iğdır"]])


class AktarTest(Temel):
    def yukle(self, c, *satirlar):
        return c.post("/musteri-aktar/", {"dosya": SimpleUploadedFile("liste.xlsx", excel(["Müşteri adı", "İl"], *satirlar))})

    def il(self, ad):
        return Musteri.objects.get(ad=ad).il

    def test_onizle_onayla(self):
        Musteri.objects.filter(pk=self.sahin.pk).update(il=6)
        c = self.giris(self.ortak)
        y = self.yukle(c, ["ŞAHİN İNŞAAT A.Ş.", "İstanbul"], ["Ilgaz Isıtma Ltd.", "Bursa"], ["<b>Yeni</b>", "İzmir"],
                       ["<B>YENİ</B>", "İzmir"], ["Uzak GmbH", "Berlin"], [None, "Adana"], ["#REF!", "Adana"])
        self.assertEqual(Musteri.objects.count(), 2)  # önizleme yazmaz
        s = c.get(y.url)
        self.assertContains(s, "&lt;b&gt;Yeni&lt;/b&gt;")
        self.assertContains(s, "Ankara → İstanbul")
        self.assertContains(s, "Berlin")
        self.assertRedirects(c.post(y.url), "/")
        self.assertEqual(Musteri.objects.count(), 4)
        self.assertEqual((self.il("Şahin İnşaat A.Ş."), self.il("ILGAZ Isıtma Ltd."), self.il("<b>Yeni</b>"),
                          self.il("Uzak GmbH")), (6, 16, 35, None))
        d = Denetim.objects.get(eylem="MUSTERI_AKTARMA").ayrinti
        self.assertEqual((d["yeni"], d["il_eklenen"], d["il_degisen"], d["atlanan"]), (2, 1, 0, 3))
        self.assertEqual(c.post(y.url).status_code, 404)  # ikinci onay işlenmez
        self.assertFalse(MusteriAktarim.objects.exists())

    def test_farkli_il_yalnizca_istenirse_degisir(self):
        Musteri.objects.filter(pk=self.sahin.pk).update(il=6)
        c = self.giris(self.ortak)
        y = self.yukle(c, ["Şahin İnşaat A.Ş.", 34], ["ILGAZ Isıtma Ltd.", ""])
        c.post(y.url, {"ili_degistir": "on"})
        self.assertEqual((self.il("Şahin İnşaat A.Ş."), self.il("ILGAZ Isıtma Ltd.")), (34, None))

    def test_engelli_musteri_degismez_ve_belirtilmez(self):
        Yetki.objects.create(kullanici=self.ortak, musteri=self.sahin, tur=Yetki.ENGEL)
        c = self.giris(self.ortak)
        y = self.yukle(c, ["Şahin İnşaat A.Ş.", "İstanbul"])
        self.assertNotContains(c.get(y.url), "Şahin")
        c.post(y.url, {"ili_degistir": "on"})
        self.assertIsNone(self.il("Şahin İnşaat A.Ş."))

    def test_vazgec_ve_eski_listeler(self):
        c = self.giris(self.ortak)
        y = self.yukle(c, ["Yeni", ""])
        c.post(y.url, {"vazgec": "1"})
        self.assertEqual((Musteri.objects.count(), MusteriAktarim.objects.count()), (2, 0))
        eski = MusteriAktarim.objects.create(yukleyen=self.can, ad="x", sha256="", satirlar=[])
        MusteriAktarim.objects.filter(pk=eski.pk).update(zaman=timezone.now() - timedelta(days=2))
        self.yukle(c, ["Yeni", ""])
        self.assertFalse(MusteriAktarim.objects.filter(pk=eski.pk).exists())

    def test_yalnizca_mudur(self):
        y = self.yukle(self.giris(self.ortak), ["Yeni", ""])
        for k in (self.ayse, self.stajyer, self.muhasebe, self.sistem, self.denetci):
            c = self.giris(k)
            for yol in ("/musteri-aktar/", "/musteri-aktar/sablon/", y.url):
                self.assertEqual(c.get(yol).status_code, 403)
            self.assertEqual(c.post(y.url).status_code, 403)
        self.assertEqual(Musteri.objects.count(), 2)

    def test_bozuk_dosya_hata_gosterir(self):
        y = self.giris(self.ortak).post("/musteri-aktar/", {"dosya": SimpleUploadedFile("a.xlsx", b"PK bozuk")})
        self.assertContains(y, "Excel dosyası okunamadı")
