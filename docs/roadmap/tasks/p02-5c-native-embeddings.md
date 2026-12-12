---
id: P02-5c
phase: P02
status: in_review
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

Uygulama bu dalda. Bağımsız inceleme turları açık.
