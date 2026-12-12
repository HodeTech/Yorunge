---
id: P02-5e
phase: P02
status: verified
size: M
depends_on: [P02-5a, P02-4a, P02-4f]
capabilities: [C07, C13]
---
# P02-5e — Seçili Platform sürümüyle nesne tespiti

[Teslim planı](../p02-5-delivery-plan.md) ve [ADR-0036](../../decisions/0036-native-inference-admission-and-results.md).

## Kullanıcı sonucu ve mevcut eksik

Kullanıcı katalogdan açık model ve sürüm seçer, tek yerel görsel için tipli tespit alır. Katalog ve ağırlık indirmesi bugün predict yapmaz.

## Giren ve girmeyen kapsam

Tek yerel JPEG/PNG, seçili nesne tespiti modeli ve bounded multipart. URL, batch, araç entegrasyonu ve gateway vision_chat kapsam dışı.

## Bağımlılıklar ve kararlar

P02-4a/f model ve etiket çözüm kuralları development’ta. Ayrı model çıkarım anahtarı, doğru hedef ve tek gönderim için ADR-0036 onayı gerekir.

## Sözleşme ve uygulama sınırı

Görsel girdi normal dosyadan sınırlı alınır. Katalog GET’leri Platform anahtarıyla, POST yalnız aynı profile bağlı model çıkarım anahtarıyla gider. Tespit girdisi tam sürüme, cevap tipli kutu, sınıf ve skor modeline bağlanır.

## Kabul

Yanlış veya belirsiz etiket, görev çatışması ve eksik anahtar POST’a ulaşmaz. Symlink, uygunsuz dosya, bozuk biçim, limit aşımı ve yarış kontrollü hata. Multipart alanları ve tek POST, sürüm uyuşmazlığı ve bozuk tespit yanıtı sınanır. Açık detect kanıtında geçerli sıfır tespit başarıdır. Dosya adı ve gövde loga girmez.

## Doğrulama

Multipart wire contract, gerçek TLS ve süreç testi, no-clobber çıktı, limitte bellek/süre. Canlı koşullar [teslim planında](../p02-5-delivery-plan.md#canlı-kabul-ve-teslim-kanıtı).

## Teslim kaydı

- PR/commit: [f6c4d59](https://github.com/HodeTech/Yorunge/commit/f6c4d59), [e0c4968](https://github.com/HodeTech/Yorunge/commit/e0c4968) ve [902b4f5](https://github.com/HodeTech/Yorunge/commit/902b4f5).
- Sonuç: İki bağımsız inceleme turu ve 36 gerçek TLS/süreç testi tamamlandı. Görsel bayt ve raster sınırı aynı süreçte denendi. Aşılan boyut ağdan önce reddedildi. Çıktı yarışında mevcut dosya korundu.
- [PR #19](https://github.com/HodeTech/Yorunge/pull/19) / `c5e130d` ile development’a teslim edildi. Nihai CI, paket ve performans kanıtı [epik kapanışında](../../research/p02-5-implementation-validation.md#development-merge-kapanışı).
- Kalan sınır: Canlı Platform kabulü uygun model sürümü ve yetkili anahtar bekliyor. [Canlı pilot kaydı](../../research/p02-5-implementation-validation.md#canlı-evren-pilotu).
