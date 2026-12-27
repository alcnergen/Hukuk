from django.core.management.base import BaseCommand, CommandError

from arsiv.denetim import dogrula
from arsiv.models import Denetim


class Command(BaseCommand):
    help = "Denetim izi zincirini doğrular ve son özeti yazar. Özeti sistem dışında saklayın."

    def add_arguments(self, p):
        p.add_argument("--onceki", help="daha önce saklanan NO:OZET; kaydın hâlâ aynı olduğu denetlenir")

    def handle(self, *args, onceki, **_):
        sayi, son, bozuk = dogrula()
        if bozuk:
            raise CommandError(f"ZİNCİR BOZUK: {bozuk} numaralı kayıt")
        if onceki:
            no, _, ozet = onceki.partition(":")
            if not Denetim.objects.filter(id=no, ozet=ozet).exists():
                raise CommandError("ZİNCİR BOZUK: önceden saklanan kayıt silinmiş veya değişmiş")
        self.stdout.write(f"{sayi} kayıt sağlam. Son: " + (f"{son.id}:{son.ozet}" if son else "yok"))
