from django.apps import AppConfig


class ArsivConfig(AppConfig):
    name = "arsiv"
    verbose_name = "Arşiv"

    def ready(self):
        from django.db.models.signals import post_save

        from . import guvenlik  # noqa: F401  (giriş sinyalleri)
        from .arama import meta_guncelle
        from .models import Belge, BelgeTuru, Dosya, Kullanici, Muvekkil

        # Belgenin arama bilgisi bu kayıtların adlarını içerir.
        for model, alan in ((Dosya, "dosya"), (Muvekkil, "dosya__muvekkil"), (BelgeTuru, "tur")):
            def guncelle(instance, created, alan=alan, **_):
                if not created:
                    meta_guncelle(Belge.objects.filter(**{alan: instance}))
            post_save.connect(guncelle, sender=model, weak=False, dispatch_uid=f"meta_{alan}")

        def kullanici(instance, created, update_fields=None, **_):
            # Her girişte last_login kaydedilir; o durumda belgeleri tarama.
            if not created and not (update_fields and set(update_fields) <= {"last_login", "password"}):
                meta_guncelle(Belge.objects.filter(dosya__sorumlu=instance))
        post_save.connect(kullanici, sender=Kullanici, weak=False, dispatch_uid="meta_sorumlu")
