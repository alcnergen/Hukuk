import uuid

from django.contrib.auth.models import AbstractUser, UserManager
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVectorField
from django.db import models, transaction
from django.db.models import Q

from .iller import IL_SECENEK


class Rol(models.TextChoices):
    ORTAK = "ORTAK", "Hukuk müdürü"
    AVUKAT = "AVUKAT", "Avukat"
    PERSONEL = "PERSONEL", "Uzman / asistan"
    MUHASEBE = "MUHASEBE", "Muhasebe"
    SISTEM = "SISTEM", "Sistem yöneticisi"
    DENETCI = "DENETCI", "Denetçi"


YUKLEYEN_ROLLER = {Rol.ORTAK, Rol.AVUKAT, Rol.PERSONEL}


class KullaniciYonetici(UserManager):
    def create_superuser(self, username, email=None, password=None, **ek):
        ek.setdefault("rol", Rol.ORTAK)
        return super().create_superuser(username, email, password, **ek)


class Kullanici(AbstractUser):
    # Yetkiler yalnızca bu rolden gelir; is_superuser belge erişimi vermez.
    rol = models.CharField(max_length=10, choices=Rol, default=Rol.PERSONEL)
    indirebilir = models.BooleanField(
        "belge indirebilir", default=False,
        help_text="Yalnızca uzman/asistan için geçerlidir; diğer roller indirebilir.")
    objects = KullaniciYonetici()

    class Meta:
        verbose_name, verbose_name_plural = "kullanıcı", "kullanıcılar"

    @property
    def yukleyebilir(self):
        return self.rol in YUKLEYEN_ROLLER

    @property
    def indirme_izni(self):
        return self.rol != Rol.PERSONEL or self.indirebilir


class MusteriSorgu(models.QuerySet):
    def gorunur(self, k):
        """Sayılar da sızıntıdır: yalnızca görülebilen dosyası olan müşteriler."""
        if k.is_active and k.rol == Rol.MUHASEBE:
            return self.filter(pk__in=Dosya.objects.filter(pk__in=Belge.objects.gorunur(k).values("dosya"))
                               .values("musteri"))
        gorulen = Q(pk__in=Dosya.objects.gorunur(k).values("musteri"))
        if k.is_active and k.rol == Rol.ORTAK:  # henüz dosyası açılmamış müşteriler de
            engel = Yetki.objects.filter(kullanici=k, tur=Yetki.ENGEL, musteri__isnull=False)
            gorulen |= ~Q(pk__in=Dosya.objects.values("musteri")) & ~Q(pk__in=engel.values("musteri"))
        return self.filter(gorulen)


class Musteri(models.Model):
    ad = models.CharField(max_length=200, unique=True)
    il = models.PositiveSmallIntegerField(null=True, blank=True, choices=IL_SECENEK, db_index=True,
                                          help_text="Haritada ve il filtresinde kullanılır")
    objects = MusteriSorgu.as_manager()

    class Meta:
        ordering = ["ad"]
        verbose_name, verbose_name_plural = "müşteri", "müşteriler"

    def __str__(self):
        return self.ad

    def genel_dosya(self, k):
        """Bir davaya bağlı olmayan belgelerin dosyası; yoksa açılır. Kullanıcı göremeyecekse None."""
        with transaction.atomic():
            if not Dosya.objects.filter(musteri=self, genel=True).exists():
                son = None if k.rol == Rol.AVUKAT else Dosya.objects.gorunur(k).filter(musteri=self).order_by("-pk").first()
                Dosya.objects.get_or_create(musteri=self, genel=True, defaults={
                    "no": f"GENEL-{self.pk:05d}", "konu": "Genel müşteri evrakı", "sorumlu": son.sorumlu if son else k})
            d = Dosya.objects.gorunur(k).filter(musteri=self, genel=True).first()
            if d is None:
                transaction.set_rollback(True)
        return d


class MusteriAktarim(models.Model):
    """Onay bekleyen Excel listesi. Onaylanınca, vazgeçilince veya bir gün sonra silinir."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    yukleyen = models.ForeignKey(Kullanici, models.CASCADE)
    ad = models.CharField(max_length=255)
    sha256 = models.CharField(max_length=64)
    satirlar = models.JSONField()
    zaman = models.DateTimeField(auto_now_add=True)


class DosyaSorgu(models.QuerySet):
    def engelsiz(self, k):
        """Engel her rolü, hukuk müdürünü de bağlar."""
        engel = Yetki.objects.filter(kullanici=k, tur=Yetki.ENGEL)
        return self.exclude(
            id__in=engel.filter(dosya__isnull=False).values("dosya")
        ).exclude(musteri__in=engel.filter(musteri__isnull=False).values("musteri"))

    def gorunur(self, k):
        """Kullanıcının tüm belgeleriyle görebildiği dosyalar. Varsayılan: hiçbiri."""
        if not k.is_active:
            return self.none()
        if k.rol == Rol.ORTAK:
            return self.engelsiz(k)
        if k.rol in (Rol.AVUKAT, Rol.PERSONEL):
            izin = Yetki.objects.filter(kullanici=k, tur=Yetki.IZIN)
            return self.engelsiz(k).filter(
                Q(sorumlu=k)
                | Q(id__in=izin.filter(dosya__isnull=False).values("dosya"))
                | Q(musteri__in=izin.filter(musteri__isnull=False).values("musteri")))
        return self.none()


class Dosya(models.Model):
    no = models.CharField("dosya no", max_length=50, unique=True)
    musteri = models.ForeignKey(Musteri, models.PROTECT, verbose_name="müşteri",
                                 help_text="Müşteri yoksa tedarikçi, kurum veya ilgili birim yazılabilir.")
    konu = models.CharField(max_length=300, blank=True)
    mahkeme = models.CharField(max_length=200, blank=True)
    esas_no = models.CharField(max_length=30, blank=True)
    karar_no = models.CharField(max_length=30, blank=True)
    karsi_taraf = models.CharField("karşı taraf", max_length=200, blank=True)
    sorumlu = models.ForeignKey(Kullanici, models.PROTECT, verbose_name="sorumlu avukat")
    vekalet_bitis = models.DateField("vekâlet bitişi", null=True, blank=True)
    fiziksel_yer = models.CharField(max_length=100, blank=True, help_text="Örn. Depo A / Raf 3 / Kutu 12")
    genel = models.BooleanField(default=False, editable=False)
    objects = DosyaSorgu.as_manager()

    class Meta:
        ordering = ["no"]
        verbose_name, verbose_name_plural = "dosya", "dosyalar"
        constraints = [models.UniqueConstraint(fields=["musteri"], condition=Q(genel=True), name="tek_genel_dosya")]

    def __str__(self):
        return f"{self.no} – {self.musteri}"


class Yetki(models.Model):
    IZIN, ENGEL = "IZIN", "ENGEL"
    kullanici = models.ForeignKey(Kullanici, models.CASCADE, verbose_name="kullanıcı")
    tur = models.CharField("tür", max_length=5, choices=[(IZIN, "İzin"), (ENGEL, "Engel (gizli dosya)")],
                           default=IZIN)
    musteri = models.ForeignKey(Musteri, models.CASCADE, null=True, blank=True, verbose_name="müşteri",
                                 help_text="Müşterinin tüm dosyaları için")
    dosya = models.ForeignKey(Dosya, models.CASCADE, null=True, blank=True, help_text="Tek dosya için")

    class Meta:
        verbose_name, verbose_name_plural = "yetki", "yetkiler"
        constraints = [models.CheckConstraint(
            name="yetki_tek_hedef",
            condition=Q(musteri__isnull=True, dosya__isnull=False)
            | Q(musteri__isnull=False, dosya__isnull=True),
            violation_error_message="Müşteri veya dosyadan yalnızca birini seçin.")]

    def __str__(self):
        return f"{self.kullanici} – {self.get_tur_display()} – {self.dosya or self.musteri}"


class BelgeTuru(models.Model):
    ad = models.CharField(max_length=60, unique=True)
    mali = models.BooleanField("mali belge", default=False, help_text="Muhasebe yalnızca bunları görür")
    paylasilabilir = models.BooleanField(
        "müşteriyle paylaşılabilir", default=False,
        help_text="Kapalıysa bu türdeki belgeler müşteri portalında seçilemez, seçilmiş olanlar kaldırılır")
    tutanak = models.BooleanField(default=False, help_text="Müşteri sayfasındaki tutanaklar bölümünde listelenir")

    class Meta:
        ordering = ["ad"]
        verbose_name, verbose_name_plural = "belge türü", "belge türleri"

    def __str__(self):
        return self.ad


class AkisSablonu(models.Model):
    ad = models.CharField(max_length=100, unique=True)

    class Meta:
        ordering = ["ad"]
        verbose_name, verbose_name_plural = "iş akışı şablonu", "iş akışı şablonları"

    def __str__(self):
        return self.ad


class Adim(models.Model):
    sira = models.PositiveSmallIntegerField("sıra")
    ad = models.CharField("adım", max_length=80)
    tur = models.ForeignKey(BelgeTuru, models.PROTECT, null=True, blank=True, verbose_name="belge türü",
                            help_text="Seçilirse dosyadaki bu türden belgeler adımda gösterilir")

    class Meta:
        abstract = True

    def __str__(self):
        return f"{self.sira}. {self.ad}"


class SablonAdimi(Adim):
    sablon = models.ForeignKey(AkisSablonu, models.CASCADE, related_name="adimlar")

    class Meta:
        ordering = ["sira"]
        verbose_name, verbose_name_plural = "adım", "adımlar"
        constraints = [models.UniqueConstraint(fields=["sablon", "sira"], name="sablon_sira")]


class Akis(models.Model):
    """Şablondan kopyalanır: şablon sonradan değişse de yürüyen akış değişmez. Yetkisi dosyanınkidir."""
    dosya = models.ForeignKey(Dosya, models.PROTECT, related_name="akislar")
    ad = models.CharField(max_length=100)
    baslatan = models.ForeignKey(Kullanici, models.PROTECT)
    zaman = models.DateTimeField(auto_now_add=True)


class AkisAdimi(Adim):
    akis = models.ForeignKey(Akis, models.CASCADE, related_name="adimlar")
    bitti = models.DateTimeField(null=True)
    bitiren = models.ForeignKey(Kullanici, models.PROTECT, null=True)

    class Meta:
        ordering = ["sira"]
        constraints = [models.UniqueConstraint(fields=["akis", "sira"], name="akis_sira")]


class PortalHesabi(models.Model):
    """Müşteri çalışanının portal hesabı. Şifresi burada bulunmaz; kişi portalda kendisi belirler."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    musteri = models.ForeignKey(Musteri, models.PROTECT, related_name="portal_hesaplari")
    ad = models.CharField("ad soyad", max_length=150)
    eposta = models.EmailField("e-posta", unique=True)
    aktif = models.BooleanField(default=True)
    davet = models.CharField(max_length=64)
    davet_bitis = models.DateTimeField()

    class Meta:
        ordering = ["-aktif", "ad"]


class Paylasim(models.Model):
    """Müşterinin portalda görebileceği bir belge veya iş akışı. Kaydı yoksa müşteri görmez."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    musteri = models.ForeignKey(Musteri, models.PROTECT)
    belge = models.OneToOneField("Belge", models.PROTECT, null=True)
    akis = models.OneToOneField(Akis, models.CASCADE, null=True)
    indirilebilir = models.BooleanField(default=False)
    bitis = models.DateField()
    paylasan = models.ForeignKey(Kullanici, models.PROTECT)
    zaman = models.DateTimeField(auto_now_add=True)
    kopya = models.CharField(max_length=200, blank=True)  # sha256'sı alınan dosyanın adı
    sha256 = models.CharField(max_length=64, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(name="paylasim_tek_nesne", condition=(
            Q(belge__isnull=False, akis__isnull=True) | Q(belge__isnull=True, akis__isnull=False)))]


class PortalDurumu(models.Model):
    musteri = models.OneToOneField(Musteri, models.CASCADE, primary_key=True)
    gonderilen = models.CharField(max_length=64, blank=True)
    zaman = models.DateTimeField(null=True)
    hata = models.CharField(max_length=300, blank=True)


class PortalErisimi(models.Model):
    """Portaldan alınan müşteri hareketleri. Denetim izine de yazılır."""
    id = models.UUIDField(primary_key=True)
    musteri = models.ForeignKey(Musteri, models.CASCADE)
    zaman = models.DateTimeField()
    eposta = models.CharField(max_length=254)
    eylem = models.CharField(max_length=30)
    nesne = models.CharField(max_length=300, blank=True)
    onaylandi = models.BooleanField(default=False)

    class Meta:
        indexes = [models.Index(fields=["musteri", "-zaman"], name="portal_erisim")]

    @property
    def islem(self):
        return {"GIRIS": "Giriş", "CIKIS": "Çıkış", "GORUNTULEME": "Görüntüledi", "INDIRME": "İndirdi",
                "INDIRME_RED": "İndirme reddedildi", "SIFRE_BELIRLEME": "Şifre belirledi"}.get(self.eylem, self.eylem)


class Kapak(models.Model):
    """Taramadan önce dosyanın önüne konan karekodlu sayfa."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    dosya = models.ForeignKey(Dosya, models.PROTECT)
    tur = models.ForeignKey(BelgeTuru, models.PROTECT, null=True, blank=True)
    olusturan = models.ForeignKey(Kullanici, models.PROTECT)
    zaman = models.DateTimeField(auto_now_add=True)


class Is(models.Model):
    """Arka plan işçisinin sırayla aldığı kayıt."""
    BEKLIYOR, ISLENIYOR, HAZIR, HATA = "BEKLIYOR", "ISLENIYOR", "HAZIR", "HATA"
    durum = models.CharField(max_length=10, default=BEKLIYOR, choices=[
        (BEKLIYOR, "Sırada"), (ISLENIYOR, "İşleniyor"), (HAZIR, "Hazır"), (HATA, "Hata")])
    hata = models.CharField(max_length=300, blank=True)
    deneme = models.PositiveSmallIntegerField(default=0)
    alindi = models.DateTimeField(null=True, blank=True)
    zaman = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True


class Yukleme(Is):
    """Yüklenen dosyanın değiştirilmeyen hali. Kapaklarla birden çok belgeye bölünebilir."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    yukleyen = models.ForeignKey(Kullanici, models.PROTECT)
    dosya = models.ForeignKey(Dosya, models.PROTECT, null=True)
    tur = models.ForeignKey(BelgeTuru, models.PROTECT, null=True)
    tarih = models.DateField(null=True)
    ad = models.CharField(max_length=255)
    icerik = models.FileField(max_length=200)
    sha256 = models.CharField(max_length=64, db_index=True)

    class Meta:
        indexes = [models.Index(fields=["zaman"], name="yukleme_sira", condition=~Q(durum="HAZIR"))]


class BelgeSorgu(models.QuerySet):
    def gorunur(self, k):
        if k.is_active and k.rol == Rol.MUHASEBE:
            return self.filter(tur__mali=True, dosya__in=Dosya.objects.engelsiz(k))
        return self.filter(dosya__in=Dosya.objects.gorunur(k))


class Belge(Is):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    yukleme = models.ForeignKey(Yukleme, models.PROTECT, related_name="belgeler")
    dosya = models.ForeignKey(Dosya, models.PROTECT)
    tur = models.ForeignKey(BelgeTuru, models.PROTECT, null=True, blank=True, verbose_name="belge türü")
    tarih = models.DateField("belge tarihi", null=True, blank=True)
    baslik = models.CharField("başlık", max_length=300)
    asil = models.FileField(max_length=200)
    sha256 = models.CharField(max_length=64, db_index=True)
    aranabilir = models.FileField(max_length=200, blank=True)
    sayfa_sayisi = models.PositiveIntegerField(default=0)
    onayli = models.BooleanField("bilgiler kontrol edildi", default=False)
    oneri = models.JSONField(default=dict, blank=True)
    uyari = models.CharField(max_length=200, blank=True)
    meta = SearchVectorField(null=True, editable=False)
    objects = BelgeSorgu.as_manager()

    class Meta:
        verbose_name, verbose_name_plural = "belge", "belgeler"
        indexes = [
            GinIndex(fields=["meta"], name="belge_meta_gin"),
            models.Index(fields=["dosya", "tarih"], name="belge_dosya_tarih"),
            models.Index(fields=["zaman"], name="belge_sira", condition=~Q(durum="HAZIR")),
            models.Index(fields=["zaman"], name="belge_onaysiz", condition=Q(onayli=False)),
        ]

    def __str__(self):
        return self.baslik


class Sayfa(models.Model):
    belge = models.ForeignKey(Belge, models.CASCADE, related_name="sayfalar")
    no = models.PositiveIntegerField()
    metin = models.TextField()
    vektor = SearchVectorField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["belge", "no"], name="sayfa_tek")]
        indexes = [GinIndex(fields=["vektor"], name="sayfa_vektor_gin")]


class IsciNabzi(models.Model):
    ad = models.CharField(max_length=100, primary_key=True)
    zaman = models.DateTimeField()


class Denetim(models.Model):
    """Yalnızca eklenebilen, özet zincirli kayıt. Bkz. denetim.yaz."""
    zaman = models.DateTimeField()
    kullanici = models.CharField(max_length=150, blank=True)
    ip = models.CharField(max_length=45, blank=True)
    eylem = models.CharField(max_length=30)
    nesne = models.CharField(max_length=200, blank=True)
    ayrinti = models.JSONField(default=dict)
    onceki = models.CharField(max_length=64)
    ozet = models.CharField(max_length=64)

    class Meta:
        indexes = [models.Index(fields=["eylem", "nesne", "zaman"], name="denetim_eylem")]
