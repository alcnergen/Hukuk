# Bakım ajanı

Şirket sunucusunda 5 dakikada bir çalışır; disk, servis, sertifika ve yedekleri
denetler, sorun çıkınca ve düzelince haber verir.

**Yapmaz:** belge açmaz, dosya silmez, güncelleme kurmaz, yedekten geri yükleme
yapmaz. Bunlar insan onayı ister. Tek müdahalesi, `izinli_servisler` içindeki
bir servisi yeniden başlatmaktır ve bu varsayılan olarak **kapalıdır**.

## Kurulum (Python 3.11+, systemd)

    sudo useradd --system --shell /usr/sbin/nologin bakim-ajani
    sudo install -D -m 644 ajan.py /opt/bakim-ajani/ajan.py
    sudo install -D -m 640 -g bakim-ajani ayar.ornek.toml /etc/bakim-ajani/ayar.toml
    sudoedit /etc/bakim-ajani/ayar.toml
    sudo -u bakim-ajani python3 /opt/bakim-ajani/ajan.py --dogrula /etc/bakim-ajani/ayar.toml
    sudo install -m 644 systemd/bakim-ajani.* /etc/systemd/system/
    sudo systemctl daemon-reload && sudo systemctl enable --now bakim-ajani.timer

- SMTP şifresi: `/etc/bakim-ajani/gizli.env` (sahibi root, izin 600) içine
  `BAKIM_SMTP_SIFRE=...`.
- Ajan kullanıcısının yedek klasörünü listeleyebilmesi gerekir; belge klasörünün
  içini okuma yetkisi vermeyin.
- `yasam_sinyali_url` şirket **dışındaki** bir izleyiciyi göstermelidir. Şirketin
  elektriği veya interneti kesilirse bunu ancak dışarıdaki izleyici bildirebilir.

## Otomatik yeniden başlatmayı açmak

`izinli_servisler` listesini doldurup `acik = true` yapın ve `/etc/polkit-1/rules.d/50-bakim-ajani.rules` ekleyin:

    polkit.addRule(function(action, subject) {
        if (action.id == "org.freedesktop.systemd1.manage-units" &&
            subject.user == "bakim-ajani" &&
            action.lookup("verb") == "restart" &&
            action.lookup("unit") == "ornek.service") {
            return polkit.Result.YES;
        }
    });

PostgreSQL'i bu listeye eklemeyin; veritabanı sorununa önce insan bakmalıdır.

## Test

    python3 -m unittest -v
