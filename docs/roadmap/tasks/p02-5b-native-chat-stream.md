---
id: P02-5b
phase: P02
status: verified
size: M
depends_on: [P02-5a, P01-5b]
capabilities: [C06, C13]
---
# P02-5b — SSE metin akışı ve terminal

[Teslim planı](../p02-5-delivery-plan.md) ve [ADR-0036](../../decisions/0036-native-inference-admission-and-results.md).

## Kullanıcı sonucu ve mevcut eksik

Kullanıcı metin oluşurken parçaları görür ve kesik bağlantıyı tamamlanmış cevaptan ayırır. Mevcut StreamEvent v1 metin deltası taşımıyor.

## Giren ve girmeyen kapsam

Chat’in stream seçeneği ve eşdeğer sahipli Python akışı, SSE decoder ve v2 tipli çıktı. Yeniden bağlanma, uzaktan durdurma ve genel SSE proxy açılmaz.

## Bağımlılıklar ve kararlar

P02-5a tek gönderim hattı ve P01-5b akış altyapısı. ADR-0036, ADR-0018’in terminal ve iptal kurallarını yeni tüketiciye bağlar.

## Sözleşme ve uygulama sınırı

SSE adaptörü frame’leri decode eder. Ortak doğrulayıcı delta, sequence, sonuç/hata ve message EOF’u taşır. v1 codec ve diğer CLI komutları mevcut sözleşmesini korur.

## Kabul

Parçalanmış UTF-8, keep-alive, ayrı kullanım paketi, sonlandırma ve temiz EOF kabulü. Kayıp terminal, terminal sonrası veri, gizli değeri oluşturan parçalar ve limit aşımı başarısız. İlk delta geciken EOF’tan önce ulaşır. SIGINT, BrokenPipe ve Python erken kapanışı kaynağı kapatır ve ikinci POST açmaz.

## Doğrulama

Sabit SSE vektörleri, TLS loopback, kurulu ayrı CLI süreci ve v1 regresyonu. Bütçeler [teslim planında](../p02-5-delivery-plan.md#önerilen-kullanıcı-yüzeyi-ve-bütçe).

## Teslim kaydı

- PR/commit: [457f0d9](https://github.com/HodeTech/Yorunge/commit/457f0d9), [9d3110a](https://github.com/HodeTech/Yorunge/commit/9d3110a), [38f7925](https://github.com/HodeTech/Yorunge/commit/38f7925) ve [76ce0cc](https://github.com/HodeTech/Yorunge/commit/76ce0cc).
- Sonuç: Sol/Terra ve yeni Sol/Luna ile iki tur. Gerçek TLS ve süreç vakaları delta ile terminal arasındaki ayrımı, CR/LF/CRLF, kullanım, kullanıcı task’ı, sahiplik, ayrık credential parçaları, geç gelen EOF, SIGINT ve açık fakat dolu pipe’ı kapsadı. İkinci turdaki dokuz odaklı vaka, Ruff ve strict mypy geçti. Eski v1 taşıma ve codec seçkisi ayrıca yeşildi.
- [PR #19](https://github.com/HodeTech/Yorunge/pull/19) / `c5e130d` ile development’a teslim edildi. Nihai CI, paket ve performans kanıtı [epik kapanışında](../../research/p02-5-implementation-validation.md#development-merge-kapanışı).
- Kalan sınır: Canlı SSE, kullanım paketi ve kesilme davranışı pilotta gözlenmedi. [Canlı pilot kaydı](../../research/p02-5-implementation-validation.md#canlı-evren-pilotu).
