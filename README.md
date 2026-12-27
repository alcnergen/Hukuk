# Dijital Müşteri Arşivi

Bir şirketin müşteri belgeleri için dijital arşiv: yükleme, OCR, arama, dosya bazlı yetki.

> **Gerçek müşteri belgesi yüklemeyin.** Bu ilk sürümdür; aşağıdaki
> "Canlıya geçmeden önce" listesi tamamlanmamıştır.

| Klasör | İçerik |
|---|---|
| `uygulama/` | Django uygulaması ve testleri |
| `kurulum/` | Docker Compose, Caddy, veritabanı yedeği |
| `bakim_ajani/` | Sunucu izleme ajanı |
| `docs/mimari-kararlar.md` | Kararlar, kapasite, tarama planı |

## Denemek için

Docker gerekir. `kurulum/` klasöründe:

    cp env.ornek .env          # doldurun; ARSIV_DINLE=127.0.0.1 yapabilirsiniz
    sudo install -d -o 10001 -g 10001 -m 700 /srv/arsiv/belgeler
    docker compose up -d --build
    docker compose exec -e ARSIV_GELISTIRME=1 web python manage.py ornek_veri

Son komut boş veritabanına **sahte** kullanıcı ve belgeler ekler; şifreyi ekrana
yazar. Gerçek kurulumda çalıştırmayın, yerine ilk hukuk müdürünü açın:

    docker compose exec web python manage.py createsuperuser

`ARSIV_ALAN_ADI` bilgisayarınızda sunucuya yönlenmelidir (şirket DNS'i veya hosts
dosyası). Tarayıcı uyarı vermesin diye Caddy'nin kök sertifikasını bilgisayarlara
yükleyin: `docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt .`

## Roller

| Rol | Görür | Yapar |
|---|---|---|
| Hukuk müdürü | Engellenmediği tüm dosyalar | Müşteri, dosya, yetki, rol yönetimi |
| Avukat | Sorumlusu olduğu veya izin verilen dosyalar | Yükler, düzenler, indirir |
| Uzman / asistan | İzin verilen dosyalar | Yükler, düzenler; indirme ayrıca açılır |
| Muhasebe | Yalnızca mali türdeki belgeler | Görüntüler, indirir |
| Sistem yöneticisi | Hiçbir belge | Hesap açar, şifre sıfırlar |
| Denetçi | Yalnızca denetim izi | - |

"Engel" yetkisi gizli dosyalar içindir (ör. çalışanın taraf olduğu dava) ve hukuk müdürünü de bağlar.

## Sık komutlar

    docker compose exec web python manage.py denetim_dogrula   # çıktısını sistem dışında saklayın
    docker compose exec web python manage.py yeniden_dene      # arıza sonrası hatalı işler
    ./yedekle.sh                                               # yalnızca veritabanı

## Geliştirme

PostgreSQL, `tesseract-ocr-tur`, `ghostscript` ve DejaVu yazı tipi gerekir.

    cd uygulama && pip install -r requirements.txt tblib
    ARSIV_GELISTIRME=1 python manage.py test --parallel 4

## Müşteri portalı

Ayrı sunucuda çalışır. `kurulum/portal/env.ornek` dosyasını `.env` adıyla kopyalayıp doldurun, sonra o klasörde `docker compose up -d --build`.
Ana sistemin `.env` dosyasına `ARSIV_PORTAL_ADRES` ve aynı `ARSIV_PORTAL_ANAHTAR` yazılınca seçilen belgeler gitmeye başlar.

Testleri: `ARSIV_DB_AD=portal python manage.py test portal --settings ayar.portal` (ana sistem: `python manage.py test arsiv`)

## Canlıya geçmeden önce

- [ ] Alarm e-postası ve şirket dışı yaşam sinyali izleyicisi
- [ ] Belgelerin ve veritabanı yedeğinin sağlayıcıya şifreli, silinemez kopyası; geri yükleme tatbikatı
- [ ] `/srv/arsiv` ve yedekler için disk şifreleme (LUKS)
- [ ] Denetim özetinin her gün sistem dışına yazılması
- [ ] Satır düzeyi güvenlik (RLS) ve uygulama için kısıtlı veritabanı hesabı. Şu an uygulama
      hesabı tabloların sahibidir; ele geçirilirse denetim kilidini kaldırabilir.
- [ ] Saklama süresi, silme/imha onayı ve tutanağı (şu an belge silinemez)
- [ ] OpenSearch
- [ ] Gerçek taramalarla OCR kalite pilotu
- [ ] Bağımsız sızma testi ve KVKK metinleriyle hukuki kontrol

Diğer sınırlar: Word ve UYAP `.udf` dosyaları henüz yüklenemez. Kapakla bölünen
taramaların ilk hali de saklandığından bu belgeler diskte fazladan yer tutar.
