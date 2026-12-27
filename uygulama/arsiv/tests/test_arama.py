from datetime import date

from django.test import SimpleTestCase

from arsiv import arama
from arsiv.metin import oner, sadelestir

from .ortak import Temel


class AramaTest(Temel):
    def setUp(self):
        self.f = self.belge(self.d1, "Hukuki danışmanlık hizmet bedeli", "IŞIK apartmanı ikinci sayfa",
                            tur=self.fatura, tarih=date(2022, 3, 14), baslik="Fatura 341")
        self.s = self.belge(self.d2, "Kira sözleşmesinin feshi hakkında 2022/145 E. sayılı dava",
                            tur=self.sozlesme, tarih=date(2021, 11, 3), baslik="Kira")

    def bul(self, q, **k):
        return [b.baslik for b in arama.ara(self.ortak, q, **k)]

    def test_turkce(self):
        for q in ("danışmanlık", "DANIŞMANLIK", "danismanlik", "danışman", "ışık", "IŞIK", "isik"):
            self.assertEqual(self.bul(q), ["Fatura 341"], q)
        for q in ("sözleşme", "sozlesme", "SÖZLEŞME", "sözleşmeler", "feshi", '"kira sözleşmesinin"'):
            self.assertEqual(self.bul(q), ["Kira"], q)
        self.assertEqual(self.bul("ılgaz"), ["Kira"])
        self.assertEqual(self.bul('"sözleşmesinin kira"'), [])

    def test_kelimeler_farkli_sayfada_ve_metada_olabilir(self):
        self.assertEqual(self.bul("danışmanlık apartman şahin"), ["Fatura 341"])
        self.assertEqual(self.bul("danışmanlık ılgaz"), [])

    def test_numara(self):
        # Künyesinde geçen (d1'in esas no'su) önce, metninde geçen sonra gelir.
        self.assertEqual(self.bul("2022/145"), ["Fatura 341", "Kira"])
        self.assertEqual(self.bul("2022 / 145"), ["Fatura 341", "Kira"])
        self.assertEqual(self.bul("2022/14567"), [])
        self.assertEqual(self.bul("14.03.2022"), ["Fatura 341"])

    def test_ozel_karakterler_hata_vermez(self):
        for q in ("'", "a'b & | ! :*", "<->", '"', "%_\\", "x" * 300, "ve", "()", "\x00"):
            self.bul(q)

    def test_filtreler(self):
        self.assertEqual(self.bul("", yil=2022), ["Fatura 341"])
        self.assertEqual(self.bul("", tur=self.sozlesme), ["Kira"])
        self.assertEqual(self.bul("", ilk=date(2021, 1, 1), son=date(2021, 12, 31)), ["Kira"])
        self.assertEqual(self.bul("", esas_no="2022 / 145"), ["Fatura 341"])

    def test_filtre_cikarma_ve_sayfa(self):
        self.assertEqual(arama.filtre_cikar('2022 şahin FATURA "2021 kira"'),
                         ({"yil": 2022, "tur": self.fatura}, 'şahin "2021 kira"'))
        y = self.giris(self.ortak).get("/ara/", {"q": "2022 Şahin fatura"})
        self.assertContains(y, "1 sonuç")
        self.assertContains(y, "Filtre olarak anlaşıldı")
        self.assertEqual(self.giris(self.ortak).get("/ara/", {"yil": "abc", "q": "kira"}).status_code, 200)

    def test_alinti(self):
        self.belge(self.d1, "<script>zararlı</script> metin", baslik="X")
        no, html = arama.alinti(self.f, "ışık")
        self.assertEqual(no, 2)
        self.assertIn("<mark>IŞIK</mark>", html)
        y = self.giris(self.ortak).get("/ara/", {"q": "zararlı"})
        self.assertNotContains(y, "<script>zararlı")

    def test_musteri_adi_degisince_arama_guncellenir(self):
        self.sahin.ad = "Doruk Yapı"
        self.sahin.save()
        self.assertEqual(self.bul("doruk"), ["Fatura 341"])
        self.assertEqual(self.bul("şahin"), [])


class OneriTest(SimpleTestCase):
    TURLER = [(1, "Fatura"), (2, "Sözleşme"), (3, "İhtarname")]

    def test_oneri(self):
        self.assertEqual(oner("İHTARNAME\n3 Kasım 2021 kira sözleşmesi ESAS NO: 2022/145", self.TURLER),
                         {"tarih": "2021-11-03", "tur": 3, "esas_no": "2022/145"})
        self.assertEqual(oner("99.99.2022 ve 14.03.2022, 2020/7 E.", self.TURLER),
                         {"tarih": "2022-03-14", "esas_no": "2020/7"})
        self.assertEqual(oner("", self.TURLER), {})

    def test_basligi_tur_adindan_farkli_belgeler(self):
        turler = [*self.TURLER, (4, "Dava dilekçesi"), (5, "Mahkeme kararı")]
        for metin, tur in (("TİCARET MAHKEMESİ\nSAYIN HÂKİMLİĞİNE\nkira sözleşmesi ve fatura", 4),
                           ("KONU: alacak talepli dava\ndilekçesi, kira sözleşmesi", 4),
                           ("MAHKEMESİ\nGEREKÇELİ KARAR\nkira sözleşmesinin varlığı", 5)):
            self.assertEqual(oner(metin, turler)["tur"], tur)

    def test_sadelestirme_uzunlugu_korur(self):
        s = "İIıiŞĞÜÖÇâ"
        self.assertEqual(sadelestir(s), "iiiisguoca")
