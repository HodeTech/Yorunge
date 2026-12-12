# Native EVREN çıkarımı

**Durum** P02-5a metin çağrısı yerel ve TLS loopback kabulünden geçti. [ADR-0036](../decisions/0036-native-inference-admission-and-results.md) uygulanır.

## Metin

Modeli `yorunge models list --service evren-llm --task chat` ile bulun. Tam kimliği ve UTF-8 metin dosyasını verin:

```sh
yorunge inference chat --model-id MODEL_ID --prompt-file prompt.txt --max-tokens 128 --allow-unpriced
```

`--prompt-file -` pipe’dan UTF-8 okur. `--allow-unpriced`, o invocation sırasında bir ücret doğurabilen isteğe izin verir. `--max-tokens` 1–4096 üretim token’ı aralığındadır. Girdi ve kodlanmış JSON gövdesi ayrı ayrı 64 KiB ile sınırlıdır. İstekte tek kullanıcı mesajı ve `evren_tools=false` bulunur. Profil, LLM endpoint’i ve env kaynağı bir kez çözülür. Tam model kimliğini ve `chat` görevini aynı anahtarla okuduktan sonra en çok bir POST gönderilir. Ağ çağrıları ve yanıt tüketimi toplam 30 saniyelik monotonic deadline paylaşır.

```python
from yorunge.api import chat

result = chat("MODEL_ID", "Merhaba", max_tokens=128, allow_unpriced=True)
print(result.data.content)
```

`Result[ChatResult]` v1 içinde `profile`, `model_id`, `request_id`, `completion_id`, `content`, `finish_reason` ve `usage` bulunur. `request_id` sağlayıcının `X-Request-ID` başlığıdır. `completion_id` JSON üretim kimliğidir. Eksik metadata `null` kalır. Kullanım `prompt_tokens`, `completion_tokens` ve `total_tokens` alanlarından oluşur. Bilinen sayaçlar faturadan bağımsızdır. `length` doğrulanmış fakat üretim tavanına ulaşmış metni bildirir. Boş yanıt, farklı model, tool-call, gömülü hata ve bozuk JSON başarı sayılmaz.

`--output json` ve `--output ndjson` makine çıktısı verir. Tek başarılı chat çağrısı NDJSON’da bir v1 terminal sonuç olayıdır. `--result-out FILE` doğrulanmış JSON’u yeni bir dosyaya yazar. Hedef varsa ağ isteği yapılmadan durur. Başka bir yazıcı hedefi POST sonrasında alırsa dosya korunur ve `inference_output_conflict` alınır. Hata, çıkarımın tamamlandığını ve varsa sağlayıcı istek kimliğini bildirir. JSON/NDJSON sonucu stdout’ta da bulunur. Metin kipinde dosya yazıldığında kısa sonuç özeti gösterilir.

Hata kodları [CLI kataloğunda](cli-contract.md#p01-5-hata-kataloğu). POST’un sonucu belirsizse `inference_uncertain` ve varsa doğrulanmış request kimliği gelir. Gönderim sınırından sonraki SIGINT `inference_cancelled` olur ve varsa istek kimliğini korur. Yerel kesinti sağlayıcıda iptal veya iade kanıtı vermez.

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

P02-5b StreamEvent v2 kapalı anahtarları `schema_version=2`, `stream_id`, `sequence`, `operation_id=null`, `event` ve `payload` alanlarıdır. Yerel akış kimliği UUIDv4’tür. Sıra 1’den başlayıp kesintisiz ilerler. `delta` yükü yalnız `content`, `result` yükü aynı tipli `Result[ChatResult]` v1’dir. `error` güvenli hata zarfı ve `details.request_id` alanını taşır. Çıktı başlamadan önce oluşan hata stderr’deki tek hata zarfıdır. Başlamış NDJSON akışı başarısız olursa aynı akışta bir terminal hata bulunur. Diğer komutların [v1 akış sözleşmesi](stream-results.md) aynıdır.

EVREN `text/event-stream` yanıtında terminal için bitiş nedeni, `[DONE]` ve temiz HTTP mesaj sonu birlikte gerekir. Kesik mesaj, eksik terminal, terminalden sonraki payload ve model uyuşmazlığı hata verir. Toplam upstream gövde 2 MiB, tek frame 64 KiB, frame sayısı 8.192, görünen metin 128 KiB ve ağ süresi 30 s ile sınırlıdır. Kullanım paketi sağlayıcıdan istenir ve geldiğinde doğrulanır. Python akışını açan task okur ve kapatır. Tüketici kendi işini yaparken uzak çağrı süresi geçebilir. Sonraki okuma kalan süreyi denetler, çağıranın aradaki işine yapay bir task iptali göndermez. Erken Python context çıkışı kaynakları yerelde kapatır. İptal ve kapalı stdout yeni gönderim, provider stop veya iade başlatmaz.
