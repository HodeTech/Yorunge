# LLM ve çıkarım modülü

**Durum:** [P02-5](../roadmap/p02-5-delivery-plan.md) ile dört komut ve Python karşılıkları development’a teslim edildi ([PR #19](https://github.com/HodeTech/Yorunge/pull/19)). Yerel ve CI kabulü tamamlandı. Canlı EVREN kabulü açık. [Development kapanışı](../research/p02-5-implementation-validation.md#development-merge-kapanışı). [ADR-0036](../decisions/0036-native-inference-admission-and-results.md) Accepted. **Kapsam:** C06/C07/C15. **Faz:** P02–P04.

Metin/akış, embedding, rerank ve görsel çıkarım görevlerini hizmete uygun girdi/çıktı biçimiyle yürütür. OCR/ses gibi ileri servisler, model ve sözleşme desteği doğrulanınca aynı alana eklenir. Bu işlemler eğitim aracı kurulmasını gerektirmez.

**Girdi:** Görev, model, context ve doğrulanmış içerik. **Çıktı:** Göreve özel sonuç, provider request kimliği ve bilinen kullanım bilgisi. Haricî araç için öğretmen/judge modeli seçimi bu servis yetenekleriyle ilişkilendirilir; aracın kendi ağ davranışı ayrıca doğrulanır.

Akış; sıralama, bitiş nedeni, gömülü hata ve yarım yanıt için açık semantik taşır. Eksik üretim tam cevap olarak dönmez. Girdi, çıktı ve toplam süre sınırlıdır. Katalog okumaları ortak zaman bütçesini kullanır. Çıkarım POST’u yalnız açık onayla ve tek denemede yürütülür. Aynı hesabın anahtarları bağımsız kota havuzu sayılmaz.

Komutlar ve Python API aynı [çıkarım sözleşmesini](../reference/inference.md) kullanır. Yerel TLS kabulü geçerli ve bozuk JSON/SSE, hatalı model ve görev, ödeme ve kota engeli, kesilen akış, iptal, çıktı saflığı ve dosya yarışını kapsar.
