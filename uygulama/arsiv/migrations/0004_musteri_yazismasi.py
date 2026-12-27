from django.db import migrations


def degistir(eski, yeni):
    def uygula(apps, _):
        T = apps.get_model("arsiv", "BelgeTuru")
        if not T.objects.filter(ad=yeni).exists():
            T.objects.filter(ad=eski).update(ad=yeni)
    return uygula


class Migration(migrations.Migration):
    dependencies = [("arsiv", "0003_sirket_terimleri")]
    operations = [migrations.RunPython(degistir("Müvekkil yazışması", "Müşteri yazışması"),
                                       degistir("Müşteri yazışması", "Müvekkil yazışması"))]
