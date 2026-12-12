# ADR-0036 — Native çıkarımda gönderim, maliyet ve sonuç

**Durum** Accepted. **Tarih** 2026-12-12. **İş** P02-5. Kullanıcı uygulamayı onayladı.

## Bağlam

P02-5, EVREN’e içerik gönderip ücret doğurabilen ilk native çıkarım yolunu açar. [ADR-0035](0035-catalog-reads-fixed-references-and-selection.md) katalog görünürlüğünü gözlem olarak tanımlar. [ADR-0017](0017-bounded-http-transport.md) etkili isteği tek denemeyle sınırlar. [ADR-0018](0018-stream-results-and-cancellation.md) tamamlanmış HTTP mesajı, tipli terminal ve yerel iptal kurallarını belirler. [ADR-0026](0026-explicit-unverified-transfer-attempts.md) transfer planları için ayrı bir maliyet ve onay sözleşmesidir. Çıkarımda sağlayıcının tahsilat tavanı, replay ve sonuç geri alma güvencesi belgelenmemiştir. Güncel kaynak karşılaştırması [kanıt kaydındadır](../research/evidence-register.md#12-aralık-p02-5-kaynak-yeniden-okuması).

## Karar önerisi

### Etki ve maliyet

- CLI’de her çağrıya açık `--allow-unpriced`, Python’da her çağrıya açık `allow_unpriced=True` gerekir. Bu seçim belirtilen hizmete, modele ve girdiye **bir** ücret doğurabilen POST gönderme iradesidir. Varsayılan kapalıdır. Kalıcı ayar, genel `--yes` ve etkileşimli prompt bu iradeyi vermez. Eksik onay veya geçersiz girdi yapılandırma/sır çözümü ve ağ öncesinde durur. Çağıran aynı komutu tekrar çalıştırmadan önce önceki isteğin işlenmiş olabileceğini görür.
- Gövde, öğe sayısı, üretim, yanıt, süre ve istek sayısı somut tavanlara tabidir. Bu tavanlar CR bütçesine çevrilmez. Güncel LLM katalog fiyatı, `free_until`, tepe çarpanı ve Platform kılavuzundaki fiyat bir quote veya tahsilat tavanı vermez. Kullanım sayacı ve fatura ayrı kalır. Parasal tavan gerektiren yürütme, sağlayıcı tarafından uygulanıp doğrulanabilen bir tavan bulunana kadar kapalıdır.
- Bir invocation tek profil/hedef ve credential snapshot’ıyla çalışır. Salt model keşfi ortak katalog kurallarını kullanır. Çıkarım POST’u gönderildikten sonra zaman aşımı, kesilme veya bozuk yanıt aynı isteği yeniden göndermez ve sonucu/ücreti belirsiz gösterebilir. Sağlayıcı request kimliği doğrulanabildiğinde korunur. Kimlik yoksa `null` kalır. Üretim kimliği, yerel akış kimliği ve sağlayıcı request kimliği farklı alanlardır. Yerel iptal uzak durdurma veya iade iddiası üretmez.
- Çağrının amacı kısa ömürlü sonuç üretmektir. İş/plan/journal kaydı açılmaz. Prompt, doküman, görsel, anahtar ve ham sağlayıcı gövdesi log veya state’e girmez. İstenen sonuç dosyası doğrulanmış çıktıdan no-clobber yayımlanır. Çıktı yazılamazsa hata, çıkarım çağrısının yapılmış olabileceğini korur.

### Görev, hedef ve çıktı

- LLM tarafında kullanıcı tam katalog kimliğini seçer. Aynı anahtar ve deadline altında taze model detayı tam kimlik ve `chat`, `embedding` veya `rerank` görevini doğrular. Otomatik model seçimi ve yönlendirilmiş modele geçiş yoktur. Metin girdisi tek kullanıcı mesajı, açık `max_tokens`, `evren_tools=false` ve yerel metinle sınırlıdır. Gömülü hata, boş ya da uyuşmayan sonuç kapalı hataya eşlenir. Kullanım veya request kimliği sağlayıcıda eksikse sonuçta bilinmiyor olarak taşınır.
- Görsel hat Platform katalog detayını ve sürüm etiketini tam eşleşmeyle çözer. Tek yerel JPEG/PNG ve nesne tespitiyle sınırlıdır. Çağıran EVREN’de nesne tespiti olarak doğruladığı sürümü açıkça seçer. Katalog kanıtı model ve sürüm bağını doğrular. Kaynak açık görev alanı sağlarsa çelişki POST’tan önce reddedilir. Başarıda sürüm kimliği ve nesne tespiti şeması doğrulanır. Model türü belirsizken gelen boş tahmin listesi başarı sayılmaz. Yalnız bu uç için seçili profilde ayrı ve açık `model_inference_key_env` önerilir. Katalog GET’leri mevcut Platform anahtarını, predict POST’u model çıkarım anahtarını `X-API-Key` başlığında kullanır. Anahtar türü önekten tahmin edilmez. İki anahtar aynı kayıtlı Platform hedefine bağlıdır. Tarayıcı oturumu, başka hizmet anahtarı veya başka hedef denemesi yoktur.
- JSON görevleri `Result` v1 ile tipli sonuç döner. Metin akışı için yalnız `inference chat --stream` komutu ve Python’daki eşdeğer çağrı, `StreamEvent` v2’nin çıkarıma özgü `delta`, `result` ve `error` olaylarını kullanır. `delta` yalnız görünen asistan metnini taşır. Terminalin `result` alanı yine somut `Result` v1’dir. Eski v1 olayları ve doğrulayıcısı kendi wire sözleşmesini korur. CLI metin ve NDJSON’da doğrulanmış parçaları verir. JSON ve isteğe bağlı sonuç dosyası yalnız doğrulanmış terminalde tamamlanır.
- SSE’de bitiş nedeni, `[DONE]` ve temiz HTTP mesaj sonu birlikte gerekir. Kullanım paketi doğrulanırsa taşınır. Bozuk frame, terminalden sonra payload veya kesilmiş mesaj terminal başarı üretmez. `length` sağlayıcının tamamlanmış protokol içindeki üretim sınırıdır ve kullanıcıya içerik kısıtıyla görünür. İsteğin kesilmesi ayrı hatadır. Buffer, event sayısı ve backpressure sınırlıdır. Yansıyan anahtar her kayıt ve birleşen deltalar üzerinden denetlenir. Terminal kontrol/biçim karakterleri metin görünümünde etkisizleştirilir.

## Değerlendirilen alternatifler

| Seçenek | Etkisi |
|---|---|
| Katalog fiyatından CR tavanı hesaplamak | Tokenizer, kabul anındaki fiyat, reasoning, tepe tarifesi, Platform fiyat bağlamı ve sağlayıcı tarafından uygulanacak tavan eksik. Sayısal limit güvenilir olmaz. |
| Yalnız fiyatı kesinleşen uçları açmak | Sağlayıcının tahsilat tavanı gelene kadar beş görev de kapalı kalır. |
| Upload planını ve journal’ı genellemek | Çıkarımda tekrar alınabilir sonuç veya belgeli replay yok. Kalıcı kayıt veri saklama ve toparlanma sözleşmesini genişletir. |
| Mevcut v1 olayına `delta` eklemek | Kapalı v1 ayrıştırıcısının sözleşmesini değiştirir. Yeni sürüm mevcut tüketicileri ve karmaşıklığı birbirinden korur. |

## Sonuçlar ve kabul

CLI ve Python aynı uygulama kurallarıyla bir gönderimi sınırlar. Ürün kararı, test hesabına girişe veya ücretli pilot çağrısına yetki vermez. 12 Aralık canlı LLM kabulü için kullanıcı gerekli harcamaya ayrıca izin verdi. Uygulama, pilotun beş görev kotasını ve görev başına tek gönderim kuralını korur. LLM pilotu için ayrı belirlenmiş parasal tavan yoktur. Platform görsel pilotu uygun model, Platform yetkisi ve model çıkarım anahtarı gerektirir. [Teslim planı](../roadmap/p02-5-delivery-plan.md) adımları, bütçeleri ve pilot durma koşullarını tanımlar.
