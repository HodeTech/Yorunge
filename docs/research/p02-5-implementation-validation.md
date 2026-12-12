# P02-5 uygulama doğrulaması

12 Aralık 2026 · [Teslim planı](../roadmap/p02-5-delivery-plan.md) · [ADR-0036](../decisions/0036-native-inference-admission-and-results.md) · [CLI ve Python sözleşmesi](../reference/inference.md)

## Uygulama ve inceleme

Başlangıç tabanı `origin/development` üzerindeki `561fd23`. Dört uygulama adımının her biri önce commit edildi. Her adımda iki farklı ajan grubu sabit diff’i inceledi. Doğrulanan bulgular kendi düzeltme commit’leriyle kapatıldı.

| Adım | Uygulama | Birinci turun düzeltmeleri | İkinci turun düzeltmeleri |
|---|---|---|---|
| Tek yanıtlı metin | `678311e` | `a507cc5` | `60f89f3` |
| Metin akışı | `457f0d9` | `9d3110a`, `38f7925` | `76ce0cc` |
| Embedding ve rerank | `07f8308` | `10c8f15` | `8367386` |
| Platform nesne tespiti | `f6c4d59` | `e0c4968` | `902b4f5` |

## Yerel kullanım kabulü

- CLI ve Python aynı görev ve bütçe kontrollerinden geçer. Ücret onayı eksikse ağ başlamaz. Katalog okuması doğru hizmete gider, çıkarım POST’u en çok bir kez gönderilir. Hedefe eklenen ikinci Platform anahtarı katalog anahtarından ayrıdır. Hata çıktısı güvenli istek kimliğini korur ve anahtarları yansıtmaz.
- Metin akışı terminal tamamlanmadan ilk deltayı verir. Parçalı UTF-8 ve CRLF, kopma, terminal sonrası veri, arabellek sınırı, yabancı task, tek SIGINT, kapalı ve dolu stdout borusu sınandı. Ayrı konsol süreci ve gerçek yerel TLS kullanıldı.
- Embedding sıra, kimlik, boyut ve sonluluğu doğrular. 12 × 4.096 bileşen sınırında ayrı konsol süreciyle NDJSON ve dosya baytları karşılaştırıldı. Rerank sağlayıcının kesin sayı sırasını korur. Gerçek eşitlikte girdi indeksi sonucu kararlı kılar.
- Predict’te 36 odaklı yerel test geçti. Ayrı konsol süreci 4.096 × 4.096, 16 bit RGBA PNG’yi 896 KiB dosya sınırında doğruladı. Bir bayt fazla girdi ağdan önce reddedildi. Geçerli girdi en çok iki katalog GET’i ve bir POST üretti. Çıktı yarışı mevcut dosyayı korudu. Geçerli yolun tepe işlem belleği 56.459.264 bayt (tavan 128 MiB) ve ölçülen süre 0,0795 saniye (tavan 20 saniye). Ölçüm macOS’ta yerel TLS ile tek örnektir.
- Kullanım akışı, dosya ve model seçenekleri, onay, hata/exit kodları ve makine çıktısı süreç testleriyle denendi. Kullanıcı gözlemi yapılmadı.

## Canlı EVREN pilotu

Kullanıcıdan gelen yetkiyle LLM kataloğu salt okunur olarak sorgulandı. Beş chat, bir embedding ve bir rerank modeli görüldü. `8367386` üzerinde iki kısa sentetik metin içeren tek embedding çağrısı `inference_uncertain` döndürdü. Sağlayıcı istek kimliği alanının bulunduğu kaydedildi. Sonuç ve tahakkuk doğrulanamadı. Pilot protokolü gereği çağrı tekrarlanmadı ve canlı chat, SSE ve rerank istekleri gönderilmedi. Platform nesne tespiti için ayrı yetkili anahtar ve erişilebilir tam model sürümü sağlanmadı. Canlı kabul açık.

## Tam paket ve uyum düzeltmesi

İlk tam yerel koşuda 13.466 test geçti, bir Linux’a özgü test atlandı. Dokuz başarısızlığın sekizi depo içindeki geçici dizinden kaynaklandı. Bu testler CI gizlilik sınırını veya depo dışı runtime kökenini kullanır. Bir test mevcut NDJSON kodlayıcı çağrısına yeni anahtar sözcük argümanının sızdığını gösterdi. `45dc9bd` varsayılan çağrı biçimini korudu. Çıkarıma özel JSON bayt eşliği yolu aynı test paketiyle yeniden doğrulandı.

Dokuz vaka, ilgili sözleşme testleri ve iki çıkarım entegrasyon dosyasıyla birlikte depo dışındaki geçici dizinde yeniden çalıştı. 375 test geçti. Uyum düzeltmesi ayrıca bağımsız olarak incelendi.

## Dağıtım ve statik denetimler

`45dc9bd` kaynak ağacından wheel ve sdist üretildi. Her ikisi temiz, kilitli runtime ortamında standart dağıtım smoke denetimlerini geçti. İki kurulumda dört çıkarım komutunun yardım ekranı ve `approval_required` (exit 4) çıktısı, depo dışında `-I` ile çalıştırıldı. Ağ çağrısını reddeden audit hook, açık ücret onayı bulunmadığında ağın başlamadığını denetledi. Ruff format/lint, strict mypy, genel belge ve ajan rehberi kontrolleri geçti.

## Kaynağa bağlı performans

İlk `-14` M5 serisi `45dc9bd` üzerine alındı. Apple M5 Max/arm64, macOS 27.0.1, Python 3.11, dahili APFS SSD ve AC güç kullanıldı. İlk düşük yük ön denetiminde henüz ölçüm başlamamıştı. Test ve kurulumdan sonra 60 saniyelik ön denetim geçildi. Ancak başlangıç ölçümü sırasında başka Rust derleme/test ve sanal makine süreçleri çalıştı. Aday cache p95 247,96 ms, aynı koşunun taban p95’i 154,14 ms ve sınır 200 ms. Başlangıç kapısı başarısız oldu. Eşzamanlı yük nedeniyle bu koşudan performans kabulü çıkarılmadı.

İşler, veri seti, ham akış, yükleme ve indirme aşamalarının kendi sayısal kapıları geçti. İlk serinin altı özgün ölçümü ve koşul kaydı saklandı. [İlk başlangıç sonucu](evidence.md#p02-5-reference-startup-14) · [İlk seri koşulları](evidence.md#p02-5-native14-conditions) · [Temiz wheel ve sdist kurulumu](evidence.md#p02-5-installation).
