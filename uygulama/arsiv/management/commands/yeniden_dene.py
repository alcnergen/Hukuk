from django.core.management.base import BaseCommand

from arsiv.models import Belge, Yukleme


class Command(BaseCommand):
    help = "Sistem arızası yüzünden hataya düşen işleri yeniden sıraya koyar."

    def handle(self, *args, **_):
        for model in (Yukleme, Belge):
            # Kullanıcının düzeltmesi gereken hatalar (yanlış kapak, bozuk PDF) deneme hakkını tüketmez.
            sayi = model.objects.filter(durum=model.HATA, deneme__gte=3).update(
                durum=model.BEKLIYOR, deneme=0, alindi=None, hata="")
            self.stdout.write(f"{model._meta.verbose_name}: {sayi}")
