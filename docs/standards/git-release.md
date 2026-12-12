# Git, inceleme ve yayın standardı

**Durum:** Etkin — dal/PR korumaları ve zorunlu CI; yayın kapıları ayrıca geçerli. [Canlı doğrulama kaydı](../research/branch-workflow-validation.md). **Tarih:** 2026-10-27.

## Dal modeli ve birleştirme

Kanonik geliştirme dalı ve GitHub varsayılanı `development`; release dalı büyük/küçük harfi korunarak `Master`'dır. `development` ilk kez `Master`'ın `6ec4b16` commit'inden oluşturulur. Yeni işler güncel `origin/development` üzerinden kısa ömürlü dallarda geliştirilir; kod, doküman, bağımlılık ve CI dahil bütün değişiklikler PR ile `development`'a girer.

`development` → `Master` aktarımı aynı depodan PR ile yapılır. Bu PR'ı ve release/yayın işlemlerini kullanıcı (`cemililik`) yürütür. Ajan development PR'larını kapsamı ve zorunlu kontrolleri uygunsa birleştirebilir; `Master`'ı kendiliğinden birleştirmez. Aynı hesapla çalışan ajan/kullanıcı GitHub tarafından ayırt edilemez; bu sınır ayrıca ajan yönergesiyle korunur.

Her iki aşamada **merge commit** kullanılır. Repo ayarında `allow_merge_commit=true`, `allow_squash_merge=false`, `allow_rebase_merge=false`; linear history kapalıdır. Commit kimlikleri ve PR birleşme noktaları korunur. Kalıcı dallar rebase/reset ile yeniden yazılmaz. `Master`'da release için yapılan sürüm düzeltmeleri PR ile `development`'a geri taşınır; normal aktarımda cherry-pick kullanılmaz. [ADR-0009](../decisions/0009-development-and-release-branches.md).

## Koruma ve CI sözleşmesi

İki dalda klasik branch protection kullanılır; bu ölçekte doğrudan kullanıcı bazlı `Master` yazma sınırı yeterlidir. PR zorunlu, çözülmemiş konuşma engeli etkin, force push/silme kapalı ve yönetici denetimi etkindir. Genel yönetici bypass veya PR bypass listesi tanımlanmaz. `Master` yazma listesi yalnız `cemililik`; diğer yöneticilerin ayar değiştirme yetkisini bu politika ortadan kaldırmaz.

Required check kimlikleri `offline-core` ve `branch-policy`, kaynak uygulama GitHub Actions'tır. `offline-core` format/lint/type, genel belge, offline test, build/temiz kurulum ve başlangıç bütçelerini uygular (yalnız belge değiştiren PR’larda native ölçümler ve tam suite hariç; aşağıdaki belge-only hat). PR'da GitHub'ın geçici birleşim sonucu test edilir. `branch-policy` yalnız güvenilen varsayılan dal commit'inden checkout yapar ve PR metadata'sını okur; PR head kodunu çalıştırmaz. `Master` hedefinde head dalının **aynı depodaki** `development` olması gerekir; fork'ta aynı adı kullanmak geçmez. Politika `edited` olayında da yeniden koşar; PR hedefi değişimi denetimsiz kalmaz.

PR #11 ile development’a alınan P01-6b’de `offline-core` adı korunarak Linux 3.11/3.14 ve macOS 3.11 tam uyumluluk işlerinin aggregate kapısı tanımlandı. Üç işin her biri başarılı olmalıdır; atlanan/iptal edilen hücre yeşil sayılmaz. Başlangıç/raw stream Linux 3.11'de seri ölçülür (belge-only PR’lar hariç); jobs için mevcut 200 ms referans kabulü güncel kaynağa bağlayan zorunlu kanıt kapısı çalışır. [Referansın donanım ve kapsamı](performance.md#kurulu-jobs-ve-raw-stream-ölçümü) Linux performans iddiasından ayrıdır. Bu tanım repo korumasını değiştirmez; gerçek son-head koşusu [P01 kabul kaydında](../research/p01-remaining-implementation-validation.md) ayrı doğrulanır.

Normal CI `development`/`Master` PR'larında, bu iki dala push'ta ve manuel çağrıda çalışır; feature push + PR için yinelenen tam koşu üretilmez. Token `contents: read`, süre ve concurrency sınırı taşır. Metadata kontrolü ayrı `pull_request_target` workflow'udur; token salt okunur, checkout açık `github.sha` ile güvenilen commit'e sabittir, PR kodu/artefaktı ve cache'i kullanılmaz.

12 Aralık 2026’da GitHub’ın public depolar için uyguladığı varsayılan `pull_request_target` engeli nedeniyle `branch-policy` iş başlamadan durdu. Kullanıcı onayıyla yalnız `.github/workflows/pr-policy.yml` dosyasına uygulanan Actions politikası `30327` etkinleştirildi. Bu politika mevcut `pull_request_target` olayına izin verir. Betik güvenilen taban dalından alınır ve workflow salt okuma token’ı kullanır. [GitHub değişiklik duyurusu](https://blog.github.com/changelog/2026-12-02-github-actions-will-block-pull-request-target-by-default-in-affected-public-repo/) · [Uygulama kaydı](../research/p02-5-implementation-validation.md#pr-ve-ci).

Workflow bağımlılıklarının sabitlemesi tam değildir. GitHub Actions değişebilir etiketle (`actions/checkout@v4`, `actions/setup-python@v7`, `actions/upload-artifact@v4`), `uv` tam sürümle (`uv==0.11.2`) ama paket hash'i olmadan sabitlenir; proje bağımlılıkları `uv sync --frozen` ile `uv.lock` hash'lerine bağlıdır. Tam commit SHA ile sabitleme ayrı bir sertleştirme maddesidir ve P02-3 PR'ında (#15) yapılmadı: SHA'lar çevrimdışı çözülemez ve uydurulmaz. Risk `contents: read` token'ı, `persist-credentials: false` checkout'ları ve workflow'larda `secrets` kullanılmamasıyla azaltılır; kapatılmış sayılmaz.

Başlık/gövde düzenlemesi devam eden kaynak doğrulamasını iptal etmez. Yalnız `pull_request/edited`, base değişimi yok ve body/title değişimi tanımlıysa ayrı `-metadata` concurrency grubu kullanılır. Buna rağmen **her uygun olayda üç gerçek compatibility hücresi ve sabit adlı offline-core** çalışır; metadata için skip veya başarılı audit kısayolu yoktur. Aggregate failure/cancelled/skipped hücreyi reddeder ve startup receipt/baseline çıktısını zorunlu tutar (belge-only kümede üç hücre de `docs_only=true` iddiasında birleşmelidir ve startup çıktısı istenmez). Yeni commit, base retarget, push/manual ve boş/bilinmeyen edit payload’ı source grubundadır. `branch-policy` edited olayını güvenilen kaynakla denetler; token izinleri genişletilmez.

PR #12’deki önceki metadata-only optimizasyonunda head API’si başarılı offline-core gösterirken GitHub merge kutusu required check’i Expected olarak beklemeyi sürdürdü. Checkout SHA’sı ile check_run.head_sha ayrı okunur; fakat check’in doğru head/app/PR ile SUCCESS ve isRequired=true olması **native merge kabulünü tek başına kanıtlamaz**. Bu nedenle dinamik core-metadata/skip tasarımı geri çekildi. Sabit aggregate adı ve gerçek üçlü doğrulama daha fazla CI çalıştırır; source concurrency korumasını ve fail-closed kalite kapısını korur. Son PR kabulünde gerçek başlık/gövde edit’inden sonra üç hücre, required check ve merge kutusu birlikte doğrulanır; API rollup başarısı tek başına yeterli sayılmaz. [Düzeltme ve native kanıt kaydı](../research/p02-0-implementation-validation.md#sonar-ve-native-merge-kapısı-takibi).


**Belge-only hat ([ADR-0034](../decisions/0034-ci-duration-docs-lane-and-parallel-suite.md)).** Hücreler, iş adları ve `offline-core` aynıdır; atlanan iş yoktur. Hedef dalın `scripts/ci_changes.py` kopyası değişiklik kümesini sınıflandırır: yalnız `development`’a açılan bir `pull_request`ın dosyalarının hepsi belgeyse (kökte `README`/`CHANGELOG`/`CONTRIBUTING`/`AGENTS`/`CLAUDE`/`SECURITY`/`CODE_OF_CONDUCT` `.md`, `docs/`, `.agents/`) her hücre statik kontrolleri, dağıtım doğrulamasını ve belgeye başvuran testleri koşturur; yalnız kod bağlı native ölçümler (startup tanısı, raw stream, native upload/download) atlanır; beş referans doğrulayıcı Linux 3.11’de koşar. Boş küme, `Master` hedefi, push, manuel çağrı, sınıflandırıcının yokluğu ya da bozukluğu ve belge olmayan her yol tam koşuyu seçer. Geçit üç hücrenin aynı `docs_only` iddiasını ister. Merge kutusundaki “Expected” riski nedeniyle ilk gerçek belge-only PR’da `offline-core` ve merge düğmesi kullanıcı tarafından birlikte doğrulanır; API başarısı tek başına yeterli sayılmaz. Tam suite her hücrede `pytest -n <vCPU − 1> --dist loadfile` ile koşar.

`development` required check'leri strict'tir: özellik dalı güncel tabanla sınanır. `Master` check'leri loose'tur: iki uzun ömürlü dal arasında her release merge commit'ini salt soy ağacı için geri taşıma zorunluluğu yaratılmaz. Master aktarım PR'ları kullanıcı tarafından tek tek ele alınır; taban değişmişse kontroller yeniden çalıştırılır. PR'ın oluşturulduğu/güncellendiği anın birleşim sonucu test edilir; loose ayar eşzamanlı PR'lar için merge queue garantisi vermez.

Şimdilik zorunlu onay sayısı **0**'dır; PR ve CI zorunluluğu devam eder. Tek yazma yetkilisinin kendi PR'ını onaylayamaması nedeniyle 1 review şartı kurulmaz. İkinci bağımsız yazma yetkilisi geldiğinde 1 onay, stale approval iptali ve sahiplik gereksinimleri yeniden değerlendirilir.

## İlk kurulum sırası

İlk uygulama commit'i `bb67b3a`, dal politikası benimsenmeden önce `Master` tabanlı `feat/offline-core` dalında hazırlanmıştır. Bu mevcut çalışma korunur; `development`'a doğrudan taşımak yerine ilk PR'a dahil edilir. Bu taban istisnası yeni geliştirmeler için emsal değildir.

İlk PR'da `offline-core` gerçek koşusu doğrulandı, bu check ile development koruması açıldı ve PR merge commit ile alındı. Ardından varsayılan dal `development` yapıldı. Güvenilen metadata workflow'u varsayılan dala yerleştikten sonra PR #2'de `branch-policy` koşusu görüldü ve bu check de iki dalda zorunlu hale getirildi. Böylece henüz var olmayan check ilk kurulumu kilitlemedi. `Master` içeriği kurulum sırasında ilerletilmedi; ilk release aktarımını kullanıcı yapar. Gerçek koşular ve ayar geri okuması [canlı kayıttadır](../research/branch-workflow-validation.md).

Canlı ayarlar API'den geri okunarak; merge commit'in iki parent'ı, PR hedefi ve gerçek Actions sonuçlarıyla doğrulanır. Belge tek başına bu ayarların uygulanmış olduğuna kanıt değildir.

Commit türleri `docs`, `feat`, `fix`, `test`, `refactor`, `perf`, `build`, `ci`, `chore` gibi açık amaç taşır. PR problemi, kullanıcı sonucunu, sözleşme/uyumluluk etkisini ve gerçek kontrolleri anlatır. Reviewer davranış doğruluğu, kullanıcı kolaylığı, kaynak bütçesi ve toparlanmaya öncelik verir.

## Yayın kapısı

İlk sürümden önce paket metadata'sı, MIT bildirimi, tekrar üretilebilir build, sır/veri dışlama, destek matrisi, kullanıcı komutları ve anlamlı test/performans sonuçları gerekir. `Unreleased` veya accepted ADR yayın değildir. Tag/build ile paket yayımlama ayrı işlemlerdir; bir dosya oluşturma görevi dış yayımlamayı otomatik kapsamaz.

[SECURITY.md](../../SECURITY.md) ana özel bildirim kanalını ve doğrudan özel yedek kanalı kullanılabilirlik doğrulama tarihiyle sunmalıdır. Kapalı veya doğrulanmamış kanal ilk yayının açık engelidir; yalnız bağlantı eklenmesi kabul kanıtı değildir.

SemVer kamuya açık CLI/config/Python/adaptör sözleşmelerini kapsar. Breaking değişiklik açıklama, migration ve deprecation politikasıyla sunulur. Haricî araç sürümleri uyumluluk matrisiyle kaydedilir; kullanıcı ortamı sessizce güncellenmez.

Bağımlılık ve devralınan kod kendi lisans/NOTICE gereğini korur. Yörünge'nin MIT lisansı başka projenin kodunu kendiliğinden yeniden lisanslamaz. Referans projelerden biçim ve ilke öğrenilir; proje özelindeki sahiplik/branch/CI kuralları kopyalanmaz.

`docs/analysis/private/` yayın girdisi değildir. Gitignore kaydı tek başına paket/site aracının dışlamasını garanti etmez; build, doküman yayını ve kaynak arşivi kontrolleri bu dizinin ve içeriğinin çıktıya girmediğini ayrıca doğrular. İlk gerçek üretimde hem girdi dosya listesi hem sdist/wheel üye listeleri, açılmış paket içeriği ve site/doküman çıktı ağacı incelenir; yolun yeniden adlandırılması içerik dışlama yerine geçmez. Sonuç, üretilen artefaktın kimliği/hash'iyle kaydedilir; henüz build yokken bu kontrol geçmiş sayılmaz. Özel arşiv dosyaları force-add ile eklenmez.
