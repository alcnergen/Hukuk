# Mimari kararlar

## Verilen kararlar
- Başlangıç hacmi: 2,5 milyon **belge**.
- Veri yalnızca Türkiye'de: ana sistem büroda, ikinci kopya Türkiye'deki bir
  depolama sağlayıcısında.
- Günlük bakım izlemesi: `bakim_ajani/`.

## Kapasite (varsayımlar: belge başına 5 sayfa, sayfa 200 KB, 3 KB metin)

| Kalem | Tahmin |
|---|---|
| Sayfa | 12,5 milyon |
| Asıl dosyalar | ~2,5 TB |
| Asıl + aranabilir PDF kopyası | ~5 TB |
| Çıkarılan metin | ~37,5 GB |
| İlk OCR (3 sn/sayfa/çekirdek) | ~10.400 çekirdek-saat: 16 çekirdekte ~27, 32 çekirdekte ~14 gün |
| 5 TB ilk kopyanın sağlayıcıya gönderimi | 100 Mbit/sn yüklemede en az ~4,6 gün |

Metin katmanı olan belgelere OCR gerekmez; oranı süreyi doğrudan düşürür.
Bu değerler 1.000 sayfalık gerçek örnekle ölçülüp düzeltilecek.

## Yerleşim

| | Büro (ana sistem) | Türkiye'deki sağlayıcı |
|---|---|---|
| Çalışan | Web, PostgreSQL, OpenSearch, OCR, S3 depo | Yalnızca depolama |
| Veri | Güncel veri | Şifreli dosya kopyası, veritabanı yedeği, denetim izi özeti |
| Koruma | Disk şifreleme, RAID, UPS, kilitli dolap | Object Lock, ayrı yönetici hesabı |

- Yedekler **büroda** şifrelenip gönderilir; anahtar sağlayıcıda bulunmaz.
- Anahtarın çevrimdışı bir kopyası büro dışında saklanır. O kopya yoksa,
  büronun kaybında sağlayıcıdaki yedek açılamaz.
- İki konum tek başına 3-2-1 değildir. Üçüncü kopya için büroda ayrı bir
  yedek cihazı (NAS) gerekir. RAID kopya sayılmaz.
- Büro dışından erişim VPN ile; sunucu internete açılmaz.

## Büro sunucusu (başlangıç önerisi)
- 32 çekirdek, 128 GB ECC RAM
- 2 x 2 TB NVMe (ayna): sistem, PostgreSQL, OpenSearch
- 4 x 8 TB disk (RAID 10, ~16 TB net): belgeler
- UPS ve ayrı 16 TB+ yedek cihazı

## Önceki plandan fark
Bu hacimde OpenSearch, toplu aktarımdan önce kurulur; PostgreSQL araması yalnızca
pilotta kullanılır.

## Felaket durumu
Büro tamamen kaybolursa sağlayıcıda çalışan bir sunucu olmadığı için sistem,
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
