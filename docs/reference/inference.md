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
