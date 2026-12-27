from django.db import migrations

TURLER = ["Denetim tutanağı", "Teslim tutanağı", "Toplantı tutanağı", "Diğer tutanak"]


def ekle(apps, _):
    BelgeTuru = apps.get_model("arsiv", "BelgeTuru")
    for ad in TURLER:  # aynı adla elle açılmış tür varsa yalnızca işaretlenir
        BelgeTuru.objects.update_or_create(ad=ad, defaults={"tutanak": True})


class Migration(migrations.Migration):
    dependencies = [("arsiv", "0008_genel_dosya_tutanak")]
    operations = [migrations.RunPython(ekle, migrations.RunPython.noop)]
