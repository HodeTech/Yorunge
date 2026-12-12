from collections.abc import Sequence
from typing import Literal

ErrorCode = Literal[
    "inference_uncertain",
    "inference_cancelled",
    "inference_output_conflict",
    "inference_payment_required",
    "inference_output_exists",
    "inference_output_failed",
    "inference_output_uncertain",
    "upload_plan_not_found",
    "upload_plan_not_valid",
    "upload_capacity_exceeded",
    "upload_limit_exceeded",
    "upload_duplicate_content",
    "approval_required",
    "input_unsupported",
    "input_invalid",
    "input_changed",
    "input_budget_exceeded",
    "execution_timeout",
    "plan_not_found",
    "plan_not_valid",
    "plan_capacity_exceeded",
    "invalid_request",
    "invalid_config",
    "invalid_recipe",
    "invalid_plan",
    "file_unreadable",
    "profile_not_found",
    "unsupported_combination",
    "tool_unavailable",
    "credential_unavailable",
    "invalid_credential",
    "invalid_service_target",
    "state_invalid",
    "state_busy",
    "state_repair_required",
    "state_write_failed",
    "state_unsupported",
    "state_changed",
    "credential_revision_exhausted",
    "state_restore_unsupported",
    "config_exists",
    "config_conflict",
    "config_busy",
    "config_write_failed",
    "config_write_uncertain",
    "config_unsupported",
    "capability_expired",
    "capability_capacity_exceeded",
    "operation_not_found",
    "operation_conflict",
    "operation_lease_lost",
    "operation_fence_exhausted",
    "operation_capacity_exceeded",
    "operation_uncertain",
    "continuation_not_possible",
    "continuation_remote_changed",
    "plan_in_use",
    "transport_timeout",
    "transport_failed",
    "remote_access_denied",
    "remote_rate_limited",
    "remote_failed",
    "invalid_response",
    "model_not_visible",
    "model_ambiguous",
    "model_task_mismatch",
    "model_not_addressable",
    "stream_interrupted",
    "request_cancelled",
    "output_closed",
    "output_write_failed",
    "dataset_limit_exceeded",
    "dataset_timeout",
    "manifest_invalid",
    "manifest_output_exists",
    "manifest_write_failed",
    "manifest_write_uncertain",
    "manifest_mismatch",
    "download_target_invalid",
    "download_output_exists",
    "download_partial_unverified",
    "download_busy",
    "download_limit_exceeded",
    "download_integrity_mismatch",
    "download_incomplete",
    "download_write_failed",
    "download_write_uncertain",
    "dataset_version_not_found",
    "dataset_version_not_frozen",
    "dataset_version_changed",
    "dataset_version_missing",
    "binding_invalid",
    "binding_output_exists",
    "binding_write_failed",
    "binding_write_uncertain",
]

MESSAGES: dict[ErrorCode, str] = {
    "upload_plan_not_found": "Upload planı bulunamadı. Yerel upload listesini inceleyin.",
    "upload_plan_not_valid": (
        "Upload planının güncel içerik, yetki, tutar veya onay bağı geçersiz. Kaydı inceleyin."
    ),
    "upload_capacity_exceeded": (
        "Kalıcı upload kapasitesi doldu. Geçmiş korunur; yeni gönderim başlatılmadı."
    ),
    "upload_limit_exceeded": (
        "Upload çağrısının istek veya byte bütçesi doldu. "
        "Kaydı inceleyin; otomatik tekrar yapmayın."
    ),
    "upload_duplicate_content": (
        "Aynı içerikli farklı dosya adları bu Platform upload yolunda desteklenmiyor. "
        "Uzak istek yapılmadı. Manifestteki sha256 değerlerinden tekrarlayan adları bulun; "
        "istediğiniz dosyalar için ayrı bir klasör ve yeni manifest hazırlayın."
    ),
    "dataset_limit_exceeded": (
        "Yerel veri taraması veya rapor boyutu sınırı aşıldı. Daha dar bir klasör seçin."
    ),
    "dataset_timeout": (
        "Yerel veri denetiminin 30 saniyelik bütçesi doldu. Daha dar bir klasör seçin."
    ),
    "manifest_invalid": (
        "Manifest biçimi veya bütünlüğü geçersiz. Kaynağı denetleyip yeni bir manifest üretin."
    ),
    "manifest_output_exists": (
        "Manifest hedefi zaten var. Dosya korunuyor; yeni ve kullanılmamış bir hedef seçin."
    ),
    "manifest_write_failed": ("Manifest yayınlanamadı. Dosya izinlerini ve diski kontrol edin."),
    "manifest_write_uncertain": (
        "Manifest hedefi oluşmuş olabilir. İstenen hedefi inceleyin; otomatik tekrar yapmayın."
    ),
    "manifest_mismatch": (
        "Klasörün dosya adları veya içeriği manifestle eşleşmiyor. Değişiklikleri inceleyin."
    ),
    "download_target_invalid": (
        "İndirme hedefi geçersiz. Hedef dizinin var olduğunu ve yeni, geçerli bir dosya adı "
        "verdiğinizi kontrol edin."
    ),
    "download_output_exists": (
        "İndirme hedefi zaten var. Dosyaya dokunulmadı; yeni ve kullanılmamış bir hedef seçin."
    ),
    "download_partial_unverified": (
        "Hedef dizinde doğrulanamayan bir yarım indirme izi var. Hiçbir dosyaya dokunulmadı; "
        "dizindeki .yorunge-download- dosyalarını inceleyin, başka bir hedef seçin ya da iz "
        "bu aracın kendi yarım dosyasıysa --no-resume ile yeniden çalıştırın."
    ),
    "download_busy": (
        "Aynı hedef için başka bir indirme sürüyor. Hiçbir dosyaya dokunulmadı; bitmesini bekleyin."
    ),
    "download_limit_exceeded": "İndirme 1 GiB sınırını aştı. Hedef oluşturulmadı.",
    "download_integrity_mismatch": (
        "İndirilen içeriğin SHA-256 özeti beklenenle eşleşmedi. Hedef oluşturulmadı; "
        "--sha256 değerini kontrol edin."
    ),
    "download_incomplete": (
        "İndirme tamamlanmadan kesildi. Komutu yeniden çalıştırın; "
        "uygunsa kaldığı yerden devam eder."
    ),
    "download_write_failed": (
        "İndirme yazılamadı. Hedef oluşturulmadı; disk, izinler ve hedef dizini kontrol edin."
    ),
    "download_write_uncertain": (
        "İndirilen dosya yayınlanmış olabilir. İstenen hedefi inceleyin; otomatik tekrar yapmayın."
    ),
    "dataset_version_not_found": (
        "Veri sürümü bulunamadı. Veri seti kimliğini ve sürüm etiketini kontrol edin."
    ),
    "dataset_version_not_frozen": (
        "Veri sürümü dondurulmamış; değişmez bağ üretilmedi. Sürümü Platform'da dondurun."
    ),
    "dataset_version_changed": (
        "Bağlı veri sürümü değişmiş. Değişen alanlar için --output json kullanın; "
        "bağı kullanmadan önce inceleyin."
    ),
    "dataset_version_missing": (
        "Bağlı veri sürümü uzakta artık yok; referans geçerliliğini yitirdi."
    ),
    "binding_invalid": (
        "Sürüm bağı dosyası geçersiz. Dosya, yazıldığı gibi bayt bayt aynı olmalıdır "
        "(satır sonu dönüşümü, düzenleme veya kırpma bozar); bozulmadığını kontrol edin."
    ),
    "binding_output_exists": (
        "Sürüm bağı hedefi zaten var. Dosyaya dokunulmadı; yeni ve kullanılmamış bir hedef seçin."
    ),
    "binding_write_failed": (
        "Sürüm bağı yazılamadı. Hedef oluşturulmadı; disk, izinler ve hedef dizini kontrol edin."
    ),
    "binding_write_uncertain": (
        "Sürüm bağı yayınlanmış olabilir. İstenen hedefi inceleyin; otomatik tekrar yapmayın."
    ),
    "inference_uncertain": (
        "Çıkarım isteği işlenmiş ve ücretlenmiş olabilir. Otomatik tekrar yapılmadı."
    ),
    "inference_cancelled": (
        "Yerel çıkarım çağrısı bırakıldı. Uzak istek işlenmiş ve ücretlenmiş olabilir."
    ),
    "inference_output_conflict": (
        "Sonuç dosyası çağrı sırasında başka bir yazıcı tarafından alındı. "
        "Çıkarım tamamlandı; mevcut dosyaya dokunulmadı."
    ),
    "inference_payment_required": "Hizmet ödeme veya kredi nedeniyle çıkarımı reddetti.",
    "inference_output_exists": "Sonuç dosyası zaten var. Yeni bir dosya adı seçin.",
    "inference_output_failed": (
        "Sonuç dosyası yazılamadı. İzinleri ve diski kontrol edin. "
        "Çıkarım yapılmış olabilir; yeniden göndermeden önce durumu inceleyin."
    ),
    "inference_output_uncertain": (
        "Çıkarım sonucu dosyaya yazılmış olabilir. Önce hedef dosyayı inceleyin."
    ),
    "transport_timeout": "Ağ çağrısının süre bütçesi doldu. Sonucu inceleyin; otomatik tekrar yok.",
    "transport_failed": "Ağ bağlantısı veya güvenli taşıma tamamlanamadı. Hedefi kontrol edin.",
    "remote_access_denied": "Uzak hizmet erişimi reddetti. Seçili hizmet kimliğini kontrol edin.",
    "remote_rate_limited": "Uzak hizmet istek sınırına ulaşıldı. Bekleyip durumu inceleyin.",
    "remote_failed": "Uzak hizmet beklenen isteği tamamlamadı. Sonucu inceleyin.",
    "invalid_response": "Yanıt beklenen biçim, içerik veya boyut koşullarını karşılamıyor.",
    "model_not_visible": "Model veya sürüm bu anahtara görünmüyor; kesin yokluk kanıtı değildir.",
    "model_ambiguous": "Bu etiketle birden fazla sürüm eşleşti; seçim yapılmadı.",
    "model_task_mismatch": "Model beklenen görevle eşleşmiyor. Görev değerini ve modeli inceleyin.",
    "model_not_addressable": "Modelin sahip adı yok; owner/slug ile adreslenemez.",
    "stream_interrupted": "Yanıt akışı doğrulanmış terminal sonuç olmadan kesildi.",
    "request_cancelled": "Yerel çağrı veya izleme bırakıldı. Bu, uzak işin iptal kanıtı değildir.",
    "output_closed": "Çıktı alıcısı kapandı. Kayıtlı işin sonucu değiştirilmedi.",
    "output_write_failed": "Sonuç çıktısı teslim edilemedi. Kayıtlı sonucu inceleyin.",
    "operation_not_found": "Kayıtlı iş bulunamadı. Yerel iş listesini inceleyin.",
    "operation_conflict": "İşin mevcut durumu bu geçişe izin vermiyor; yeniden gönderim yok.",
    "continuation_not_possible": (
        "Devam bu işten şu an hazırlanamıyor. Nedenler için resume raporunu inceleyin."
    ),
    "continuation_remote_changed": (
        "Uzak durum devam planı hazırlandıktan sonra değişti; istek gönderilmedi. "
        "Yeniden hazırlayın."
    ),
    "operation_lease_lost": (
        "İşin sahipliği veya lease geçerliliği kaybedildi; yeniden göndermeyin."
    ),
    "operation_fence_exhausted": "İş sahipliği sayacı doldu; geçmişi koruyarak inceleyin.",
    "operation_capacity_exceeded": (
        "İş geçmişi kotası dolu. Kayıtları silmeden sınır türünü inceleyin."
    ),
    "operation_uncertain": (
        "İş gönderilmiş olabilir; yerel kaydı ve aynı işi uzlaştırın, yeniden göndermeyin."
    ),
    "plan_in_use": "Plan bir operation geçmişine bağlı; unutulamaz ve işi iptal etmez.",
    "approval_required": "Açık onay gerekli. İşlem için gereken onay seçimini verin.",
    "input_unsupported": (
        "Bu ortam güvenli yerel dosya erişimini desteklemiyor. "
        "Desteklenen macOS/Linux yerel disk ortamını kullanın."
    ),
    "input_invalid": (
        "Girdi yolu veya dosya geçersiz. Kökü ve normal dosya koşullarını kontrol edin."
    ),
    "input_changed": (
        "Dosya veya kök değişti. Etkin yazıcıları durdurun; güncel girdileri yeniden denetleyin."
    ),
    "input_budget_exceeded": (
        "Yerel girdi dosya sayısı, boyut veya okuma bütçesini aşıyor. "
        "Komut sınırlarını inceleyip daha dar bir girdi hazırlayın."
    ),
    "execution_timeout": (
        "Hazırlık, doğrulama veya aktarım süre bütçesi doldu. "
        "Kaydı inceleyin; otomatik tekrar yapmayın."
    ),
    "plan_not_found": "Kayıtlı plan bulunamadı. Plan listesini inceleyin.",
    "plan_not_valid": (
        "Execution planı güncel ve onaylanabilir değil. Engelleri ve bağları inceleyin."
    ),
    "plan_capacity_exceeded": (
        "Plan kotası dolu. Listeyi inceleyip seçili eski planı açıkça unutun."
    ),
    "capability_expired": (
        "Yetenek kanıtının süresi veya saat/bekleme bütçesi geçersiz. Güncel kaydı inceleyin."
    ),
    "capability_capacity_exceeded": (
        "Yetenek önbelleği kotası dolu; taze çelişkili kanıtlar korunuyor. Süreleri inceleyin."
    ),
    "invalid_request": "İstek geçersiz. Komut yardımındaki alanları ve türleri kontrol edin.",
    "invalid_config": "Profil geçersiz. v1 alanlarını, türleri ve anahtarları kontrol edin.",
    "invalid_recipe": "Reçete geçersiz. v1 alanlarını, türleri ve YAML sınırlarını kontrol edin.",
    "invalid_plan": "Plan geçersiz. Şema, seçimler veya digest eşleşmiyor; yeniden hazırlayın.",
    "file_unreadable": "Yerel dosya okunamadı. Dosyanın varlığını ve erişim iznini kontrol edin.",
    "profile_not_found": "Seçilen profil bulunamadı. Config içindeki profil adını kontrol edin.",
    "unsupported_combination": "Görev, araç, ortam veya parametre birleşimi desteklenmiyor.",
    "tool_unavailable": "Seçilen araç tanınmıyor. Açıkça kayıtlı bir araç kimliği seçin.",
    "credential_unavailable": (
        "Seçilen hizmetin sır referansı veya değeri eksik. Profil ve env ayarını kontrol edin."
    ),
    "invalid_credential": (
        "Seçilen hizmetin sır değeri geçersiz. UTF-8 ve uzunluk sınırını kontrol edin."
    ),
    "invalid_service_target": (
        "Hizmet hedefi credential kullanımı için geçersiz. HTTPS adresini kontrol edin."
    ),
    "state_invalid": "Yerel durum geçersiz. Sahiplik, izin ve bütünlük denetimini çalıştırın.",
    "state_busy": "Yerel durum meşgul veya süre bütçesi doldu. Etkin işlemi kontrol edin.",
    "state_repair_required": "Yerel durum onarım gerektiriyor. Açık kurtarma akışını kullanın.",
    "state_write_failed": (
        "Yerel durum kalıcılaştırılamadı. Disk ve tanılama sonucunu kontrol edin."
    ),
    "state_unsupported": "Yerel durum için desteklenen macOS/Linux ve SQLite 3.37+ gereklidir.",
    "state_changed": (
        "Yerel bağ ya da hedef hizmet değişti. Güncel durumu inceleyip isteği veya bağı "
        "yeniden hazırlayın."
    ),
    "credential_revision_exhausted": (
        "Credential nesil sınırına ulaşıldı. Açık kimlik reset akışını kullanın."
    ),
    "state_restore_unsupported": (
        "Bu runtime veya snapshot türü için DB restore desteklenmiyor. Kimlik reset'i ayrıdır."
    ),
    "config_exists": "Config zaten var. İlk oluşturma mevcut dosyanın üzerine yazmaz.",
    "config_unsupported": (
        "Config yazımı için desteklenen macOS/Linux yerel dosya ortamı gereklidir."
    ),
    "config_busy": "Config başka bir yazım tarafından kilitli. Etkin işlemi kontrol edin.",
    "config_conflict": (
        "Config başka bir yazımla değişti. Güncel dosyayı inceleyip yeniden hazırlayın."
    ),
    "config_write_failed": "Config yazılamadı. Dosya izinlerini ve diski kontrol edin.",
    "config_write_uncertain": (
        "Config yayınlandı veya yayın durumu belirsiz. "
        "Dosyayı ve backup'ı inceleyin; otomatik tekrar yok."
    ),
}


class YorungeError(Exception):
    """Safe public failure: never attaches parser input, paths or provider bodies."""

    def __init__(self, code: ErrorCode) -> None:
        self.code = code
        self.message = MESSAGES[code]
        self.exit_code = 2
        if code == "approval_required":
            self.exit_code = 4
        elif code in (
            "config_write_uncertain",
            "operation_uncertain",
            "manifest_write_uncertain",
            "download_write_uncertain",
            "binding_write_uncertain",
            "inference_uncertain",
            "inference_output_uncertain",
        ):
            self.exit_code = 5
        elif code in (
            "manifest_mismatch",
            "download_integrity_mismatch",
            "dataset_version_changed",
            "dataset_version_missing",
        ):
            self.exit_code = 7
        elif code in ("credential_unavailable", "invalid_credential", "remote_access_denied"):
            self.exit_code = 3
        elif code in ("request_cancelled", "inference_cancelled", "output_closed"):
            self.exit_code = 6
        elif code in (
            "transport_timeout",
            "transport_failed",
            "remote_rate_limited",
            "inference_payment_required",
            "inference_output_failed",
            "remote_failed",
            "invalid_response",
            "model_not_visible",
            "stream_interrupted",
            "output_write_failed",
            "download_incomplete",
        ):
            self.exit_code = 1
        super().__init__(self.message)

    def envelope(self) -> dict[str, object]:
        return {
            "schema_version": 1,
            "code": self.code,
            "message": self.message,
            "operation_id": None,
            "retryable": False,
            "details": {},
        }


class InferenceFailure(YorungeError):
    """An inference failure can retain a checked provider request identifier."""

    def __init__(self, code: ErrorCode, request_id: str | None = None) -> None:
        from yorunge.domain.catalog import plain_identifier

        if request_id is not None and (
            not isinstance(request_id, str) or not 1 <= len(request_id) <= 256
        ):
            raise ValueError("invalid inference request identifier")
        self.request_id = plain_identifier(request_id) if request_id is not None else None
        super().__init__(code)
        if code == "output_closed":
            self.message = "Yerel çıktı alıcısı kapandı. Uzak çıkarım işlenmiş olabilir."
            self.args = (self.message,)
        elif code == "stream_interrupted":
            self.message += " Uzak çıkarım işlenmiş ve ücretlenmiş olabilir."
            self.args = (self.message,)

    def envelope(self) -> dict[str, object]:
        value = super().envelope()
        value["details"] = {"request_id": self.request_id}
        return value


class InferenceUncertain(InferenceFailure):
    def __init__(self, request_id: str | None = None) -> None:
        super().__init__("inference_uncertain", request_id)


class OperationError(YorungeError):
    """Safe coordination failure with a bounded, known operation identity."""

    def __init__(
        self,
        code: ErrorCode,
        operation_id: str | None = None,
        *,
        reason_code: ErrorCode | None = None,
        capacity_kind: Literal["store", "attempt", "transition"] | None = None,
        blockers: Sequence[str] | None = None,
    ) -> None:
        from yorunge.domain.state import canonical_uuid

        if operation_id is not None:
            canonical_uuid(operation_id)
        if (capacity_kind is not None) != (code == "operation_capacity_exceeded"):
            raise ValueError("capacity kind required only for capacity errors")
        if (blockers is not None) != (code == "continuation_not_possible"):
            raise ValueError("blockers belong to continuation_not_possible alone")
        if blockers is not None:
            from yorunge.domain.upload_resume import BLOCKERS  # that module imports this one

            names = tuple(blockers)
            if not names or names != tuple(name for name in BLOCKERS if name in names):
                raise ValueError("closed, ordered, distinct blockers required")
        if capacity_kind not in (None, "store", "attempt", "transition"):
            raise ValueError("closed capacity kind required")
        if code not in MESSAGES or (reason_code is not None and reason_code not in MESSAGES):
            raise ValueError("closed error code required")
        super().__init__(code)
        self.operation_id = operation_id
        self.reason_code = reason_code or code
        self.capacity_kind = capacity_kind
        # The closed names of what ruled a continuation out (the resume report shows the detail).
        self.blockers = None if blockers is None else tuple(blockers)

    def envelope(self) -> dict[str, object]:
        value = super().envelope()
        value["operation_id"] = self.operation_id
        details: dict[str, object] = {
            "reason_code": self.reason_code,
            "capacity_kind": self.capacity_kind,
        }
        if self.blockers is not None:
            details["blockers"] = list(self.blockers)
        value["details"] = details
        return value


class ApprovalNotEffective(YorungeError):
    """A committed local record is visible even when terminal validity has elapsed."""

    def __init__(
        self, plan_id: str, approval_id: str, reason: ErrorCode = "plan_not_valid"
    ) -> None:
        super().__init__("plan_not_valid")
        self.plan_id, self.approval_id, self.reason = plan_id, approval_id, reason
        self.message = (
            "Onay kaydı oluştu fakat son kontrolde etkinliği doğrulanamadı. "
            "plan execution show ile kayıtlı planı inceleyin."
        )
        self.args = (self.message,)

    def envelope(self) -> dict[str, object]:
        value = super().envelope()
        value["details"] = {
            "plan_id": self.plan_id,
            "approval_id": self.approval_id,
            "recorded": True,
            "reason_code": self.reason,
        }
        return value


class ManifestMismatch(YorungeError):
    """Completed local comparison with bounded counts and no dynamic file names."""

    def __init__(
        self,
        expected_digest: str,
        actual_digest: str,
        missing_file_count: int,
        unexpected_file_count: int,
        changed_file_count: int,
    ) -> None:
        for digest in (expected_digest, actual_digest):
            if (
                type(digest) is not str
                or len(digest) != 64
                or any(char not in "0123456789abcdef" for char in digest)
            ):
                raise ValueError("canonical manifest digest required")
        counts = (missing_file_count, unexpected_file_count, changed_file_count)
        if any(type(count) is not int or not 0 <= count <= 4096 for count in counts):
            raise ValueError("bounded manifest counts required")
        super().__init__("manifest_mismatch")
        self.details: dict[str, object] = {
            "expected_digest": expected_digest,
            "actual_digest": actual_digest,
            "missing_file_count": missing_file_count,
            "unexpected_file_count": unexpected_file_count,
            "changed_file_count": changed_file_count,
        }

    def envelope(self) -> dict[str, object]:
        value = super().envelope()
        value["details"] = dict(self.details)
        return value


# The closed vocabulary of what a bound dataset version can differ in (ADR-0033 §3): the identity
# and membership fields, and the annotation fields that may move on a frozen version.
VERSION_IDENTITY_FIELDS = (
    "created_at",
    "is_frozen",
    "item_count",
    "split_counts",
    "split_total_matches_item_count",
    "version_id",
    "version_tag",
)
VERSION_ANNOTATION_FIELDS = (
    "annotated_item_count",
    "class_count",
    "class_labels_sha256",
    "is_partial",
    "total_annotation_count",
)
VERSION_FIELDS = tuple(sorted(VERSION_IDENTITY_FIELDS + VERSION_ANNOTATION_FIELDS))


class DatasetVersionChanged(YorungeError):
    """A bound dataset version differs from the provider's now: which fields, and nothing else."""

    def __init__(self, changed_fields: tuple[str, ...]) -> None:
        if (
            type(changed_fields) is not tuple
            or not changed_fields
            or list(changed_fields) != sorted(set(changed_fields))
            or any(name not in VERSION_FIELDS for name in changed_fields)
        ):
            raise ValueError("a sorted, non-empty set of closed field names required")
        super().__init__("dataset_version_changed")
        self.changed_fields = changed_fields
        self.annotation_only = all(name in VERSION_ANNOTATION_FIELDS for name in changed_fields)

    def envelope(self) -> dict[str, object]:
        value = super().envelope()
        value["details"] = {
            "changed_field_count": len(self.changed_fields),
            "changed_fields": list(self.changed_fields),
            "annotation_only": self.annotation_only,
        }
        return value


class DownloadIntegrityMismatch(YorungeError):
    """The expected digest did not match: what was computed, and nothing else (no name or path)."""

    def __init__(self, computed_sha256: str, size: int) -> None:
        if (
            type(computed_sha256) is not str
            or len(computed_sha256) != 64
            or any(char not in "0123456789abcdef" for char in computed_sha256)
        ):
            raise ValueError("canonical sha256 required")
        if type(size) is not int or not 0 <= size <= 1024**3:
            raise ValueError("bounded byte count required")
        super().__init__("download_integrity_mismatch")
        self.details: dict[str, object] = {"computed_sha256": computed_sha256, "bytes": size}

    def envelope(self) -> dict[str, object]:
        value = super().envelope()
        value["details"] = dict(self.details)
        return value
