from django.db import migrations

TURLER = [("Dava dilekçesi", False), ("Fatura", True), ("İhtarname", False), ("Mahkeme kararı", False),
          ("Makbuz", True), ("Müvekkil yazışması", False), ("Sözleşme", False), ("Vekaletname", False)]


def turleri_ekle(apps, _):
    BelgeTuru = apps.get_model("arsiv", "BelgeTuru")
    BelgeTuru.objects.bulk_create(BelgeTuru(ad=a, mali=m) for a, m in TURLER)


class Migration(migrations.Migration):
    dependencies = [("arsiv", "0001_initial")]
    operations = [
        migrations.RunPython(turleri_ekle, migrations.RunPython.noop),
        # Uygulama kodu hatalı olsa bile veritabanı kaydın değişmesini reddeder.
        migrations.RunSQL(
            """
            CREATE FUNCTION denetim_degismez() RETURNS trigger LANGUAGE plpgsql AS
            $$ BEGIN RAISE EXCEPTION 'denetim kaydı değiştirilemez'; END $$;
            CREATE TRIGGER denetim_degismez BEFORE UPDATE OR DELETE ON arsiv_denetim
                FOR EACH ROW EXECUTE FUNCTION denetim_degismez();
            CREATE TRIGGER denetim_bosaltilamaz BEFORE TRUNCATE ON arsiv_denetim
                FOR EACH STATEMENT EXECUTE FUNCTION denetim_degismez();
            """,
            "DROP TRIGGER denetim_bosaltilamaz ON arsiv_denetim;"
            "DROP TRIGGER denetim_degismez ON arsiv_denetim; DROP FUNCTION denetim_degismez();"),
    ]
