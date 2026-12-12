# Native EVREN çıkarımı

**Durum** P02-5’in metin, akış, embedding, rerank ve Platform nesne tespiti yolları [PR #19](https://github.com/HodeTech/Yorunge/pull/19) ile development’a teslim edildi. Yerel ve CI kabulü tamamlandı. Canlı EVREN kabulü açık. [ADR-0036](../decisions/0036-native-inference-admission-and-results.md) uygulanır. [Canlı pilot kaydı](../research/p02-5-implementation-validation.md#canlı-evren-pilotu).

## Metin

Modeli `yorunge models list --service evren-llm --task chat` ile bulun. Tam kimliği ve UTF-8 metin dosyasını verin:

```sh
yorunge inference chat --model-id MODEL_ID --prompt-file prompt.txt --max-tokens 128 --allow-unpriced
```

`--prompt-file -` pipe’dan UTF-8 okur. Adı `-` olan yerel dosya için `./-` kullanın. `--allow-unpriced`, o invocation sırasında bir ücret doğurabilen isteğe izin verir. `--max-tokens` 1–4096 üretim token’ı aralığındadır. Girdi ve kodlanmış JSON gövdesi ayrı ayrı 64 KiB ile sınırlıdır. İstekte tek kullanıcı mesajı ve `evren_tools=false` bulunur. Profil, LLM endpoint’i ve env kaynağı bir kez çözülür. Tam model kimliğini ve `chat` görevini aynı anahtarla okuduktan sonra en çok bir POST gönderilir. Ağ çağrıları ve yanıt tüketimi toplam 30 saniyelik monotonic deadline paylaşır.

```python
from yorunge.api import chat

result = chat("MODEL_ID", "Merhaba", max_tokens=128, allow_unpriced=True)
print(result.data.content)
```

`Result[ChatResult]` v1 içinde `profile`, `model_id`, `request_id`, `completion_id`, `content`, `finish_reason` ve `usage` bulunur. `request_id` sağlayıcının `X-Request-ID` başlığıdır. `completion_id` JSON üretim kimliğidir. Eksik metadata `null` kalır. Kullanım `prompt_tokens`, `completion_tokens` ve `total_tokens` alanlarından oluşur. Bilinen sayaçlar faturadan bağımsızdır. `length` doğrulanmış fakat üretim tavanına ulaşmış metni bildirir. Boş yanıt, farklı model, tool-call, gömülü hata ve bozuk JSON başarı sayılmaz.

`--output json` ve `--output ndjson` makine çıktısı verir. Tek başarılı chat çağrısı NDJSON’da bir v1 terminal sonuç olayıdır. `--result-out FILE` doğrulanmış JSON’u yeni bir dosyaya yazar. Hedef varsa ağ isteği yapılmadan durur. Başka bir yazıcı hedefi POST sonrasında alırsa dosya korunur ve `inference_output_conflict` alınır. Hata, çıkarımın tamamlandığını ve varsa sağlayıcı istek kimliğini bildirir. JSON/NDJSON sonucu stdout’ta da bulunur. Metin kipinde dosya yazıldığında kısa sonuç özeti gösterilir.

POST’un sonucu belirsizse `inference_uncertain` ve varsa doğrulanmış request kimliği gelir. HTTP mesajı tamamlandıysa ve gövde ile kimlik doğrulanabiliyorsa bağlantı temizliğinde oluşan taşıma hatasına rağmen sonuç kullanılabilir. Gönderimden sonra, makine çıktısı tamamlanmadan gelen SIGINT `inference_cancelled` olur ve varsa istek kimliğini korur. Başarılı JSON veya NDJSON terminal çıktısı tamamlandıktan sonra gelen SIGINT, çıktının başarı durumunu korur. Yerel kesinti sağlayıcıda iptal veya iade kanıtı vermez. [CLI hata kataloğu](cli-contract.md#p01-5-hata-kataloğu).

## Metni akışta almak

Aynı komuta `--stream` ekleyin. Metin kipi parçaları geldiğinde gösterir. Makine tüketicileri için `--output ndjson` her delta, terminal sonuç veya terminal hatayı tek UTF-8 JSON satırında verir. `--output json` ve `--result-out` yalnız doğrulanmış terminal sonucunu yazar. Başlamış metin akışı hata alırsa ekrandaki parçalar kısmi kalır.

```python
from yorunge.api import chat_stream

async def read_model() -> None:
    async with chat_stream(
        "MODEL_ID", "Merhaba", max_tokens=128, allow_unpriced=True
    ) as stream:
        async for event in stream:
            if event.event == "delta":
                print(event.payload.content, end="", flush=True)
            elif event.event == "result":
                print()
                print(event.payload.data.usage)
            else:
                raise event.payload.error()
```

P02-5b StreamEvent v2 kapalı anahtarları `schema_version=2`, `stream_id`, `sequence`, `operation_id=null`, `event` ve `payload` alanlarıdır. Yerel akış kimliği UUIDv4’tür. Sıra 1’den başlayıp kesintisiz ilerler. `delta` yükü yalnız `content`, `result` yükü aynı tipli `Result[ChatResult]` v1’dir. `error` güvenli hata zarfı ve `details.request_id` alanını taşır. Çıktı başlamadan önce oluşan hata stderr’deki tek hata zarfıdır. Başlamış NDJSON akışı başarısız olursa aynı akışta bir terminal hata bulunur. Stdout yazımı kesildiğinde güvenli hata stderr’e gider. Yazma kesintisi ile karşılaşan tüketici tam bir satır almış olsa bile süreç yerel kesinti kodu döndürebilir. Diğer komutların [v1 akış sözleşmesi](stream-results.md) aynıdır.

EVREN `text/event-stream` yanıtında akış başındaki tek UTF-8 BOM kabul edilir. Terminal için bitiş nedeni, `[DONE]` ve temiz HTTP mesaj sonu birlikte gerekir. Kesik mesaj, eksik terminal, terminalden sonraki payload ve model uyuşmazlığı hata verir. Toplam upstream gövde 2 MiB, tek frame 64 KiB, frame sayısı 8.192, görünen metin 128 KiB ve ağ süresi 30 s ile sınırlıdır. Kullanım paketi sağlayıcıdan istenir ve geldiğinde doğrulanır. Python akışını açan task okur ve kapatır. Tüketici kendi işini yaparken uzak çağrı süresi geçebilir. Sonraki okuma kalan süreyi denetler, çağıranın aradaki işine yapay bir task iptali göndermez. Erken Python context çıkışı kaynakları yerelde kapatır. İptal ve kapalı stdout yeni gönderim, provider stop veya iade başlatmaz.

## Embedding

`texts.json` UTF-8 JSON metin dizisidir. Örneğin `["birinci metin", "ikinci metin"]`. `--input-file -` stdin okur. Modeli `yorunge models list --service evren-llm --task embedding` ile bulun.

```sh
yorunge inference embed --model-id MODEL_ID --input-file texts.json --allow-unpriced --output json
```

Python karşılığı `api.embed(model_id, texts, allow_unpriced=True)`. Yanıtın `vectors` dizisi girdi sırasındadır. Her öğede 0 tabanlı `index` ve `values`, sonuçta ortak `dimension` vardır. En çok 12 metin ve vektör başına 4.096 bileşen kabul edilir. Sayılar sonlu, boyutlar eşit ve her girdi indeksi tekil olmalıdır. Sonuç seçilen katalog modelini gösterir. Sağlayıcı yanıtı model kimliği içeriyorsa bu kimlik seçimle birebir eşleşmelidir. Eksik, yinelenen veya aralık dışı indeks reddedilir. Metin kipi vektör adedi/boyutunu gösterir. Vektörleri almak için JSON/NDJSON veya `--result-out` kullanın.

## Rerank

`documents.json` UTF-8 JSON nesnesidir. Örneğin `{"query":"ağaç", "documents":["meşe", "kum"]}`. Modeli `yorunge models list --service evren-llm --task rerank` ile bulun.

```sh
yorunge inference rerank --model-id MODEL_ID --input-file documents.json --top-n 1 --allow-unpriced
```

Python karşılığı `api.rerank(model_id, query, documents, top_n=1, allow_unpriced=True)`. 1–64 belge kabul edilir. `top_n`, 1 ile gönderilen belge adedi arasındadır. Her belgenin skoru bütünüyle doğrulanır ve yerelde azalan skora göre sıralanır. Sağlayıcının sayısal hassasiyeti sıralamaya kadar korunur. Gerçekten eşit skorda düşük 0 tabanlı girdi indeksi önce gelir. Dönen skor JSON kayan nokta sayısıdır. `documents_scored` işlenen belge adedi, `results` ilk N adet `{index, score}` kaydıdır. Sonuç sağlayıcıdan yansıyan belge metnini içermez.

İki komut da aday başına ayrı çağrı açmadan, taze model görevi doğrulamasından sonra en çok bir POST gönderir. Girdi ve kodlanan JSON gövdesi 64 KiB, cevap ve çıktı 1 MiB, ortak ağ süresi 30 s ile sınırlıdır. Kullanım veya sağlayıcı request kimliği verilmezse bilinmiyor kalır. Dosya ve ücret onayı [metin çağrısıyla](#metin) aynıdır.

## Platform’da nesne tespiti

`yorunge models show --service evren-platform --model OWNER/SLUG --versions` ile sürüm etiketini bulun. EVREN’de nesne tespiti yaptığını doğruladığınız sürümü seçin. Seçili profilde `platform_key_env` ve `model_inference_key_env` ayrı anahtarlara bağlı olmalıdır. [Profil sözleşmesi](configuration.md).

```sh
yorunge inference predict --model OWNER/SLUG --version-tag TAG --task detect --image scene.png --allow-unpriced --output json
```

Python karşılığı `api.predict(model, version_tag, image_file, task="detect", allow_unpriced=True)`. Seçim aynı katalog kurallarını kullanır. Model ve sürüm listesi iki salt okunur GET ile çözülür, katalogdaki görev bilgisi seçimle çelişirse POST yapılmaz. No-clobber, ücret onayı, 30 s ağ süresi, 1 MiB JSON çıktı tavanı ve hata sözleşmesi [metin çağrısıyla](#metin) aynıdır.

Tek yerel normal JPEG veya PNG dosyası en çok 896 KiB ve 4.096 × 4.096 pikseldir. JPEG/PNG kapsayıcısı ve boyut başlığı ağdan önce doğrulanır. PNG chunk adları ve JPEG taramasının başvurduğu nicemleme tabloları da denetlenir. PNG sıkıştırma akışı, filtre kodları ve satır uzunlukları sınırlı tamponla denetlenir. Son piksel değerlerinin ve JPEG sıkıştırılmış görüntü içeriğinin çözümü uzak hizmete aittir. Çok kareli PNG ve başka formatlar kapsam dışıdır. İstemci multipart gövdesi en çok 1 MiB, güven eşiği 0,25, IoU eşiği 0,45 ve model giriş boyutu 640’tır. Uzak isteğe özgün dosya adı taşınmaz.

Sonuç seçilen model ve sürüm, yerel görsel boyutları, varsa sağlayıcının boyut ve süre alanları ile en çok 1.000 tespit taşır. Her tespitte sınıf adı, güven ve `xyxy` kutusu bulunur. Sağlayıcının koordinat birimi doğrulanmadığı için `coordinate_unit` null kalır. Sıfır tespit, katalog veya sonuç nesne tespiti görevini açıkça doğruladığında geçerli sonuçtur. Modelin o anda görünmesi çalıştırma izni veya tarifeyi doğrulamaz.
