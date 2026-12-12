---
id: P02-5b
phase: P02
status: in_review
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

Uygulama bu dalda. Bağımsız inceleme turları açık.
