"""Portalın kendi veritabanı. Yalnızca ana sistemin gönderdiği kopyalar bulunur; burada karar verilmez."""
import uuid

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager
from django.db import models
from django.utils import timezone


class Musteri(models.Model):
    no = models.BigIntegerField(primary_key=True)
    ad = models.CharField(max_length=200)
    akislar = models.JSONField(default=list)
    surum = models.BigIntegerField(default=0)


class HesapYonetici(BaseUserManager):
    def get_by_natural_key(self, eposta):
        return self.get(eposta=(eposta or "").strip().lower())


class Hesap(AbstractBaseUser):
    id = models.UUIDField(primary_key=True)
    musteri = models.ForeignKey(Musteri, models.CASCADE)
    ad = models.CharField(max_length=150)
    eposta = models.EmailField("E-posta", unique=True)
    is_active = models.BooleanField(default=True)
    davet = models.CharField(max_length=64, blank=True)
    davet_bitis = models.DateTimeField(null=True)
    davet_kullanildi = models.BooleanField(default=False)
    USERNAME_FIELD = "eposta"
    objects = HesapYonetici()

    def get_full_name(self):
        return self.ad


class BelgeSorgu(models.QuerySet):
    def gorunur(self, hesap):
        return self.filter(musteri_id=hesap.musteri_id, hazir=True, bitis__gte=timezone.localdate())


class Belge(models.Model):
    id = models.UUIDField(primary_key=True)
    musteri = models.ForeignKey(Musteri, models.CASCADE)
    baslik = models.CharField(max_length=300)
    tur = models.CharField(max_length=100)
    tarih = models.DateField(null=True)
    bitis = models.DateField()
    indirilebilir = models.BooleanField(default=False)
    sha256 = models.CharField(max_length=64)
    dosya = models.FileField(max_length=200, blank=True)
    hazir = models.BooleanField(default=False)
    objects = BelgeSorgu.as_manager()

    class Meta:
        ordering = ["-tarih", "baslik"]


class Kayit(models.Model):
    """Portaldaki hareketler. Ana sistem düzenli olarak alıp kendi denetim izine yazar."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    zaman = models.DateTimeField(default=timezone.now, db_index=True)
    eylem = models.CharField(max_length=30)
    eposta = models.CharField(max_length=254, db_index=True)
    musteri_no = models.BigIntegerField(null=True)
    nesne = models.CharField(max_length=300, blank=True)
    ip = models.CharField(max_length=45)
    aktarildi = models.BooleanField(default=False)
