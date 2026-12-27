from django.db import migrations

# Dilekçe, karar ve vekaletname bilerek yok; hukuk müdürü yönetim ekranından değiştirebilir.
TURLER = ["Sözleşme", "Fatura", "Makbuz", "İhtarname", "Müşteri yazışması", "Denetim tutanağı", "Teslim tutanağı"]


def ac(apps, _):
    apps.get_model("arsiv", "BelgeTuru").objects.filter(ad__in=TURLER).update(paylasilabilir=True)


class Migration(migrations.Migration):
    dependencies = [("arsiv", "0012_musteri_portali")]
    operations = [migrations.RunPython(ac, migrations.RunPython.noop)]
