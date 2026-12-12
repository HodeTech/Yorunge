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

`ee8fd1f` ağacındaki `-15` serisi 180 saniyelik kesintisiz düşük yük ön denetiminden sonra başladı. Başlangıç p95 değerleri yardım 26,43 ms, sürüm 23,08 ms, context 73,23 ms ve cache 118,90 ms. İşler, veri seti, ham akış ve indirme de kendi sayısal kapılarını geçti. Üç saniyelik süreç örnekleminde bu beş aşamada dış derleme/test yükü gözlenmedi. [Seri koşulları](evidence.md#p02-5-native15-conditions) · [Süreç gözlemi](evidence.md#p02-5-native15-host-observation).

Yüklemenin bütün sayısal kapıları geçti. İki kapasite vakasının yürütüldüğü sırada `rustc` üç örnekte gözlendi. Özgün rapor ayrı adla saklandı; güncel yükleme kapısı için yalnızca aynı kaynak ve sınırlarla izole yükleme ölçümü gerekir. [Başlangıç bütçesi](evidence.md#p02-5-reference-startup-15) · [İşler](evidence.md#p02-5-reference-jobs-15) · [Veri seti](evidence.md#p02-5-reference-datasets-15) · [Ham akış](evidence.md#p02-5-reference-raw-15) · [Çakışan yükleme](evidence.md#p02-5-reference-upload-15-overlap) · [İndirme](evidence.md#p02-5-reference-download-15).

Yalnızca yüklemeyi hedefleyen takip ön denetimi, 15 dakika boyunca tekrarlayan eşzamanlı derleme/test ve sanal makine yükü nedeniyle uygun ölçüm penceresi bulamadı. Yeni yükleme örneği oluşmadı. Dört güncel kaynak referansı (başlangıç, işler, veri seti, indirme) kendi doğrulayıcılarını geçti. CI isimleri ve referans sözleşmesinde 117 test geçti. Bu aşamada development PR’ı yükleme referansını bekliyordu.

Sonraki tekil yükleme koşusu 181,96 saniyelik düşük yük ön denetiminden sonra başladı. On iki vaka sayısal kapıları geçti. Üç saniyelik izleme sırasında 84 örneğin ikisinde dış yük gözlendi. `qemu-system-aarch64`, ölçümün 196,97. saniyesinde %98,6 CPU kullandı. Koşu ölçüm izolasyonunu sağlamadığı için zorunlu referans adı ayrılmış kaldı. [Özgün yükleme sonucu](evidence.md#p02-5-reference-upload-15-isolation-rejected) · [Süreç gözlemi](evidence.md#p02-5-native15-isolated-upload-conditions).

Kullanıcının bu koşuya özel talimatıyla düşük yük ön denetimi beklenmeden yükleme başlatıldı. Kaynak haritası, fixture’lar ve sayısal bütçeler korundu. Ayrı çalıştırılan 12 vaka geçti. En yüksek ek RSS üst sınırı 4.653.056 bayt, boyutlar arası üst sınır farkı 1.196.032 bayt ve en uzun vaka 67,82 saniye oldu. Dış derleme veya sanal makine etkinliği 85 host örneğinin 29’unda gözlendi. Bu referans, bu koşu için kullanıcının seçtiği makine koşullarındaki sayısal kabulü belgeler. [Yükleme referansı](evidence.md#p02-5-reference-upload-15) · [Süreç gözlemi](evidence.md#p02-5-native15-upload-host-conditions).

## PR ve CI

[PR #19](https://github.com/HodeTech/Yorunge/pull/19) development hedefli açıldı. [İlk core-checks koşusu](https://github.com/HodeTech/Yorunge/actions/runs/48943471127) üç ortamda da temiz mypy’nin SSE tip tanımındaki gereksiz `type: ignore` satırını reddetmesiyle statik adımda durdu. Test ve performans adımları bu koşuda başlamadı. `8ddcf63` bastırmayı kaldırdı. Önbelleksiz strict mypy ve ilgili 268 test yerelde geçti.

[Ayrı branch-policy koşusu](https://github.com/HodeTech/Yorunge/actions/runs/48943470931) iş oluşmadan `startup_failure` aldı. Depo public ve Actions politikasında açık bir kural yoktu. GitHub’ın 2 Aralık’ta yürürlüğe aldığı varsayılan politika bu tetikleyiciyi engelliyor. [GitHub değişiklik duyurusu](https://blog.github.com/changelog/2026-12-02-github-actions-will-block-pull-request-target-by-default-in-affected-public-repo/) · [GitHub güvenlik rehberi](https://docs.github.com/en/actions/reference/security/securely-using-pull_request_target).

Kullanıcı yalnız `.github/workflows/pr-policy.yml` için izin verdi. [Depo Actions politikası](https://github.com/HodeTech/Yorunge/settings/actions/policies) `30327` etkin ve yalnız bu dosyanın `pull_request_target` olayını kabul ediyor. API’den hem dosya kapsamı hem `development` dalının strict `offline-core` ve `branch-policy` zorunluluğu doğrulandı. Yeni kuralın ardından [branch-policy işi](https://github.com/HodeTech/Yorunge/actions/runs/48944793451/job/150537935767) başarıyla çalıştı.

## Temiz tip denetimi sonrası performans referansları

Tip denetimi düzeltmesi kaynak kapsamına girdiği için `-15` raporları geçmiş kayıt olarak korundu. `bbc1c84` üzerine alınan `-16` serisi, kullanıcının talimatı doğrultusunda mevcut makine yükünde başladı. Başlangıç, işler, veri seti, ham akış, yükleme ve indirme bütçeleri geçti. Başlangıç p95 değerleri yardım 39,60 ms, sürüm 29,13 ms, context 106,39 ms ve cache 135,99 ms. Üç saniyelik host örneklemesinde yükleme sırasında bir `node` örneği gözlendi. [Seri koşulları](evidence.md#p02-5-native16-conditions) · [Host örneklemesi](evidence.md#p02-5-native16-host-observation).

## PR incelemesinin takip düzeltmeleri

PR’daki otomatik inceleme bulguları bağımsız olarak doğrulandı. Yalnızca tam `-` argümanı stdin seçer. Başındaki tek UTF-8 BOM’a rağmen ilk SSE verisi korunur ve CR ile biten ilk olayın sonraki baytlar gelmeden okunduğu sınanır. Doğrulanmış HTTP sonucu bağlantı temizliği hatasından sonra kullanılabilir kalır. NDJSON terminali yazıldıktan sonra gelen SIGINT ikinci terminal üretmez. PNG chunk adı, JPEG taramasının nicemleme tablosu ve multipart alanlarının tekliği denetlenir. 197 hedefli sözleşme ve gerçek TLS testi geçti. [WHATWG SSE](https://html.spec.whatwg.org/multipage/server-sent-events.html#interpreting-an-event-stream) · [W3C PNG](https://www.w3.org/TR/png-3/#5Chunk-layout) · [ITU-T T.81 JPEG](https://www.w3.org/Graphics/JPEG/itu-t81.pdf#page=44).

Kısa anahtar yansıması hakkındaki iki bulguda aynı politika doğrulandı. Sekiz UTF-8 bayttan kısa değerler için [ADR-0017](../decisions/0017-bounded-http-transport.md) dinamik alanda tam eşitlik arar. JSON alanına veya birleştirilmiş metne tam olarak yansıyan kısa anahtar reddedilir.

Takip incelemesi, stdout baytlarının yazımı ile CLI durum kaydı arasındaki kesinti sınırını ayırdı. Bu sınırda stdout aynı terminali bir kez taşır ve süreç yerel kesinti bildirebilir. Durum kaydı tamamlandıktan sonraki SIGINT, yazılmış terminalin çıkış kodunu korur. Tek yanıt ve akış için iki sınır da dört regresyon vakasında doğrulandı.

## İnceleme sonrası kaynak referansları

Son kaynak `a6fa09a` ile `-17` serisinin altı sayısal kapısı geçti. Başlangıç p95 yardım 28,06 ms, sürüm 28,12 ms, context 92,51 ms ve cache 133,37 ms. Ölçüm kullanıcının seçtiği koşulla mevcut makine yükünde başladı. Üç saniyelik örneklemede işler ölçümü sırasında bir `rg` süreci görüldü. CI bu serinin kaynak bağlı referanslarını kullanır. [Seri koşulları](evidence.md#p02-5-native17-conditions) · [Host örneklemesi](evidence.md#p02-5-native17-host-observation).

## Linux görsel süreç bellek ölçümü

`efabf01` üzerindeki [Linux 3.11](https://github.com/HodeTech/Yorunge/actions/runs/48946765548/job/150544323210) ve [Linux 3.14](https://github.com/HodeTech/Yorunge/actions/runs/48946765548/job/150544323228) işleri, görsel süreç bellek testinde tek başarısızlık kaydetti. Her iki ortamda 13.482 test geçti. Linux’ta `ru_maxrss` başlatan sürecin fork/exec öncesi tepesini taşıyabiliyor. 220 MiB ayıran üst süreçle yapılan bağımsız deneyde eski sayaç 237.236.224 bayt, çalışan Python sürecinin `VmHWM` değeri 15.252 KiB gösterdi.

`f8ebbee` Linux’ta yürütülen sürecin `/proc/self/status` içindeki `VmHWM` değerini kullanır. macOS’ta yerel `ru_maxrss` kullanılır. Aynı 128 MiB ve 20 saniye sınırları uygulanır. 220 MiB ayıran üst süreçli Linux 3.11 ve 3.14 kapsayıcılarında gerçek TLS görsel testi geçti. Tepe değerleri sırasıyla 52.989.952 ve 58.691.584 bayt. macOS hedef testi de geçti. [Linux çekirdek sayaçları](https://docs.kernel.org/6.9/filesystems/proc.html).

Test dosyası da kaynak haritasına girdiği için `46c962c` üzerinde yeni `-18` serisi alındı. Altı sayısal bütçe geçti. Başlangıç p95 yardım 30,95 ms, sürüm 30,41 ms, context 102,12 ms ve cache 146,95 ms. Kullanıcının istediği şekilde mevcut makine yüküyle ölçüldü. Üç saniyelik gözlemde derleme ve sanal makine süreçleri görüldü. Zorunlu kaynak doğrulayıcıları bu seriyi okur. [Seri koşulları](evidence.md#p02-5-native18-conditions) · [Host örneklemesi](evidence.md#p02-5-native18-host-observation).

## PR #19 son inceleme düzeltmeleri

`9643581`, HTTPX’in gövde sonunda başlattığı kapanışın hatasını eksik HTTP mesajından ayırır. Normal mesaj sonu görüldüğünde, JSON ve SSE içerik ve kimlik denetimlerini tamamlayabilir. Kesilmiş mesajlar geçerli JSON veya `[DONE]` içerse de başarı sayılmaz. Sonuç dosyası yalnız doğrulanmış sonuç için oluşur. Aynı commit, tamamlanmış JSON çıktısından sonra gelen SIGINT’te başarı durumunu korur. Yazma sırasında kesinti ayrıdır. Her iki zamanlama tek yanıtlı ve akışlı JSON ve NDJSON ile sınandı. [HTTPX 0.28.1 yanıt yaşam döngüsü](https://github.com/encode/httpx/blob/0.28.1/httpx/_models.py) · [Çıkarım sözleşmesi](../reference/inference.md).

Çıkarım, görsel çıkarım, ortak HTTP taşıma ve yaşam döngüsü, CLI çıktı ve CI sözleşmelerine yönelik 463 test geçti. Ruff biçim ve lint denetimleri ile önbelleksiz mypy başarılı oldu.

`3fd4848` üzerindeki ilk `-19` serisinde veri seti, ham akış, yükleme ve indirme bütçeleri geçti. İlk başlangıç ölçümünde context ve cache p95’i hem adayda hem tabanda 200 ms sınırını aştı. İlk `jobs` ölçümü de süre sınırını aştı. Rust derleme, Vitest ve sanal makine süreçleri ölçümlerle çakıştı. [Seri koşulları](evidence.md#p02-5-native19-conditions) · [Host gözlemi](evidence.md#p02-5-native19-host-observation) · [İlk başlangıç ölçümü](evidence.md#p02-5-reference-startup-19-host-load-rejected) · [İlk jobs ölçümü](evidence.md#p02-5-reference-jobs-19-host-load-rejected).

Eşikleri değiştirmeden yalnız başlangıç ve `jobs` ölçümleri tekrarlandı. İkinci takipte `jobs` geçti. Sonraki başlangıç denemesinde aday cache p95’i 205,77 ms, taban p95’i 186,88 ms oldu. Ölçüm başında dış yük kısa süreliğine düştü ve ölçüm sırasında Node ve Vitest süreçleri geri döndü. Bu deneme tanı olarak saklandı. [Jobs referansı](evidence.md#p02-5-reference-jobs-19) · [Başlangıç denemesi](evidence.md#p02-5-reference-startup-19-retry-3) · [Host gözlemi](evidence.md#p02-5-native19-retry3-host-observation).

Son başlangıç ölçümü aynı kaynak ve eşiklerle geçti. Aday p95 değerleri yardım 23,40 ms, sürüm 23,10 ms, context 77,89 ms ve cache 121,26 ms. Üç saniyelik on örnekte eşzamanlı derleme veya test etkinliği gözlenmedi. Altı performans bütçesi geçti ve CI’ın kullandığı beş kaynak doğrulayıcısı son uygulama ağacıyla eşleşti. [Başlangıç referansı](evidence.md#p02-5-reference-startup-19) · [Ölçüm koşulları](evidence.md#p02-5-native19-retry4-conditions) · [Host gözlemi](evidence.md#p02-5-native19-retry4-host-observation).

## Linux 3.14 SIGINT regresyon testi

`b4c76f6` üzerindeki Linux 3.14 işinde 13.492 test geçti ve SSE süreç kesintisi testi bir kez başarısız oldu. Test, stdout’ta ilk delta satırını gördüğü anda SIGINT gönderiyordu. Süreç o sırada yazma çağrısını henüz tamamlamamış olabiliyordu. `8a3b614`, yazımı tamamlanmış delta senaryosunda çocuğun yazımı onaylamasını bekler. Ayrı senaryo, baytlar teslim edildikten sonra yazım henüz tamamlanmadan kesintiyi tetikler ve güvenli hata zarfının stderr’e ulaştığını doğrular. macOS Python 3.11 ve Linux arm64 Python 3.14.10 üzerinde 12 hedefli SIGINT ve boru testi geçti. [Linux CI kaydı](https://github.com/HodeTech/Yorunge/actions/runs/49009988810/job/150746708596) · [Çıktı sözleşmesi](../reference/inference.md#metni-akışta-almak).

Regresyon testi kaynak haritasına girdiği için `ac5a997` üzerinde yeni `-20` serisi alındı. Altı bütçe ilk denemede geçti ve CI’ın kullandığı beş kaynak referansı doğrulandı. Başlangıç p95 değerleri yardım 23,75 ms, sürüm 23,35 ms, context 74,04 ms ve cache 115,74 ms. Üç saniyelik gözlemde eşzamanlı derleme veya test etkinliği görülmedi. Çıkarım, HTTP, CLI ve CI sözleşmelerinin güncel seçkisinde 464 test geçti. [Seri koşulları](evidence.md#p02-5-native20-conditions) · [Host gözlemi](evidence.md#p02-5-native20-host-observation) · [Başlangıç referansı](evidence.md#p02-5-reference-startup-20).

## Development merge kapanışı

Kullanıcı [PR #19](https://github.com/HodeTech/Yorunge/pull/19)’u 12 Aralık 2026 23:04:52 Europe/Istanbul tarihinde [c5e130d](https://github.com/HodeTech/Yorunge/commit/c5e130db856458575e0ce2c27ca01ac43bcd29e6) ile `development` dalına birleştirdi. Merge parent’ları önceki `development` ucu `561fd23` ve PR ucu `bd3cbe0`. P02-5 ve P02-5a–e `verified`. Canlı EVREN kabulü [pilot kaydında](#canlı-evren-pilotu) açık.

Son PR koşusunda `offline-core` ve `branch-policy` geçti. Linux 3.11 ve 3.14’te 13.494 test geçti, 2 test atlandı. macOS 3.11’de 13.498 test geçti, 1 test atlandı. Üç ortamda wheel ve sdist temiz kurulumları geçti. Linux 3.11’de kurulu aktarım ölçümleri yükleme ve indirmede 12’şer başarılı vaka üretti. [Core CI](https://github.com/HodeTech/Yorunge/actions/runs/49014807826) · [Dal politikası](https://github.com/HodeTech/Yorunge/actions/runs/49014803178).

PR CI koşusunun dokuz özgün kurulum ve performans raporu kalıcı Git arşivine alındı. Linux başlangıç tanısında aday cache p95 200,26 ms ve taban 196,81 ms ölçüldü. Kayıt `diagnostic_budget_exceeded` olarak saklandı. Ham raporun SHA-256 değeri tanı makbuzu ile taban seçimi kaydında aynı. Kaynağa bağlı M5 `-20` başlangıç referansında aday cache p95 115,74 ms ile bütçe geçti. [Linux ham başlangıç](evidence.md#p02-5-ci49014807826-linux311-startup) · [Linux tanısı](evidence.md#p02-5-ci49014807826-linux311-startup-diagnostic) · [Taban seçimi](evidence.md#p02-5-ci49014807826-linux311-startup-baseline-selection) · [M5 referansı](evidence.md#p02-5-reference-startup-20).

`c5e130d` üzerindeki development koşusunda üç ortam ve `offline-core` geçti. Kurulu Linux yükleme ve indirme ölçümleri 12’şer başarılı vaka üretti. Linux başlangıç tanısı bu koşuda `passed`. Aday cache p95 150,84 ms ve taban 151,18 ms. Ham başlangıç, tanı makbuzu ve taban seçimi aynı rapor SHA-256 değerine bağlandı. Bu koşunun dokuz özgün kurulum ve performans raporu PR koşusundan ayrı arşivlendi. [Development CI](https://github.com/HodeTech/Yorunge/actions/runs/49020030523) · [Ham başlangıç](evidence.md#p02-5-ci49020030523-linux311-startup) · [Tanı makbuzu](evidence.md#p02-5-ci49020030523-linux311-startup-diagnostic) · [Taban seçimi](evidence.md#p02-5-ci49020030523-linux311-startup-baseline-selection) · [Kanıt indeksi](evidence.md#p02-5-ci49020030523-linux311-installation).
