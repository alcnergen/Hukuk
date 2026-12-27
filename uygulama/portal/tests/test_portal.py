import hashlib
import json
import tempfile
import uuid
from datetime import timedelta
from unittest import mock

from django.conf import settings
from django.test import Client, TestCase, override_settings
from django.urls import get_resolver
from django.utils import timezone
from django_otp.oath import totp
from django_otp.plugins.otp_totp.models import TOTPDevice

from portal.imza import imzala
from portal.models import Belge, Hesap, Kayit

_klasor = tempfile.TemporaryDirectory()
PDF = b"%PDF-ornek"


@override_settings(SECURE_SSL_REDIRECT=False, STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage", "OPTIONS": {"location": _klasor.name}},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}},
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class PortalTest(TestCase):
    def setUp(self):
        self.surum = 0
        self.bugun = timezone.localdate()
        self.ali = self.hesap_veri("ali@ornek.com")
        self.veli = self.hesap_veri("veli@ornek.com")
        self.b1, self.b2 = self.belge_veri("Mart faturası", True), self.belge_veri("Gizli tutanak", False)
        self.durum(1, [self.ali], [self.b1, self.b2])
        self.b3 = self.belge_veri("Diğer müşterinin belgesi", True)
        self.durum(2, [self.veli], [self.b3])

    def hesap_veri(self, eposta):
        return {"id": str(uuid.uuid4()), "ad": eposta.split("@")[0], "eposta": eposta, "anahtar": eposta,
                "davet": hashlib.sha256(eposta.encode()).hexdigest(),
                "davet_bitis": (timezone.now() + timedelta(hours=72)).isoformat()}

    def belge_veri(self, baslik, indir, icerik=PDF, gun=5):
        return {"id": str(uuid.uuid4()), "baslik": baslik, "tur": "Fatura", "tarih": None, "indirilebilir": indir,
                "bitis": (self.bugun + timedelta(days=gun)).isoformat(), "sha256": hashlib.sha256(icerik).hexdigest()}

    def imzali(self, yol, d, anahtar=None, **ek):
        ham = d if isinstance(d, bytes) else json.dumps(d).encode()
        b = imzala(anahtar or settings.PORTAL_ANAHTAR, "POST", yol, hashlib.sha256(ham).hexdigest()) | ek
        return Client().post(yol, ham, content_type="application/json", headers=b)

    def durum(self, no, hesaplar, belgeler, akislar=(), yukle=True, **ek):
        self.surum += 1
        y = self.imzali("/aktarim/durum/", {"musteri": no, "ad": f"Müşteri {no}", "surum": self.surum,
                                            "hesaplar": hesaplar, "belgeler": belgeler, "akislar": list(akislar), **ek})
        if yukle and y.status_code == 200:
            for i in y.json()["eksik"]:
                self.assertEqual(self.imzali(f"/aktarim/belge/{i}/", PDF).status_code, 204)
        return y

    def giris(self, eposta, dogrulanmis=True):
        h, c = Hesap.objects.get(eposta=eposta), Client()
        if not h.has_usable_password():
            h.set_password("sifre")
            h.save()
        c.force_login(h, "django.contrib.auth.backends.ModelBackend")
        if dogrulanmis:
            t, _ = TOTPDevice.objects.get_or_create(user=h, name="default")
            s = c.session
            s["otp_device_id"] = t.persistent_id
            s.save()
        return c

    def test_yalnizca_kendi_belgeleri(self):
        c = self.giris("ali@ornek.com")
        y = c.get("/")
        self.assertContains(y, "Mart faturası")
        self.assertNotContains(y, "Diğer müşterinin")
        self.assertEqual(y.headers["Cache-Control"], "no-store, private")
        self.assertEqual(b"".join(c.get(f"/belge/{self.b1['id']}/").streaming_content), PDF)
        for ek in ("", "indir/"):
            self.assertEqual(c.get(f"/belge/{self.b3['id']}/{ek}").status_code, 404)
        self.assertEqual(c.get(f"/belge/{self.b1['id']}/indir/").status_code, 200)
        self.assertEqual(c.get(f"/belge/{self.b2['id']}/indir/").status_code, 403)
        self.assertEqual(list(Kayit.objects.filter(eposta="ali@ornek.com").exclude(eylem="GIRIS").order_by("zaman")
                              .values_list("eylem", flat=True)), ["GORUNTULEME", "INDIRME", "INDIRME_RED"])

    def test_kaldirilan_belge_ve_dosyasi_silinir(self):
        c, dosya = self.giris("ali@ornek.com"), Belge.objects.get(pk=self.b1["id"]).dosya
        self.assertTrue(dosya.storage.exists(dosya.name))
        self.durum(1, [self.ali], [self.b2])
        self.assertEqual(c.get(f"/belge/{self.b1['id']}/").status_code, 404)
        self.assertFalse(dosya.storage.exists(dosya.name))
        self.assertTrue(Belge.objects.filter(pk=self.b3["id"]).exists())  # diğer müşteriye dokunulmaz

    def test_sure_ana_sistem_ulasamasa_da_biter(self):
        akis = {"ad": "Denetim akışı", "bitis": (self.bugun - timedelta(days=1)).isoformat(), "adimlar": []}
        self.durum(1, [self.ali], [self.b1 | {"bitis": (self.bugun - timedelta(days=1)).isoformat()}], [akis])
        c = self.giris("ali@ornek.com")
        self.assertNotContains(c.get("/"), "Mart faturası")
        self.assertNotContains(c.get("/"), "Denetim akışı")
        self.assertEqual(c.get(f"/belge/{self.b1['id']}/").status_code, 404)

    def test_hesap_kapatma_ve_sifirlama_acik_oturumu_kapatir(self):
        c = self.giris("ali@ornek.com")
        self.durum(1, [], [])
        self.assertRedirects(c.get("/"), "/giris/")
        self.durum(1, [self.ali], [self.b1])
        c = self.giris("ali@ornek.com")
        self.assertEqual(c.get("/").status_code, 200)
        self.durum(1, [self.ali | {"davet": "a" * 64}], [self.b1])
        self.assertRedirects(c.get("/"), "/giris/")
        self.assertFalse(TOTPDevice.objects.filter(user__eposta="ali@ornek.com").exists())

    def test_davetten_belgeye_uctan_uca(self):
        c, yol = Client(), "/davet/ali@ornek.com/"
        self.assertContains(c.get(yol), "Hoş geldiniz")
        self.assertContains(c.post(yol, {"new_password1": "123", "new_password2": "123"}), "errorlist")
        s = "Uzun-bir-Parola-77"
        self.assertRedirects(c.post(yol, {"new_password1": s, "new_password2": s}), "/giris/")
        self.assertEqual(c.get(yol).status_code, 404)  # ikinci kez kullanılamaz
        self.durum(1, [self.ali], [self.b1, self.b2])  # aynı davetin yeniden gelmesi şifreyi bozmaz
        c.post("/giris/", {"login_view-current_step": "auth", "auth-username": " ALI@ornek.com", "auth-password": s})
        self.assertRedirects(c.get("/"), "/2fa/kur/")
        h = Hesap.objects.get(eposta="ali@ornek.com")
        t = TOTPDevice.objects.create(user=h, name="default")
        c = Client()
        c.post("/giris/", {"login_view-current_step": "auth", "auth-username": "ali@ornek.com", "auth-password": s})
        self.assertRedirects(c.get("/"), "/giris/", fetch_redirect_response=False)  # GET sihirbazı sıfırlar
        self.assertRedirects(c.post("/giris/", {"login_view-current_step": "token",
                                                "token-otp_token": f"{totp(t.bin_key):06d}"}), "/")

    def test_ayni_eposta_yeni_kimlikle_gelirse_eskisi_gecersiz_olur(self):
        c = self.giris("ali@ornek.com")
        yeni = self.hesap_veri("ali@ornek.com")
        self.assertEqual(self.durum(1, [yeni], [self.b1]).status_code, 200)
        self.assertEqual(str(Hesap.objects.get(eposta="ali@ornek.com").pk), yeni["id"])
        self.assertRedirects(c.get("/"), "/giris/")

    def test_davet_suresi(self):
        Hesap.objects.update(davet_bitis=timezone.now() - timedelta(minutes=1))
        self.assertEqual(Client().get("/davet/ali@ornek.com/").status_code, 404)

    def test_giris_ve_2fa_disinda_acik_sayfa_yok(self):
        k = uuid.uuid4()
        yollar = ["/", f"/belge/{k}/", f"/belge/{k}/indir/", "/2fa/yedek-kodlar/", "/2fa/tamam/"]
        yarim = self.giris("ali@ornek.com", dogrulanmis=False)
        for yol in yollar:
            self.assertRedirects(Client().get(yol), "/giris/", msg_prefix=yol)
            self.assertRedirects(yarim.get(yol), "/2fa/kur/", msg_prefix=yol)
        for yol in ("/yonetim/", "/ara/", "/musteriler/", "/denetim/"):
            self.assertEqual(Client().get(yol).status_code, 404, yol)
        self.assertNotIn("arsiv", settings.INSTALLED_APPS)
        self.assertEqual(len(get_resolver().url_patterns), 10)  # yeni adres eklenirse bu teste de eklensin

    def test_imzasiz_aktarim_reddedilir(self):
        d = {"musteri": 1, "ad": "x", "surum": 99, "hesaplar": [], "belgeler": [], "akislar": []}
        self.assertEqual(Client().post("/aktarim/durum/", d, content_type="application/json").status_code, 403)
        self.assertEqual(self.imzali("/aktarim/durum/", d, anahtar="y" * 40).status_code, 403)
        self.assertEqual(self.imzali("/aktarim/durum/", d, **{"X-Zaman": "1"}).status_code, 403)
        # imza başka adresten veya başka gövdeden kopyalanmış
        ham = json.dumps(d).encode()
        for yol, ozet in (("/aktarim/kayitlar/", hashlib.sha256(ham).hexdigest()), ("/aktarim/durum/", "0" * 64)):
            b = imzala(settings.PORTAL_ANAHTAR, "POST", yol, ozet)
            self.assertEqual(Client().post("/aktarim/durum/", ham, content_type="application/json",
                                           headers=b).status_code, 403)
        self.assertEqual(self.giris("ali@ornek.com").post("/aktarim/kayitlar/", "{}", content_type="application/json")
                         .status_code, 403)
        with mock.patch("portal.imza.time.time", return_value=1000):
            b = imzala(settings.PORTAL_ANAHTAR, "POST", "/aktarim/durum/", hashlib.sha256(ham).hexdigest())
        self.assertEqual(Client().post("/aktarim/durum/", ham, content_type="application/json", headers=b).status_code, 403)
        self.assertEqual(Belge.objects.count(), 3)

    def test_eski_durum_yenisini_ezemez(self):
        self.durum(1, [self.ali], [])
        self.surum = 0
        self.assertEqual(self.durum(1, [self.ali], [self.b1]).status_code, 409)
        self.assertFalse(Belge.objects.filter(musteri=1).exists())

    def test_bozuk_veya_eksik_kopya_gorunmez(self):
        b = self.belge_veri("Yeni", True, b"%PDF-yeni")
        self.durum(1, [self.ali], [b], yukle=False)
        self.assertNotContains(self.giris("ali@ornek.com").get("/"), "Yeni")
        self.assertEqual(self.imzali(f"/aktarim/belge/{b['id']}/", b"%PDF-baska").status_code, 404)
        ozet = imzala(settings.PORTAL_ANAHTAR, "POST", f"/aktarim/belge/{b['id']}/", b["sha256"])
        self.assertEqual(Client().post(f"/aktarim/belge/{b['id']}/", b"kesik", content_type="application/pdf",
                                       headers=ozet).status_code, 400)
        self.assertFalse(Belge.objects.get(pk=b["id"]).hazir)

    def test_kayitlar_onaylanana_kadar_durur(self):
        self.giris("ali@ornek.com").get(f"/belge/{self.b1['id']}/")
        ilk = self.imzali("/aktarim/kayitlar/", {"alinan": []}).json()["kayitlar"]
        self.assertIn("Mart faturası", [k["nesne"] for k in ilk])
        self.assertEqual(len(self.imzali("/aktarim/kayitlar/", {"alinan": []}).json()["kayitlar"]), len(ilk))
        self.assertEqual(self.imzali("/aktarim/kayitlar/", {"alinan": [k["id"] for k in ilk]}).json()["kayitlar"], [])

    def test_cok_hatali_sifre_kilitler(self):
        h = Hesap.objects.get(eposta="ali@ornek.com")
        h.set_password("sifre")
        h.save()
        for s in ["yanlis"] * 10 + ["sifre"]:
            y = Client().post("/giris/", {"login_view-current_step": "auth", "auth-username": "ali@ornek.com", "auth-password": s})
            self.assertEqual(y.status_code, 200)
        self.assertTrue(Kayit.objects.filter(eylem="GIRIS_KILITLI").exists())
