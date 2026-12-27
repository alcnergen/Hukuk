from arsiv.models import Akis, AkisSablonu, Denetim, Dosya, SablonAdimi, Yetki

from .ortak import Temel


class AkisTest(Temel):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.sablon = AkisSablonu.objects.get(ad="Alacak takibi")
        cls.yol = f"/musteri/{cls.sahin.pk}/"

    def baslat(self, k, dosya=None):
        return self.giris(k).post(self.yol + "akis/", {"sablon": self.sablon.pk, "akis_dosya": dosya.pk if dosya else ""})

    def islem(self, k, islem, sira=""):
        return self.giris(k).post(f"/akis/{Akis.objects.get().pk}/", {"islem": islem, "sira": sira}, follow=True)

    def biten(self):
        return list(Akis.objects.get().adimlar.filter(bitti__isnull=False).values_list("sira", flat=True))

    def test_baslat_ilerlet_geri_al(self):
        self.belge(self.d1, "x", tur=self.fatura, baslik="Mart faturası")
        self.belge(self.d2, "y", tur=self.fatura, baslik="Başka müşterinin faturası")
        self.assertRedirects(self.baslat(self.ayse, self.d1), self.yol)
        y = self.islem(self.ayse, "tamamla", 1)
        self.assertContains(y, "Mart faturası")
        self.assertNotContains(y, "Başka müşterinin")
        self.assertContains(y, "“Fatura” tamamlandı")
        self.assertContains(self.islem(self.ayse, "tamamla", 1), "Akış bu sırada değişmiş")  # çift tıklama
        self.islem(self.ayse, "tamamla", 4)  # adım atlanamaz
        self.assertEqual(self.biten(), [1])
        self.assertContains(self.islem(self.ayse, "kaldir"), "kaldırılamaz")
        self.islem(self.ayse, "geri", 1)
        self.assertEqual(self.biten(), [])
        self.assertEqual(Denetim.objects.filter(eylem__startswith="AKIS_").count(), 3)
        self.islem(self.ayse, "kaldir")
        self.assertFalse(Akis.objects.exists())

    def test_sonuna_kadar(self):
        self.baslat(self.ayse)
        self.assertTrue(Akis.objects.get().dosya.genel)
        for n in range(1, 7):
            y = self.islem(self.ayse, "tamamla", n)
        self.assertContains(y, "Akış tamamlandı")

    def test_sablon_degisikligi_yuruyen_akisi_bozmaz(self):
        self.baslat(self.ayse, self.d1)
        SablonAdimi.objects.filter(sablon=self.sablon, sira__gt=2).delete()
        self.assertEqual(Akis.objects.get().adimlar.count(), 6)

    def test_yetki(self):
        self.baslat(self.ayse, self.d1)
        pk = Akis.objects.get().pk
        for k in (self.can, self.stajyer):
            self.assertEqual(self.giris(k).post(f"/akis/{pk}/", {"islem": "tamamla", "sira": 1}).status_code, 404)
            self.assertEqual(self.baslat(k).status_code, 404)
        for k in (self.muhasebe, self.sistem, self.denetci):
            self.assertEqual(self.giris(k).post(f"/akis/{pk}/", {"islem": "tamamla", "sira": 1}).status_code, 403)
        self.assertEqual(self.giris(self.ayse).get(f"/akis/{pk}/").status_code, 405)
        self.baslat(self.ayse, self.d2)  # başka müşterinin dosyası
        self.assertEqual(Akis.objects.count(), 1)
        self.belge(self.d1, "x", tur=self.fatura)
        self.assertNotContains(self.giris(self.muhasebe).get(self.yol), "Alacak takibi")
        # Müşteriyi başka dosyasıyla gören kişi, göremediği dosyanın akışını da görmez.
        d3 = Dosya.objects.create(no="2024-1", musteri=self.sahin, sorumlu=self.can)
        self.assertNotContains(self.giris(self.can).get(self.yol), "aria-current")
        Yetki.objects.create(kullanici=self.can, dosya=self.d1)
        self.assertContains(self.giris(self.can).get(self.yol), "aria-current")
        self.assertEqual(d3.akislar.count(), 0)

    def test_sablon_yonetimi_yalnizca_mudur(self):
        yol = f"/yonetim/arsiv/akissablonu/{self.sablon.pk}/change/"
        self.assertContains(self.giris(self.ortak).get(yol), "Tahsilat")
        self.assertEqual(self.giris(self.sistem).get(yol).status_code, 403)
