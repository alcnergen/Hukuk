from django.db import migrations

SABLONLAR = {
    "Alacak takibi": [("Sözleşme", "Sözleşme"), ("Fatura", "Fatura"), ("İhtarname", "İhtarname"),
                      ("Dava", "Dava dilekçesi"), ("Karar", "Mahkeme kararı"), ("Tahsilat", "Makbuz")],
    "Müşteri denetimi": [("Denetim planı", None), ("Denetim", "Denetim tutanağı"), ("Eksiklik bildirimi", "Müşteri yazışması"),
                         ("Takip kontrolü", None), ("Kapanış", None)],
}


def ekle(apps, _):
    Sablon, Adim, Tur = (apps.get_model("arsiv", m) for m in ("AkisSablonu", "SablonAdimi", "BelgeTuru"))
    for ad, adimlar in SABLONLAR.items():
        s = Sablon.objects.create(ad=ad)
        for sira, (adim, tur) in enumerate(adimlar, 1):
            Adim.objects.create(sablon=s, sira=sira, ad=adim, tur=Tur.objects.filter(ad=tur).first() if tur else None)


class Migration(migrations.Migration):
    dependencies = [("arsiv", "0010_is_akisi")]
    operations = [migrations.RunPython(ekle, migrations.RunPython.noop)]
