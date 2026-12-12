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
