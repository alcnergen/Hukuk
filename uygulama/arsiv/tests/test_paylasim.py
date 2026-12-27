import urllib.error
from datetime import timedelta
from unittest import mock

from django.test import override_settings
from django.utils import timezone

from arsiv import paylasim
from arsiv.models import (AkisSablonu, Belge, BelgeTuru, Denetim, Dosya, Paylasim, PortalDurumu, PortalErisimi,
                          PortalHesabi, Yetki)

from .ortak import Temel


@override_settings(PORTAL_ADRES="https://portal.ornek", PORTAL_ANAHTAR="x" * 40)
class PaylasimTest(Temel):
    def setUp(self):
        self.gun = timezone.localdate()
        self.d3 = Dosya.objects.create(no="2024-001", musteri=self.sahin, sorumlu=self.ayse)  # davasız
        self.f = self.belge(self.d3, "a", tur=self.fatura, baslik="Mart faturası")
        self.f_iki = self.belge(self.d3, "b", tur=self.fatura, baslik="Nisan faturası")
        self.davali = self.belge(self.d1, "c", tur=self.fatura, baslik="Davalı fatura")
        self.karar = self.belge(self.d3, "d", tur=BelgeTuru.objects.get(ad="Mahkeme kararı"), baslik="Karar")
        self.onaysiz = self.belge(self.d3, "e", tur=self.fatura, baslik="Onaysız", onayli=False)
        self.baska = self.belge(self.d2, "f", tur=self.fatura, baslik="Başka müşteri")
        self.yol = f"/musteri/{self.sahin.pk}/portal/"
        self.c = self.giris(self.ortak)
        self.gonderilen, self.yuklenen, self.kayitlar = [], [], []

    def sec(self, *belgeler, satir=None, c=None, islem="belge", **ek):
        satir = belgeler if satir is None else satir
        return (c or self.c).post(self.yol, {"islem": islem, "satir": [b.pk for b in satir],
                                             "goster": [b.pk for b in belgeler], **ek}, follow=True)

    def hesap(self, eposta="ali@ornek.com"):
        self.c.post(self.yol, {"islem": "hesap_ekle", "ad": "Ali Örnek", "eposta": eposta})
        return PortalHesabi.objects.get(eposta=eposta.lower())

    def esitle(self, hata=None):
        def json_gonder(yol, d):
            if hata:
                raise hata
            if "alinan" in d:
                self.kayitlar = [k for k in self.kayitlar if k["id"] not in d["alinan"]]
                return {"kayitlar": self.kayitlar}
            self.gonderilen.append(d)
            return {"eksik": [b["id"] for b in d["belgeler"]]}

        def iste(yol, veri, ozet, uzunluk, tur):
            self.yuklenen.append(veri.read())
        with mock.patch.object(paylasim, "_json_gonder", json_gonder), mock.patch.object(paylasim, "_iste", iste):
            return paylasim.esitle()

    def basliklar(self):
        return [b["baslik"] for b in self.gonderilen[-1]["belgeler"]]

    def test_varsayilan_hicbir_sey_gitmez(self):
        self.esitle()
        self.assertEqual(self.gonderilen, [])
        self.hesap()
        self.esitle()
        self.assertEqual((self.gonderilen[0]["belgeler"], self.gonderilen[0]["akislar"]), ([], []))

    def test_yalnizca_secilen_gider(self):
        self.hesap()
        self.sec(self.f, satir=[self.f, self.f_iki], indir=[self.f.pk])
        self.assertEqual(self.esitle(), 1)
        self.assertEqual(self.basliklar(), ["Mart faturası"])
        b = self.gonderilen[0]["belgeler"][0]
        self.assertTrue(b["indirilebilir"])
        self.assertEqual(b["bitis"], (self.gun + timedelta(days=30)).isoformat())
        self.assertNotIn(str(self.f.pk), str(self.gonderilen))  # iç kimlik dışarı çıkmaz
        self.assertEqual(self.yuklenen, [self.f.aranabilir.open("rb").read()])
        self.assertEqual(self.esitle(), 0)  # değişiklik yoksa yeniden gönderilmez
        self.sec(satir=[self.f])
        self.esitle()
        self.assertEqual(self.basliklar(), [])
        self.assertEqual(set(Denetim.objects.filter(nesne=str(self.f.pk)).values_list("eylem", flat=True)),
                         {"PORTAL_PAYLASIM", "PORTAL_PAYLASIM_KALDIRMA"})

    def test_kapali_belgeler_ekranda_yok_ve_zorla_secilemez(self):
        yasak = [self.davali, self.karar, self.onaysiz, self.baska]
        y = self.c.get(self.yol)
        for b in yasak:
            self.assertNotContains(y, b.baslik)
        self.sec(*yasak)
        self.assertFalse(Paylasim.objects.exists())

    def test_dava_acilinca_paylasim_kalkar_ve_geri_gelmez(self):
        self.hesap()
        self.sec(self.f)
        Dosya.objects.filter(pk=self.d3.pk).update(esas_no="2026/5")
        self.assertEqual(paylasim.durum(self.sahin)["belgeler"], [])
        self.esitle()
        self.assertEqual(self.basliklar(), [])
        Dosya.objects.filter(pk=self.d3.pk).update(esas_no="")
        self.esitle()
        self.assertEqual(self.basliklar(), [])
        self.assertTrue(Denetim.objects.filter(eylem="PORTAL_PAYLASIM_BITTI").exists())

    def test_belge_baska_musteriye_tasininca_kalkar(self):
        self.hesap()
        self.sec(self.f)
        d = Dosya.objects.create(no="2024-002", musteri=self.ilgaz, sorumlu=self.can)
        Belge.objects.filter(pk=self.f.pk).update(dosya=d)
        self.assertEqual(paylasim.durum(self.sahin)["belgeler"], [])
        self.esitle()
        self.assertEqual((self.basliklar(), Paylasim.objects.count()), ([], 0))

    def test_sure(self):
        self.assertContains(self.sec(self.f, **{f"bitis_{self.f.pk}": "2020-01-01"}), "geçmiş bir tarih")
        self.assertFalse(Paylasim.objects.exists())
        self.sec(self.f)
        Paylasim.objects.update(bitis=self.gun - timedelta(days=1))
        self.assertEqual(paylasim.durum(self.sahin)["belgeler"], [])
        paylasim.temizle()
        self.assertFalse(Paylasim.objects.exists())

    def test_akis(self):
        from arsiv.akis import baslat, ilerlet
        s = AkisSablonu.objects.get(ad="Müşteri denetimi")
        a, davali = baslat(s, self.d3, self.ortak), baslat(s, self.d1, self.ortak)
        ilerlet(a, 1, self.ortak)
        self.sec(a, davali, islem="akis")
        akislar = paylasim.durum(self.sahin)["akislar"]
        self.assertEqual([[d["durum"] for d in x["adimlar"]] for x in akislar],
                         [["bitti", "sirada", "bekliyor", "bekliyor", "bekliyor"]])
        self.assertNotIn("ortak", str(akislar))
        self.assertContains(self.c.get(self.yol + "onizleme/"), "Denetim planı")

    def test_hesap_acma_yenileme_kapatma(self):
        self.sec(self.f)
        h = self.hesap("Ali@Ornek.com")
        y = self.c.get(self.yol)
        self.assertContains(y, "https://portal.ornek/davet/")
        self.assertNotContains(self.c.get(self.yol), "/davet/")  # yalnızca bir kez görünür
        self.assertNotIn(h.davet, y.content.decode())
        self.c.post(self.yol, {"islem": "hesap_ekle", "ad": "x", "eposta": "ali@ornek.com"})
        self.assertEqual(PortalHesabi.objects.count(), 1)
        self.esitle()
        self.c.post(self.yol, {"islem": "hesap_yenile", "hesap": h.pk})
        self.esitle()
        self.assertNotEqual(*[g["hesaplar"][0]["davet"] for g in self.gonderilen])
        self.c.post(self.yol, {"islem": "hesap_kapat", "hesap": h.pk})
        self.esitle()
        self.assertEqual((self.gonderilen[-1]["hesaplar"], self.basliklar()), ([], []))
        self.assertEqual(self.c.post(self.yol, {"islem": "hesap_kapat", "hesap": "bozuk"}).status_code, 404)
        self.assertEqual(self.c.post(f"/musteri/{self.ilgaz.pk}/portal/",
                                     {"islem": "hesap_yenile", "hesap": h.pk}).status_code, 404)

    def test_yalnizca_mudur_ve_engel(self):
        for k in (self.ayse, self.stajyer, self.muhasebe, self.sistem, self.denetci):
            self.assertEqual(self.giris(k).get(self.yol).status_code, 403)
            self.assertEqual(self.sec(self.f, c=self.giris(k)).status_code, 403)
            self.assertEqual(self.giris(k).get(self.yol + "onizleme/").status_code, 403)
        Yetki.objects.create(kullanici=self.ortak, dosya=self.d3, tur=Yetki.ENGEL)
        self.sec(self.f)
        self.assertFalse(Paylasim.objects.exists())

    def test_portal_kapaliyken_hata_gorunur_ve_sonra_duzelir(self):
        self.hesap()
        self.sec(self.f)
        with self.assertLogs("arsiv.portal", "ERROR"), self.assertRaises(urllib.error.URLError):
            self.esitle(urllib.error.URLError("yok"))
        self.assertContains(self.c.get(self.yol), "Portala ulaşılamadı")
        self.assertEqual(self.esitle(), 1)
        self.assertEqual(PortalDurumu.objects.get().hata, "")
        self.assertContains(self.c.get(self.yol), "Portal güncel")
        self.sec(satir=[self.f])
        self.assertContains(self.c.get(self.yol), "portala gönderiliyor")

    def test_portal_kayitlari_denetim_izine_bir_kez_yazilir(self):
        self.hesap()
        self.kayitlar = [{"id": "6f1b0c1e-0000-4000-8000-000000000001", "zaman": "2026-03-12T10:00:00+03:00",
                          "eylem": "GORUNTULEME", "eposta": "ali@ornek.com", "musteri": self.sahin.pk,
                          "nesne": "<b>Mart</b>", "ip": "1.2.3.4"}]
        self.esitle()
        self.esitle()
        self.assertEqual((PortalErisimi.objects.count(), self.kayitlar), (1, []))
        self.assertEqual(Denetim.objects.get(eylem="PORTAL_GORUNTULEME").kullanici, "ali@ornek.com")
        self.assertContains(self.c.get(self.yol), "&lt;b&gt;Mart&lt;/b&gt;")

    @override_settings(PORTAL_ADRES="")
    def test_adres_yoksa_dis_baglanti_kurulmaz(self):
        self.hesap()
        with mock.patch("urllib.request.build_opener") as ag:
            self.assertEqual(paylasim.esitle(), 0)
        ag.assert_not_called()
        self.assertContains(self.c.get(self.yol), "henüz bağlanmadı")
