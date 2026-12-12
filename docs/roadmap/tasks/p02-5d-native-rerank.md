---
id: P02-5d
phase: P02
status: verified
size: S
depends_on: [P02-5a, P02-4a]
capabilities: [C06, C13]
---
# P02-5d — Sıralı rerank

[Teslim planı](../p02-5-delivery-plan.md) ve [ADR-0036](../../decisions/0036-native-inference-admission-and-results.md).

## Kullanıcı sonucu ve mevcut eksik

Kullanıcı sorgu ve belge dizisi için orijinal belgelere bağlı skorlar ve ilk N sonucu alır. Mevcut kodda rerank tüketicisi yoktur.

## Giren ve girmeyen kapsam

Tek POST, 1–64 belge ve açık ilk N sonucu. Bütün sonuçlar doğrulanır ve görüntülenecek sayı yerelde sınırlanır.

## Bağımlılıklar ve kararlar

P02-5a ortak gönderim ve P02-4a katalog görev bağı. ADR-0036 onayı bu tüketiciyi kapsar.

## Sözleşme ve uygulama sınırı

Model görevi doğrulanır. Sonlu skor, her belgeye bir benzersiz geçerli indeks. Yerelde azalan skor ve eşitlikte artan orijinal indeks. Sağlayıcıdan yansıyan belge gövdesi çıktı dışında kalır.

## Kabul

Kayıp, çift, taşan indeks ve sonlu olmayan skor reddedilir. Karışık sıra, eşit skor, top_n=1 ve top_n=belge sayısı bağımsız beklentiyle doğrulanır. Eksik kullanım null kalır. Varsa dönen model kimliği seçilen modelle uyuşur.

## Doğrulama

Embedding ile aynı adımda katı cevap ve parametre testleri, gerçek TLS loopback ve eş CLI/Python sonucu.

## Teslim kaydı

- PR/commit: [07f8308](https://github.com/HodeTech/Yorunge/commit/07f8308), [10c8f15](https://github.com/HodeTech/Yorunge/commit/10c8f15) ve [8367386](https://github.com/HodeTech/Yorunge/commit/8367386).
- Sonuç: İlk Sol/Terra ve ikinci Sol/Luna bağımsız turları tamamlandı. Tam skor kümesi, kararlı eşitlik, daha yüksek hassasiyetli sağlayıcı skorları, bozuk indeks/skor ve CLI belgeleri yansıtmayan çıktı doğrulandı.
- [PR #19](https://github.com/HodeTech/Yorunge/pull/19) / `c5e130d` ile development’a teslim edildi. Nihai CI, paket ve performans kanıtı [epik kapanışında](../../research/p02-5-implementation-validation.md#development-merge-kapanışı).
- Kalan sınır: Canlı rerank çağrısı yapılmadı. [Canlı pilot kaydı](../../research/p02-5-implementation-validation.md#canlı-evren-pilotu).
