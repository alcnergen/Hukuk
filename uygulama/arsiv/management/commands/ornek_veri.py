import hashlib

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError

from arsiv import ornek
from arsiv.kapak import ayrac_pdf, kapak_pdf
from arsiv.models import Dosya, Kapak, Kullanici, Musteri, Rol, Yukleme

SIFRE = "ornek-sifre-1234"


class Command(BaseCommand):
    help = "Geliştirme için sahte kullanıcı, dosya ve taranmış belge ekler."

    def handle(self, *args, **_):
        if not settings.DEBUG:
            raise CommandError("Yalnızca geliştirme ortamında çalışır.")
        if Kullanici.objects.exists():
            raise CommandError("Veritabanı boş değil.")
        k = {r: Kullanici.objects.create_user(r.lower(), password=SIFRE, rol=r) for r in Rol.values}
        m = Musteri.objects.create(ad="Örnek Moda Perakende Ltd. Şti.", il=34)
        Musteri.objects.bulk_create(Musteri(ad=ad, il=il) for ad, il in ornek.musteri_dagit(400))
        d = Dosya.objects.create(no="2022-017", musteri=m, konu="Alacak davası", esas_no="2022/145",
                                 mahkeme="İstanbul Örnek Sulh Hukuk Mahkemesi", sorumlu=k["AVUKAT"])
        kapak = Kapak.objects.create(dosya=d, olusturan=k["AVUKAT"])
        icerik = ornek.tara(kapak_pdf(kapak), ornek.yazi_pdf(ornek.FATURA), ayrac_pdf(),
                            ornek.yazi_pdf(ornek.IHTARNAME), ayrac_pdf(), ornek.yazi_pdf(ornek.KARAR))
        y = Yukleme(yukleyen=k["AVUKAT"], ad="tarama-001.pdf", sha256=hashlib.sha256(icerik).hexdigest())
        y.icerik.save(f"yukleme/{y.id}.pdf", ContentFile(icerik), save=True)
        self.stdout.write(f"Kullanıcılar: {', '.join(u.username for u in k.values())} · şifre: {SIFRE}\n"
                          "Belgeleri işlemek için: python manage.py isci --bitir")
