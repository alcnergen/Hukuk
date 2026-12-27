import re

from django.core.management import CommandError, call_command
from django.db import DatabaseError, connection, transaction
from django.test import Client
from django.urls import reverse
from django_otp.oath import totp
from django_otp.plugins.otp_totp.models import TOTPDevice

from arsiv import denetim
from arsiv.models import Belge, Denetim, Dosya, Kullanici, Rol, Yetki

from .ortak import Temel


class YetkiTest(Temel):
    def setUp(self):
        self.f1 = self.belge(self.d1, "gizlikelime bir", tur=self.fatura, baslik="F1")
        self.s1 = self.belge(self.d1, "gizlikelime iki", tur=self.sozlesme, baslik="S1")
        self.f2 = self.belge(self.d2, "gizlikelime üç", tur=self.fatura, baslik="F2")

    def gorur(self, k):
        return set(Belge.objects.gorunur(k).values_list("baslik", flat=True))

    def test_roller(self):
        self.assertEqual(self.gorur(self.ortak), {"F1", "S1", "F2"})
        self.assertEqual(self.gorur(self.ayse), {"F1", "S1"})
        self.assertEqual(self.gorur(self.can), {"F2"})
        self.assertEqual(self.gorur(self.muhasebe), {"F1", "F2"})
        for k in (self.stajyer, self.sistem, self.denetci):
            self.assertEqual(self.gorur(k), set())

    def test_superuser_bayragi_erisim_vermez(self):
        self.sistem.is_superuser = self.sistem.is_staff = True
        self.assertEqual(self.gorur(self.sistem), set())

    def test_izin_dosya_ve_musteri(self):
        Yetki.objects.create(kullanici=self.stajyer, dosya=self.d1)
        self.assertEqual(self.gorur(self.stajyer), {"F1", "S1"})
        Yetki.objects.create(kullanici=self.stajyer, musteri=self.ilgaz)
        self.assertEqual(self.gorur(self.stajyer), {"F1", "S1", "F2"})

    def test_engel_herkesi_baglar(self):
        for k in (self.ortak, self.ayse, self.muhasebe):
            Yetki.objects.create(kullanici=k, musteri=self.sahin, tur=Yetki.ENGEL)
            Yetki.objects.create(kullanici=k, dosya=self.d1)  # izin engeli kaldırmaz
            self.assertFalse(self.gorur(k) & {"F1", "S1"}, k)

    def test_pasif_kullanici(self):
        self.ortak.is_active = False
        self.assertEqual(self.gorur(self.ortak), set())

    def test_arama_yetkisiz_belgeyi_sezdirmez(self):
        y = self.giris(self.can).get("/ara/", {"q": "gizlikelime"})
        self.assertContains(y, "1 sonuç")
        self.assertNotContains(y, "Şahin")  # filtre listesinde de yok

    def test_tum_belge_adresleri_yetkisize_404(self):
        c = self.giris(self.can)
        for ad in ("belge", "belge_pdf", "belge_indir"):
            self.assertEqual(c.get(reverse(ad, args=[self.f1.pk])).status_code, 404, ad)
        self.assertEqual(c.post(reverse("belge", args=[self.f1.pk]), {"baslik": "x"}).status_code, 404)
        self.assertEqual(Denetim.objects.filter(eylem="ERISIM_RED").count(), 4)
        self.assertEqual(c.get("/dosya-ara/", {"q": "2022-017"}).json(), {"dosyalar": []})

    def test_belge_yetkisiz_dosyaya_tasinamaz(self):
        self.giris(self.ayse).post(reverse("belge", args=[self.f1.pk]), {
            "dosya_no": "2021-004", "tur": self.fatura.pk, "baslik": "F1"})
        self.f1.refresh_from_db()
        self.assertEqual(self.f1.dosya, self.d1)

    def test_yuklemeyen_roller(self):
        c = self.giris(self.muhasebe)
        for yol in ("/yukle/", "/kapak/", "/kontrol/", "/yuklemeler/", "/denetim/"):
            self.assertEqual(c.get(yol).status_code, 403, yol)
        self.assertEqual(c.post(reverse("belge", args=[self.f1.pk]), {"baslik": "x"}).status_code, 403)

    def test_stajyer_indirme(self):
        Yetki.objects.create(kullanici=self.stajyer, dosya=self.d1)
        c, yol = self.giris(self.stajyer), reverse("belge_indir", args=[self.f1.pk])
        self.assertEqual(c.get(yol).status_code, 403)
        Kullanici.objects.filter(pk=self.stajyer.pk).update(indirebilir=True)
        self.assertEqual(c.get(yol).status_code, 200)


class GirisTest(Temel):
    def test_tum_sayfalar_giris_ve_2fa_ister(self):
        yollar = ["/", "/ara/", "/yukle/", "/yuklemeler/", "/kontrol/", "/kapak/", "/kapak/ayrac/", "/musteri-aktar/", "/musteriler/", "/musteri/1/", "/musteri/1/portal/", "/musteri/1/portal/onizleme/", "/musteri-aktar/sablon/", "/dosya-ara/",
                  "/denetim/", "/yonetim/", "/yonetim/login/", "/yonetim/arsiv/dosya/", "/2fa/yedek-kodlar/"]
        yarim = self.giris(self.ortak, dogrulanmis=False)
        for yol in yollar:
            self.assertRedirects(Client().get(yol), "/giris/", msg_prefix=yol)
            self.assertRedirects(yarim.get(yol), "/2fa/kur/", msg_prefix=yol)

    def test_ucdan_uca_giris(self):
        cihaz = TOTPDevice.objects.create(user=self.ayse, name="default")
        c = Client()
        y = c.post("/giris/", {"login_view-current_step": "auth", "auth-username": "ayse", "auth-password": "sifre"})
        self.assertContains(y, "token-otp_token")
        self.assertRedirects(c.get("/"), "/giris/", fetch_redirect_response=False)  # şifre tek başına yetmez
        kod = f"{totp(cihaz.bin_key):06d}"
        self.assertRedirects(c.post("/giris/", {"login_view-current_step": "token", "token-otp_token": kod}), "/")
        self.assertEqual(
                         Denetim.objects.filter(eylem="GIRIS", kullanici="ayse").count(), 1)

    def test_2fa_kurulum_ekrani(self):
        c = self.giris(self.ayse, dogrulanmis=False)
        self.assertEqual(c.get("/2fa/kur/").status_code, 200)
        y = c.post("/2fa/kur/", {"setup_view-current_step": "welcome"})
        self.assertContains(y, "/2fa/qr/")
        anahtar = re.search(r"secret=([A-Z2-7]+)", y.content.decode())[1]
        import base64
        kod = f"{totp(base64.b32decode(anahtar + '=' * (-len(anahtar) % 8))):06d}"
        y = c.post("/2fa/kur/", {"setup_view-current_step": "generator", "generator-token": kod}, follow=True)
        self.assertContains(y, "Yedek kod al")
        self.assertEqual(c.get("/").status_code, 200)

    def test_cok_hatali_sifre_kilitler(self):
        def dene(sifre):
            return Client().post("/giris/", {"login_view-current_step": "auth", "auth-username": "ayse",
                                             "auth-password": sifre})
        TOTPDevice.objects.create(user=self.ayse, name="default")
        for _ in range(10):
            dene("yanlis")
        self.assertNotContains(dene("sifre"), "token-otp_token")
        self.assertTrue(Denetim.objects.filter(eylem="GIRIS_KILITLI").exists())


class DenetimTest(Temel):
    def sql(self, s):
        with transaction.atomic(), connection.cursor() as c:
            c.execute(s)

    def test_islemler_kaydedilir(self):
        b = self.belge(self.d1, "metin", tur=self.fatura)
        c = self.giris(self.ayse)
        c.get("/ara/", {"q": "metin"}, headers={"x-forwarded-for": "6.6.6.6, 10.0.0.7"})
        self.assertEqual(Denetim.objects.get(eylem="ARAMA").ip, "10.0.0.7")
        self.assertEqual(c.get(reverse("belge_pdf", args=[b.pk])).headers["X-Frame-Options"], "SAMEORIGIN")
        c.get(reverse("belge_indir", args=[b.pk]))
        for eylem in ("GORUNTULEME", "INDIRME"):
            self.assertEqual(Denetim.objects.get(eylem=eylem, nesne=str(b.pk)).kullanici, "ayse")
        y = self.giris(self.denetci).get("/denetim/", {"nesne": str(b.pk)})
        self.assertContains(y, "INDIRME")

    def test_veritabani_degisikligi_reddeder(self):
        denetim.yaz(None, "A")
        for s in ("UPDATE arsiv_denetim SET eylem='B'", "DELETE FROM arsiv_denetim", "TRUNCATE arsiv_denetim"):
            with self.assertRaises(DatabaseError):
                self.sql(s)

    def test_zincir_kurcalamayi_yakalar(self):
        for i in range(4):
            denetim.yaz(None, "A", str(i), ayrinti_no=i, ad="şğı")
        sayi, son, bozuk = denetim.dogrula()
        self.assertEqual((sayi, bozuk), (4, None))
        capa, ilk = f"{son.id}:{son.ozet}", Denetim.objects.order_by("id")[1].id
        self.sql("ALTER TABLE arsiv_denetim DISABLE TRIGGER USER")
        self.sql(f"DELETE FROM arsiv_denetim WHERE id={son.id}")  # sondan silme zinciri bozmaz...
        self.assertIsNone(denetim.dogrula()[2])
        with self.assertRaises(CommandError):  # ...ama dışarıda saklanan özet yakalar
            call_command("denetim_dogrula", onceki=capa)
        self.sql(f"UPDATE arsiv_denetim SET nesne='9' WHERE id={ilk}")
        self.assertEqual(denetim.dogrula()[2], ilk)


class PanelTest(Temel):
    def test_sistem_yoneticisi_sinirlari(self):
        c = self.giris(self.sistem)
        self.assertEqual(c.get("/yonetim/arsiv/kullanici/").status_code, 200)
        for yol in ("dosya", "musteri", "yetki"):
            self.assertEqual(c.get(f"/yonetim/arsiv/{yol}/").status_code, 403, yol)
        self.assertEqual(c.post(f"/yonetim/arsiv/kullanici/{self.ortak.pk}/password/", {}).status_code, 403)
        c.post(f"/yonetim/arsiv/kullanici/{self.stajyer.pk}/change/",
               {"username": "stajyer", "rol": Rol.ORTAK, "is_active": "on"})
        self.stajyer.refresh_from_db()
        self.assertEqual(self.stajyer.rol, Rol.PERSONEL)

    def test_diger_roller_giremez(self):
        for k in (self.ayse, self.denetci, self.muhasebe):
            self.assertNotEqual(self.giris(k).get("/yonetim/arsiv/dosya/").status_code, 200)

    def test_ortak_yetki_verir_ama_kendine_degil(self):
        c = self.giris(self.ortak)
        for k, beklenen in ((self.can, 1), (self.ortak, 0)):
            c.post("/yonetim/arsiv/yetki/add/", {"kullanici": k.pk, "tur": "IZIN", "dosya": self.d1.pk})
            self.assertEqual(Yetki.objects.filter(kullanici=k).count(), beklenen)
        self.assertTrue(Denetim.objects.filter(eylem="YONETIM_EKLEME").exists())
        engel = Yetki.objects.create(kullanici=self.ortak, dosya=self.d1, tur=Yetki.ENGEL)
        c.post(f"/yonetim/arsiv/yetki/{engel.pk}/delete/", {"post": "yes"})
        self.assertTrue(Yetki.objects.filter(pk=engel.pk).exists())
        self.assertNotContains(c.get("/yonetim/arsiv/dosya/"), "2022-017")

    def test_kullanici_ve_dosya_ekleme(self):
        c = self.giris(self.ortak)
        c.post("/yonetim/arsiv/kullanici/add/", {"username": "yeni", "usable_password": "true",
                                                  "password1": "uzun-Bir-parola-9", "password2": "uzun-Bir-parola-9"})
        self.assertEqual(Kullanici.objects.get(username="yeni").rol, Rol.PERSONEL)
        c.post("/yonetim/arsiv/dosya/add/", {"no": "9", "musteri": self.sahin.pk, "sorumlu": self.ayse.pk})
        self.assertTrue(Dosya.objects.filter(no="9").exists())
