import re

from arsiv.models import Musteri, Yetki
from arsiv.ozet import _seviye, basamaklar, ozet

from .ortak import Temel


class GenelTest(Temel):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        Musteri.objects.filter(pk=cls.sahin.pk).update(il=34)
        Musteri.objects.filter(pk=cls.ilgaz.pk).update(il=6)

    def iller(self, k):
        return {i["ad"]: i["adet"] for i in ozet(k)["iller"] if i["adet"]}

    def test_sayilar_yetkiye_gore(self):
        self.assertEqual(self.iller(self.ortak), {"İstanbul": 1, "Ankara": 1})
        self.assertEqual(self.iller(self.ayse), {"İstanbul": 1})
        self.assertEqual(self.iller(self.can), {"Ankara": 1})
        self.assertEqual(self.iller(self.stajyer), {})

    def test_engel_sayiyi_da_gizler(self):
        Yetki.objects.create(kullanici=self.ortak, dosya=self.d1, tur=Yetki.ENGEL)
        self.assertEqual(self.iller(self.ortak), {"Ankara": 1})
        Yetki.objects.create(kullanici=self.ortak, musteri=self.ilgaz, tur=Yetki.ENGEL)
        self.assertEqual(self.iller(self.ortak), {})

    def test_dosyasiz_musteriyi_yalnizca_mudur_gorur(self):
        yeni = Musteri.objects.create(ad="Yeni", il=35)
        self.assertEqual(self.iller(self.ortak)["İzmir"], 1)
        self.assertNotIn("İzmir", self.iller(self.ayse))
        Yetki.objects.create(kullanici=self.ortak, musteri=yeni, tur=Yetki.ENGEL)
        self.assertNotIn("İzmir", self.iller(self.ortak))

    def test_muhasebe_yalnizca_mali_belgesi_olani_sayar(self):
        self.assertEqual(self.iller(self.muhasebe), {})
        self.belge(self.d1, "a", tur=self.fatura)
        self.belge(self.d2, "b", tur=self.sozlesme)
        o = ozet(self.muhasebe)
        self.assertEqual((self.iller(self.muhasebe), o["dosya"], o["belge"]), ({"İstanbul": 1}, "1", "1"))

    def test_ilsiz_musteri_kaybolmaz(self):
        Musteri.objects.create(ad="İlsiz")
        o = ozet(self.ortak)
        self.assertEqual((o["toplam"], o["ilsiz"], o["il_sayisi"]), ("3", "1", 2))

    def test_sayfa(self):
        y = self.giris(self.ortak).get("/")
        self.assertEqual(len(re.findall(r'<path class="il ', y.content.decode())), 81)
        self.assertContains(y, 'aria-label="İstanbul: 1 müşteri"')
        self.assertNotRegex(y.content.decode(), r'\sstyle="|<script(?! src)')  # CSP satır içi biçemi engeller
        for k in (self.sistem, self.denetci):
            y = self.giris(k).get("/")
            self.assertNotContains(y, "İstanbul")
            self.assertContains(y, "Rolünüz müşteri")

    def test_il_ve_bolge_filtresi(self):
        self.belge(self.d1, "a", baslik="istanbul-belgesi")
        self.belge(self.d2, "b", baslik="ankara-belgesi")
        c = self.giris(self.ortak)
        for sorgu, var, yok in (({"il": 34}, "istanbul", "ankara"), ({"bolge": "ic-anadolu"}, "ankara", "istanbul")):
            y = c.get("/ara/", sorgu)
            self.assertContains(y, f"{var}-belgesi")
            self.assertNotContains(y, f"{yok}-belgesi")
        self.assertNotContains(self.giris(self.can).get("/ara/", {"il": 34}), "istanbul-belgesi")

    def test_basamaklar(self):
        self.assertEqual(basamaklar(0), [])
        for n in (1, 2, 3, 7, 40, 4000):
            for s in (basamaklar(n), basamaklar(n, esit=True)):
                self.assertEqual((s[-1], _seviye(n, s), _seviye(0, s)), (n, 5, 0))
                seviyeler = [_seviye(x, s) for x in range(1, n + 1)]
                self.assertEqual(seviyeler, sorted(seviyeler))
