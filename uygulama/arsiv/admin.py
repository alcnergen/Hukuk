"""Yönetim paneli. İzinler Django gruplarından değil, yalnızca rolden gelir.

Hukuk müdürü: müşteri, dosya, yetki, rol. Sistem yöneticisi: yalnızca hesap
açma ve şifre; rol veremez, belge ve dosya göremez.
"""
from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import AdminUserCreationForm
from django_otp.plugins.otp_static.models import StaticDevice
from django_otp.plugins.otp_totp.models import TOTPDevice

from . import denetim
from .models import AkisSablonu, BelgeTuru, Dosya, Kullanici, Musteri, Rol, SablonAdimi, Yetki


class Panel(admin.AdminSite):
    site_header = site_title = "Arşiv yönetimi"
    index_title = "Yönetim"
    site_url = "/"

    def has_permission(self, request):
        k = request.user
        return k.is_active and k.is_authenticated and k.is_verified() and k.rol in (Rol.ORTAK, Rol.SISTEM)


site = Panel()


class Temel(admin.ModelAdmin):
    roller = {Rol.ORTAK}
    silinebilir = False

    def _izin(self, request):
        return getattr(request.user, "rol", None) in self.roller

    has_module_permission = _izin

    def has_view_permission(self, request, obj=None):
        return self._izin(request)

    def has_add_permission(self, request):
        return self._izin(request)

    def has_change_permission(self, request, obj=None):
        return self._izin(request)

    def has_delete_permission(self, request, obj=None):
        return self.silinebilir and self._izin(request)

    # Panelin kendi günlüğü değiştirilebilir; değişiklikler denetim izine yazılır.
    def _yaz(self, request, eylem, obj, mesaj=""):
        denetim.yaz(request, eylem, f"{obj._meta.model_name}:{obj.pk}", ad=str(obj), degisen=str(mesaj)[:1000])

    def log_addition(self, request, obj, message):
        self._yaz(request, "YONETIM_EKLEME", obj, message)
        return super().log_addition(request, obj, message)

    def log_change(self, request, obj, message):
        self._yaz(request, "YONETIM_DEGISIKLIK", obj, message)
        return super().log_change(request, obj, message)

    def log_deletions(self, request, queryset):
        for obj in queryset:
            self._yaz(request, "YONETIM_SILME", obj)
        return super().log_deletions(request, queryset)


@admin.register(Musteri, site=site)
class MusteriPanel(Temel):
    list_display = ["ad", "il"]
    list_filter = ["il"]
    search_fields = ["ad"]

    def get_queryset(self, request):
        return super().get_queryset(request).exclude(
            pk__in=Yetki.objects.filter(kullanici=request.user, tur=Yetki.ENGEL, musteri__isnull=False)
            .values("musteri"))


@admin.register(Dosya, site=site)
class DosyaPanel(Temel):
    list_display = ["no", "musteri", "konu", "esas_no", "sorumlu"]
    list_select_related = ["musteri", "sorumlu"]
    search_fields = ["no", "musteri__ad", "esas_no", "konu"]
    autocomplete_fields = ["musteri", "sorumlu"]

    def get_queryset(self, request):
        return super().get_queryset(request).engelsiz(request.user)


@admin.register(BelgeTuru, site=site)
class TurPanel(Temel):
    list_display = ["ad", "mali", "tutanak", "paylasilabilir"]


class SablonAdimiSatiri(admin.TabularInline):
    model = SablonAdimi
    extra = 3

    def has_view_permission(self, request, obj=None):
        return request.user.rol == Rol.ORTAK

    has_change_permission = has_delete_permission = has_view_permission

    def has_add_permission(self, request, obj=None):
        return request.user.rol == Rol.ORTAK


@admin.register(AkisSablonu, site=site)
class SablonPanel(Temel):
    inlines = [SablonAdimiSatiri]


@admin.register(Yetki, site=site)
class YetkiPanel(Temel):
    silinebilir = True
    list_display = ["kullanici", "tur", "musteri", "dosya"]
    list_filter = ["tur"]
    list_select_related = ["kullanici", "musteri", "dosya__musteri"]
    search_fields = ["kullanici__username", "musteri__ad", "dosya__no"]
    autocomplete_fields = ["kullanici", "musteri", "dosya"]

    def get_queryset(self, request):
        # Kimse kendi yetkisini, özellikle kendi engelini göremez ve kaldıramaz.
        return super().get_queryset(request).exclude(kullanici=request.user)

    def get_form(self, request, obj=None, **k):
        form = super().get_form(request, obj, **k)

        class KendiHaric(form):
            def clean_kullanici(self):
                if self.cleaned_data["kullanici"] == request.user:
                    raise forms.ValidationError("Kendi yetkinizi değiştiremezsiniz.")
                return self.cleaned_data["kullanici"]
        return KendiHaric


class YeniKullanici(AdminUserCreationForm):
    class Meta:
        model = Kullanici
        fields = ("username",)


@admin.register(Kullanici, site=site)
class KullaniciPanel(Temel, UserAdmin):
    roller = {Rol.ORTAK, Rol.SISTEM}
    add_form = YeniKullanici
    list_display = ["username", "first_name", "last_name", "rol", "is_active", "last_login"]
    list_filter = ["rol", "is_active"]
    filter_horizontal = ()
    fieldsets = [(None, {"fields": ["username", "password", "first_name", "last_name", "email"]}),
                 ("Yetki", {"fields": ["rol", "indirebilir", "is_active"]})]
    add_fieldsets = [(None, {"fields": ["username", "first_name", "last_name", "usable_password",
                                        "password1", "password2"]})]
    actions = ["iki_faktor_sifirla"]

    def has_change_permission(self, request, obj=None):
        # Sistem yöneticisi hukuk müdürünün şifresini değiştirip hesabına giremesin.
        if obj is not None and request.user.rol == Rol.SISTEM and obj.rol == Rol.ORTAK:
            return False
        return super().has_change_permission(request, obj)

    def get_readonly_fields(self, request, obj=None):
        kilitli = ["last_login"]
        if request.user.rol != Rol.ORTAK or obj == request.user:
            kilitli += ["rol", "indirebilir"]
        if obj == request.user:
            kilitli.append("is_active")
        return kilitli

    def get_actions(self, request):
        a = super().get_actions(request)
        if request.user.rol != Rol.ORTAK:
            a.pop("iki_faktor_sifirla", None)
        return a

    @admin.action(description="2FA cihazını sıfırla (telefon kaybı)")
    def iki_faktor_sifirla(self, request, queryset):
        for k in queryset.exclude(pk=request.user.pk):
            TOTPDevice.objects.filter(user=k).delete()
            StaticDevice.objects.filter(user=k).delete()
            self._yaz(request, "2FA_SIFIRLAMA", k)
        self.message_user(request, "Seçilen kullanıcılar ilk girişte 2FA'yı yeniden kuracak.")
