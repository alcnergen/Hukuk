import hashlib
import tempfile

from django.core.files.base import ContentFile
from django.test import Client, TestCase, override_settings
from django_otp.plugins.otp_totp.models import TOTPDevice

from arsiv import arama
from arsiv.models import (Belge, BelgeTuru, Dosya, Kullanici, Muvekkil, Rol, Sayfa, Yukleme)

_klasor = tempfile.TemporaryDirectory()


@override_settings(SECURE_SSL_REDIRECT=False, STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage",
                "OPTIONS": {"location": _klasor.name}},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}},
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class Temel(TestCase):
    @classmethod
    def setUpTestData(cls):
        def kisi(ad, rol):
            return Kullanici.objects.create_user(ad, password="sifre", rol=rol)
        cls.ortak, cls.ayse, cls.can = kisi("ortak", Rol.ORTAK), kisi("ayse", Rol.AVUKAT), kisi("can", Rol.AVUKAT)
        cls.stajyer, cls.muhasebe = kisi("stajyer", Rol.PERSONEL), kisi("muhasebe", Rol.MUHASEBE)
        cls.sistem, cls.denetci = kisi("sistem", Rol.SISTEM), kisi("denetci", Rol.DENETCI)
        cls.sahin = Muvekkil.objects.create(ad="Şahin İnşaat A.Ş.")
        cls.ilgaz = Muvekkil.objects.create(ad="ILGAZ Isıtma Ltd.")
        cls.d1 = Dosya.objects.create(no="2022-017", muvekkil=cls.sahin, esas_no="2022/145", sorumlu=cls.ayse)
        cls.d2 = Dosya.objects.create(no="2021-004", muvekkil=cls.ilgaz, sorumlu=cls.can)
        cls.fatura = BelgeTuru.objects.get(ad="Fatura")
        cls.sozlesme = BelgeTuru.objects.get(ad="Sözleşme")

    def belge(self, dosya, *sayfalar, tur=None, tarih=None, baslik="belge", **ek):
        icerik = f"%PDF-{baslik}{sayfalar}".encode()
        ozet = hashlib.sha256(icerik).hexdigest()
        y = Yukleme(yukleyen=self.ortak, ad=baslik, sha256=ozet, durum=Yukleme.HAZIR)
        y.icerik.save(f"{y.id}.pdf", ContentFile(icerik), save=True)
        b = Belge.objects.create(yukleme=y, dosya=dosya, tur=tur, tarih=tarih, baslik=baslik, sha256=ozet,
                                 asil=y.icerik.name, aranabilir=y.icerik.name,
                                 **{"onayli": True, "durum": Belge.HAZIR, **ek})
        for no, m in enumerate(sayfalar, 1):
            Sayfa.objects.create(belge=b, no=no, metin=m, vektor=arama.vektor(m))
        arama.meta_guncelle(Belge.objects.filter(pk=b.pk))
        return b

    def giris(self, k, dogrulanmis=True):
        c = Client()
        c.force_login(k)
        if dogrulanmis:
            cihaz, _ = TOTPDevice.objects.get_or_create(user=k, name="default")
            s = c.session
            s["otp_device_id"] = cihaz.persistent_id
            s.save()
        return c
