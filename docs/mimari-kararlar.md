# Mimari kararlar

## Verilen kararlar
- Başlangıç hacmi: 2,5 milyon **tekil belge**; hepsi kâğıt, tarama henüz yapılmadı.
- Alarm e-postası sonra kurulacak. O zamana kadar bildirimler yalnızca sunucu
  günlüğüne yazılır, kimseye ulaşmaz. **Gerçek belge yüklenmeden önce kurulmalı.**
- Veri yalnızca Türkiye'de: ana sistem şirkette, ikinci kopya Türkiye'deki bir
  depolama sağlayıcısında.
- Günlük bakım izlemesi: `bakim_ajani/`.

## Kapasite (varsayımlar: belge başına 5 sayfa, sayfa 200 KB, 3 KB metin)

| Kalem | Tahmin |
|---|---|
| Sayfa | 12,5 milyon |
| Asıl dosyalar | ~2,5 TB |
| Asıl + aranabilir PDF kopyası | ~5 TB |
| Çıkarılan metin | ~37,5 GB |
| Toplam OCR (3 sn/sayfa/çekirdek) | ~10.400 çekirdek-saat, tarama süresine yayılır |
| Sağlayıcıya günlük kopya (5 istasyon) | ~16 GB; 100 Mbit/sn yüklemede ~20-25 dakika |

Bu değerler 1.000 sayfalık gerçek örnekle ölçülüp düzeltilecek.

## Tarama (projenin darboğazı)

Varsayım: bir istasyon (tarayıcı + operatör) hazırlık, zımba sökme ve kontrol
dahil günde 8.000 sayfa; yılda 250 iş günü.

| Belge başına | Toplam sayfa | 1 istasyon | 5 istasyon |
|---|---|---|---|
| 1 sayfa | 2,5 milyon | ~313 iş günü | ~63 iş günü |
| 5 sayfa | 12,5 milyon | ~1.563 iş günü | ~313 iş günü (~15 ay) |

- 5 istasyon günde 40.000 sayfa üretir; OCR'ı ~33 çekirdek-saattir. 16 çekirdek
  bunu bir gecede bitirir.
- Önce ayıklama: saklama süresi dolmuş belge taranmadan imha değerlendirmesine
  alınır. Sıra: açık dosyalar, son 3 yıl, sonra geriye doğru; kalanlar istendikçe.
- Her dosyanın önüne müşteri ve dosya no içeren **barkodlu kapak sayfası**
  konur; sistem belgeleri ayırır ve ortak alanları kendisi doldurur.
- Ayar: 300 DPI, gri ton veya siyah-beyaz; kaşe/imza önemliyse renkli.
- Kalite: sayfa sayısı karşılaştırması ve her partiden örnek kontrol.
- Tarama asılları otomatik olarak imha edilmez. Aslı gereken belgeler (senet,
  ıslak imzalı sözleşme vb.) için kararı avukat verir; fiziksel yer kaydedilir.
- Dış firma kullanılırsa: tarama şirket içinde, gizlilik ve veri işleyen
  sözleşmesiyle, firmanın cihazında kopya kalmadan yapılır.
- İlk iş: 1.000 belgelik pilot ile sayfa ortalamasını ve günlük hızı ölçmek.

## Yerleşim

| | Şirket (ana sistem) | Türkiye'deki sağlayıcı |
|---|---|---|
| Çalışan | Web, PostgreSQL, OpenSearch, OCR, S3 depo | Yalnızca depolama |
| Veri | Güncel veri | Şifreli dosya kopyası, veritabanı yedeği, denetim izi özeti |
| Koruma | Disk şifreleme, RAID, UPS, kilitli dolap | Object Lock, ayrı yönetici hesabı |

- Yedekler **şirkette** şifrelenip gönderilir; anahtar sağlayıcıda bulunmaz.
- Anahtarın çevrimdışı bir kopyası şirket dışında saklanır. O kopya yoksa,
  şirketin kaybında sağlayıcıdaki yedek açılamaz.
- İki konum tek başına 3-2-1 değildir. Üçüncü kopya için şirkette ayrı bir
  yedek cihazı (NAS) gerekir. RAID kopya sayılmaz.
- Şirket dışından erişim VPN ile; sunucu internete açılmaz.

## Şirket sunucusu (başlangıç önerisi)
- 16 çekirdek, 64 GB ECC RAM (128 GB'a genişleyebilir)
- 2 x 2 TB NVMe (ayna): sistem, PostgreSQL, OpenSearch
- 4 x 8 TB disk (RAID 10, ~16 TB net): belgeler
- UPS ve ayrı 16 TB+ yedek cihazı

## Önceki plandan fark
Bu hacimde OpenSearch, toplu aktarımdan önce kurulur; PostgreSQL araması yalnızca
pilotta kullanılır.

## Felaket durumu
Şirket tamamen kaybolursa sağlayıcıda çalışan bir sunucu olmadığı için sistem,
kiralanacak bir sunucuya yedekten kurulur. 5 TB'ın indirilmesi 1 Gbit/sn hatta
en az ~11 saat sürer. 4 saatlik geri dönüş hedefi bu yerleşimle ancak belgeler
yerinde (sağlayıcıdan) okunup önce veritabanı kurulursa gerçekçidir. Aksi halde
hedef 1-2 gün olmalıdır.

## Sağlayıcıdan yazılı istenecekler
1. Tüm veri ve yedeklerin Türkiye'de kaldığı, alt yüklenici listesi
2. S3 uyumluluğu, sürümleme ve Object Lock (Compliance modu)
3. Veri işleyen sözleşmesi ve ihlal bildirim süresi
4. Geri indirme hızı ve ücreti
5. Aynı yerde acil durumda sunucu kiralama imkânı
6. Sözleşme bitince verinin iadesi ve silinmesi

## İlk sürümde yapılan teknoloji tercihleri

| Plan | İlk sürüm | Neden |
|---|---|---|
| React arayüz | Django şablonları | Bu ekranlar için yeterli; ayrı derleme ve ikinci uygulama yok |
| Keycloak | Django + django-two-factor-auth | Tek uygulama var; şirket hesabıyla giriş istenirse geçilir |
| Celery + Valkey | PostgreSQL'de iş sırası | Daha az bileşen; iş kaybolmaz |
| PDF.js | Tarayıcının PDF göstericisi | Ek kod yok; ancak önizlenen PDF kaydedilebilir |

### Arama hızı (sentetik, 200.000 tek sayfalık belge, 4 çekirdek)

| Arama | Süre |
|---|---|
| Nadir kelime (3.075 sonuç) | 107 ms |
| İki nadir kelime | 400 ms |
| Çok yaygın kelime (belgelerin %70-100'ü) | 0,9 - 5,4 sn |

PostgreSQL araması pilot için yeterli, 2,5 milyon belge için **yetersizdir**.
OpenSearch toplu taramadan önce kurulur; değişecek dosya `arsiv/arama.py`.

## Müşteri portalı (yazılımı hazır, sunucuya kurulmadı)

- Müşteriler ana arşive girmez. Portal ayrı uygulama (`uygulama/portal`, `ayar.portal`) ve ayrı veritabanıdır; Türkiye'de kiralanacak sunucuda `kurulum/portal` ile kurulur. Yalnızca seçilen belgelerin okunabilir PDF kopyasını tutar.
- Seçim ana sistemde, müşteri sayfasındaki "Müşteri erişimi" ekranında yapılır; yalnızca hukuk müdürü yapabilir. Varsayılan olarak hiçbir şey paylaşılmaz. Belge ve iş akışı tek tek seçilir; indirme izni ve bitiş tarihi (varsayılan 30 gün) belge bazındadır.
- Bir müşterinin bütün hesapları aynı seçimi görür. Kişi bazında farklı seçim yoktur.
- Paylaşılamayanlar: esas numarası olan dosyalar, onaylanmamış belgeler, "müşteriyle paylaşılabilir" işareti olmayan türler. Paylaşılmış belge sonradan bu kurala takılırsa paylaşım kaldırılır, koşul düzelse de geri gelmez.
- İş akışında müşteri adım adlarını, durumunu ve tarihini görür; çalışan adları ve bağlı belgeler gönderilmez.
- Bağlantıyı yalnızca ana sistem açar (`portal_esitle`, yaklaşık 20 saniyede bir). İstekler ortak anahtarla imzalıdır; portal ayrıca yalnızca şirket IP'sini kabul eder. Bağlantı koparsa kaldırılan belge portalda kalabilir; ekranda uyarı çıkar, bitiş tarihini ise portal kendisi uygular.
- Şifreyi müşteri tek kullanımlık, 72 saat geçerli bağlantıyla kendisi belirler. Sıfırlama eski şifreyi, telefonu ve açık oturumu geçersiz kılar. İki adımlı doğrulama zorunludur.
- Müşterinin giriş, görüntüleme ve indirmeleri ana sistemin denetim izine alınır.
- "Yalnızca görüntüleme" indirme düğmesini kaldırır; ekranda açılan bir PDF'in kaydedilmesini teknik olarak engellemez.
- Aynı kiralık sunucu şifreli dış yedeği ve acil durum kurulumunu da barındırır. Yedeğin şifre anahtarı bu sunucuda tutulmaz.
- Portal, canlıya alınmadan önce ayrı sızma testinden geçer.

## Kullanıcı: şirket hukuk birimi

- Sistem bir hukuk bürosu için değil, bir şirketin hukuk birimi için kurulur. Dosyalar **müşteri** altında toplanır; KVKK açısından veri sorumlusu şirket tüzel kişiliğidir.
- Ürünün adı **Dijital Müşteri Arşivi**. Ekranda, kodda ve belgelerde "müvekkil" değil "müşteri" denir. `ORTAK` rol kodu ekranda "Hukuk müdürü" görünür.

## Açılış ekranı

- Girişten sonra Türkiye haritası açılır (`/`); arama `/ara/` adresindedir. Harita, müşteri kaydındaki **il** alanından beslenir; bölge ilden türetilir.
- Sayılar yalnızca kullanıcının görebildiği müşterilerden hesaplanır. Gizli dosya engeli sayıları da etkiler; sistem yöneticisi ve denetçi sayı görmez.
- Harita çizimi depodadır (`arsiv/veri/`, MIT); dış harita servisine istek gitmez.
- Ölçüm: 754 bin belge, 151 bin dosya, 21 bin müşteride sayılar 0,23–0,52 sn. Toplu taramadan sonra yeniden ölçülmeli.

## Excel'den müşteri aktarma

- Yalnızca hukuk müdürü (`/musteri-aktar/`). Dosya okunur, önizleme gösterilir; onaya kadar müşteri kaydı değişmez.
- Aynı müşteri, büyük/küçük harf ve boşluk farkı yok sayılarak ada göre bulunur. "Ltd. Şti." ile "Limited Şirketi" gibi yazım farkları **ayrı müşteri** sayılır.
- Kayıtlı il yalnızca kutu işaretlenirse değişir. Dosyadaki boş il kayıtlı ili silmez. Aktarma hiçbir müşteriyi silmez.
- Yüklenen dosya saklanmaz; ad ve il listesi onayda, vazgeçmede veya bir gün sonraki ilk yüklemede silinir. Denetim izine sayılar ve dosya özeti yazılır.

## Müşteri sayfası ve tutanaklar

- Tutanaklar "tutanak" işaretli belge türleridir (denetim, teslim, toplantı, diğer); yenisi yönetim ekranından eklenir.
- Her belge bir dosyaya bağlı kalır. Davaya bağlı olmayan tutanaklar müşterinin `GENEL-…` dosyasına girer; böylece yetki, engel ve denetim izi kuralları aynen uygulanır. Genel dosyayı yalnızca o dosyaya veya müşterinin tamamına yetkisi olan görür.

## İş akışları

- Akış bir şablondan başlatılır ve müşterinin bir dosyasına (veya genel dosyasına) bağlanır; yetkisi o dosyanınkidir. Muhasebe akışları görmez.
- Şablonları hukuk müdürü yönetim ekranında düzenler. Başlatılan akış şablonun kopyasıdır, sonraki şablon değişikliğinden etkilenmez.
- Adımlar sırayla ve elle tamamlanır; dallanma ve süre takibi yoktur. Adıma belge türü bağlıysa dosyadaki o türden belgeler adımın altında görünür, ama belge gelince adım kendiliğinden tamamlanmaz.

## Karar bekleyen konular (müşteriyle görüşülecek)

- Portalda seçim kişi bazında mı olacak? Bugün bir müşterinin bütün hesapları aynı seçimi görür.
- Paylaşımı avukatlar da yapabilecek mi? Bugün yalnızca hukuk müdürü yapar. Öneri: avukat önerir, müdür onaylar.
- Belge türlerinin saklama süreleri ve taranınca saklanacak kâğıt asılları. Sunumdaki süreler öneridir; onaydan önce sisteme tanımlanmaz.
- KVKK sorumlusu (ihlal ve başvuruda aranacak kişi) ile KVKK ve depolama yönergesi taslaklarının onayı.
- Hukuk biriminin gerçek iş akışı adımları.

Yönergelerin gerektirdiği ama henüz yazılmamış işler: portal girişinde aydınlatma metni, saklama süresi takibi ve onaylı imha, imha listesinin geri yüklemede yeniden uygulanması, belgelerin ve veritabanının şirket dışı yedeği.

## Genişleyen kapsam (Aralık 2026)

Müşterinin süreç planı, belge arşivine iki iş ayağı daha ekledi: ciro denetimi ve gizli müşteri araştırması.

- 2,5 milyon belgenin taranması kapsamda kalır.
- Önce ortak temel kurulur (yatırımcı, AVM, mağaza ve proje kayıtları, yeni roller, toplama portalı, e-posta, şifreli yedek). Ardından ciro denetimi, gizli müşteri ve arşiv taraması aynı anda ilerler.
- Toplama portalı internete açıktır ve ana sistemden ayrıdır. Ana sistem veriyi oradan kendisi çeker, sonra portaldaki kopya silinir.
- Sızma testi ve geri yükleme denemesi bitmeden gerçek denetim verisi girilmez.
- 15 yıllık portal, yeni gizli müşteri bölümü kabul edilene kadar çalışır. Koduna ve veritabanına erişim henüz belli değil.

Bu bölümlerin hiçbiri henüz yazılmadı.
