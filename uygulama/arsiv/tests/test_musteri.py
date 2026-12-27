from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from arsiv.models import BelgeTuru, Denetim, Dosya, Musteri, Yetki, Yukleme

from .ortak import Temel


class MusteriTest(Temel):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.tutanak = BelgeTuru.objects.get(ad="Denetim tutanağı")
        cls.yol = f"/musteri/{cls.sahin.pk}/"

    def ekle(self, k, yol=None, icerik=b"%PDF-tutanak", **ek):
        return self.giris(k).post(yol or self.yol, {"tur": self.tutanak.pk, "tarih": "2026-03-12", "dosyalar":
                                  SimpleUploadedFile("tarama.pdf", icerik), **ek})

    def test_genel_dosyaya_ve_secilen_dosyaya_eklenir(self):
        self.assertRedirects(self.ekle(self.ayse, baslik="Mart denetimi 12.03/A"), self.yol)
        y = Yukleme.objects.get()
        self.assertEqual((y.dosya.genel, y.dosya.musteri, y.dosya.sorumlu, y.tur, y.ad),
                         (True, self.sahin, self.ayse, self.tutanak, "Mart denetimi 12.03-A.pdf"))
        self.ekle(self.ayse, icerik=b"%PDF-iki", dosya=self.d1.pk)
        self.assertEqual(Yukleme.objects.latest("zaman").dosya, self.d1)
        self.ekle(self.ortak, icerik=b"%PDF-uc")
        self.assertEqual(Dosya.objects.filter(genel=True).count(), 1)
        self.assertEqual(Denetim.objects.filter(eylem="YUKLEME").count(), 3)

    def test_mudur_acarsa_sorumlu_avukat_da_gorur(self):
        self.ekle(self.ortak)
        self.assertEqual(Dosya.objects.get(genel=True).sorumlu, self.ayse)

    def test_yetkisiz_genel_dosya(self):
        Yetki.objects.create(kullanici=self.stajyer, dosya=self.d1)
        self.assertContains(self.ekle(self.stajyer), "genel dosyasına yetkiniz yok")
        self.assertFalse(Dosya.objects.filter(genel=True).exists())  # boş dosya geride kalmaz
        self.assertRedirects(self.ekle(self.stajyer, dosya=self.d1.pk), self.yol)

    def test_gorunurluk(self):
        self.belge(self.d1, "x", tur=self.tutanak, baslik="Gizli tutanak")
        self.assertContains(self.giris(self.ayse).get(self.yol), "Gizli tutanak")
        for k in (self.can, self.stajyer, self.sistem, self.denetci, self.muhasebe):
            self.assertEqual(self.giris(k).get(self.yol).status_code, 404)
            self.assertNotContains(self.giris(k).get("/musteriler/"), "Şahin")
        self.assertEqual(self.ekle(self.can).status_code, 404)
        Yetki.objects.create(kullanici=self.ortak, musteri=self.sahin, tur=Yetki.ENGEL)
        self.assertEqual(self.giris(self.ortak).get(self.yol).status_code, 404)

    def test_muhasebe_tutanak_gormez_ekleyemez(self):
        self.belge(self.d1, "f", tur=self.fatura, baslik="Mali")
        self.belge(self.d1, "x", tur=self.tutanak, baslik="Gizli tutanak")
        y = self.giris(self.muhasebe).get(self.yol)
        self.assertNotContains(y, "Gizli tutanak")
        self.assertNotContains(y, "Tutanak ekle")
        self.assertEqual(self.ekle(self.muhasebe).status_code, 403)

    def test_hatali_girdiler(self):
        yarin = (timezone.localdate() + timedelta(days=1)).isoformat()
        self.assertContains(self.ekle(self.ayse, tarih=yarin), "gelecekte olamaz")
        self.assertContains(self.ekle(self.ayse, tur=self.fatura.pk), "errorlist")
        self.assertContains(self.ekle(self.ayse, dosya=self.d2.pk), "errorlist")  # başka müşterinin dosyası
        self.assertContains(self.ekle(self.ayse, icerik=b"MZ"), "yalnızca PDF")
        self.assertFalse(Yukleme.objects.exists())

    def test_musteri_arama(self):
        Musteri.objects.filter(pk=self.ilgaz.pk).update(il=18)
        c = self.giris(self.ortak)
        for q in ("ılgaz", "ILGAZ", "Isıtma", "ISITMA"):
            self.assertContains(c.get("/musteriler/", {"q": q}), "ILGAZ", msg_prefix=q)
        for q in ("inşaat", "İNŞAAT", "şahin"):
            self.assertContains(c.get("/musteriler/", {"q": q}), "Şahin İnşaat", msg_prefix=q)
        self.assertNotContains(c.get("/musteriler/", {"il": "18"}), "Şahin")
        self.assertEqual(c.get("/musteriler/", {"il": "9999999999"}).status_code, 200)

    def test_tutanak_aramada_bulunur(self):
        self.belge(self.d1, "metin", tur=self.tutanak, baslik="Mart")
        for q in ("denetim tutanağı", "tutanak", "Şahin tutanak"):
            self.assertContains(self.giris(self.ayse).get("/ara/", {"q": q}), "1 sonuç", msg_prefix=q)
