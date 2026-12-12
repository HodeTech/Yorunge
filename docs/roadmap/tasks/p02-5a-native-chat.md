---
id: P02-5a
phase: P02
status: verified
size: M
depends_on: [P02-4a, P02-0c]
capabilities: [C06, C13]
---
# P02-5a — Tek gönderimli native metin

[Teslim planı](../p02-5-delivery-plan.md) ve [ADR-0036](../../decisions/0036-native-inference-admission-and-results.md).

## Kullanıcı sonucu ve mevcut eksik

Kullanıcı seçtiği gateway modelinden tek metin yanıtı, model kimliği ve bilinen kullanımını alır. Mevcut model kataloğu GET ile sınırlıdır.

## Giren ve girmeyen kapsam

Tek yerel UTF-8 kullanıcı mesajı, açık üretim tavanı, CLI/Python ve tipli sonuç. Akış P02-5b’de. Konuşma geçmişi, araç, reasoning metni ve model yönlendirme bu isteğe eklenmez.

## Bağımlılıklar ve kararlar

LLM katalog okuması ve LLM context kabulü development’ta. ADR-0036 kullanıcı tarafından 12 Aralık’ta onaylandı.

## Sözleşme ve uygulama sınırı

Domain istek ve sonuç doğrulaması, ortak uygulama gönderim ve yetki akışı, aynı HTTP session’da taze model detayı ve tek chat POST. CLI parse/render yapar. Sonuç dosyası ortak no-clobber yolu kullanır.

## Kabul

Doğru modelde tek POST ve tipli cevap. Eksik onay veya geçersiz girdi ağ açmaz. Yanlış görev POST’a ulaşmaz. 402/403/429, boş/gömülü hata, kayıp cevap ve ikinci POST yokluğu doğrulanır. Kullanım eksikse null kalır. Yanlış hedef, çıktı çakışması ve credential yansıması sınanır.

## Doğrulama

Contract, gerçek TLS loopback ve CLI/Python yolculuğu. Ortak istek, yanıt, süre ve dosya bütçeleri [teslim planında](../p02-5-delivery-plan.md#önerilen-kullanıcı-yüzeyi-ve-bütçe).

## Teslim kaydı

- PR/commit: [678311e](https://github.com/HodeTech/Yorunge/commit/678311e), [a507cc5](https://github.com/HodeTech/Yorunge/commit/a507cc5) ve [60f89f3](https://github.com/HodeTech/Yorunge/commit/60f89f3).
- Sonuç: İlk tur Sol/Luna, ikinci tur yeni Sol/Terra ajanlarıyla tamamlandı. Erken argüman kontrolü, çıktı konumu, POST sonrası SIGINT, süre kapısı, kapanış hatası, dosya yarışı, 402/403/429/502 ve bozuk encoding’de güvenli request kimliği sınandı. Son odaklı gerçek TLS paketi 28 geçti. Ruff, strict mypy ve belge denetimleri geçti.
- [PR #19](https://github.com/HodeTech/Yorunge/pull/19) / `c5e130d` ile development’a teslim edildi. Nihai CI, paket ve performans kanıtı [epik kapanışında](../../research/p02-5-implementation-validation.md#development-merge-kapanışı).
- Kalan sınır: Canlı chat çağrısı yapılmadı. [Canlı pilot kaydı](../../research/p02-5-implementation-validation.md#canlı-evren-pilotu).
