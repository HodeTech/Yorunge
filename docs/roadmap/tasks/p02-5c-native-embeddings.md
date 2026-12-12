---
id: P02-5c
phase: P02
status: verified
size: S
depends_on: [P02-5a, P02-4a]
capabilities: [C06, C13]
---
# P02-5c — Toplu embedding

[Teslim planı](../p02-5-delivery-plan.md) ve [ADR-0036](../../decisions/0036-native-inference-admission-and-results.md).

## Kullanıcı sonucu ve mevcut eksik

Kullanıcı sınırlı metin grubu için girdi indekslerine bağlı vektörler alır. Gateway kataloğu embedding modellerini gösterir.

## Giren ve girmeyen kapsam

Tek POST, sınırlı string dizisi ve sayısal vektörler. Otomatik minibatch, normalleştirme ve vektör veritabanı kapsam dışı.

## Bağımlılıklar ve kararlar

P02-5a ortak gönderim ve P02-4a katalog görev bağı. ADR-0036 onayı bu tüketiciyi kapsar.

## Sözleşme ve uygulama sınırı

Katalogdan embedding görevi doğrulanır. Bir vektör her girdi indeksine tam bir kez bağlanır. Sağlayıcı sırası değişirse çıktı girdi indeksine göre düzenlenir.

## Kabul

Sınırda 12 × 4.096 sonlu bileşen ile doğru çıktı veya taşıma/serileştirme tavanında kontrollü ret. Kayıp, çift, taşan indeks, boş veya düzensiz boyut, bool ve NaN reddedilir. Varsa kullanılan model ve sayısal kullanım doğrulanır.

## Doğrulama

Rerank ile aynı adımda bağımsız cevap vektörleri, TLS loopback ve büyük JSON/no-clobber süreç testi.

## Teslim kaydı

- PR/commit: [07f8308](https://github.com/HodeTech/Yorunge/commit/07f8308), [10c8f15](https://github.com/HodeTech/Yorunge/commit/10c8f15) ve [8367386](https://github.com/HodeTech/Yorunge/commit/8367386).
- Sonuç: İlk Sol/Terra ve ikinci Sol/Luna bağımsız turları tamamlandı. 12 × 4.096 vektör, karışık/bozuk indeks ve boyut, sağlayıcıdan gelen ve gelmeyen model kimliği ile bütçeye yakın NDJSON ve no-clobber ayrı süreç vakası geçti.
- [PR #19](https://github.com/HodeTech/Yorunge/pull/19) / `c5e130d` ile development’a teslim edildi. Nihai CI, paket ve performans kanıtı [epik kapanışında](../../research/p02-5-implementation-validation.md#development-merge-kapanışı).
- Kalan sınır: Tek canlı embedding çağrısı `inference_uncertain` döndürdü. Sonuç ve tahakkuk doğrulanamadı. [Canlı pilot kaydı](../../research/p02-5-implementation-validation.md#canlı-evren-pilotu).
