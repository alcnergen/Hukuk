from django.db import migrations, models

HATA = "Müşteri veya dosyadan yalnızca birini seçin."


class Migration(migrations.Migration):
    dependencies = [("arsiv", "0004_musteri_yazismasi")]
    operations = [
        # Kısıt eski alan adını taşıdığı için yeniden adlandırma boyunca kaldırılır.
        migrations.RemoveConstraint("yetki", "yetki_tek_hedef"),
        migrations.RenameModel("Muvekkil", "Musteri"),
        migrations.RenameField("dosya", "muvekkil", "musteri"),
        migrations.RenameField("yetki", "muvekkil", "musteri"),
        migrations.AddConstraint("yetki", models.CheckConstraint(
            name="yetki_tek_hedef",
            condition=models.Q(musteri__isnull=True, dosya__isnull=False)
            | models.Q(musteri__isnull=False, dosya__isnull=True),
            violation_error_message=HATA)),
    ]
