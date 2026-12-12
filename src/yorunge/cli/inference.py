"""Arguments and text presentation for native inference."""

from __future__ import annotations

import signal
import sys
import threading
from argparse import SUPPRESS, Namespace
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from yorunge.cli import Parser
    from yorunge.cli.output import OutputRenderer
    from yorunge.domain.errors import YorungeError
    from yorunge.domain.inference import ChatResult, EmbeddingResult, RerankResult
    from yorunge.domain.models import Model, Result
    from yorunge.domain.vision import VisionResult

SINGLETONS = {
    "--config",
    "--profile",
    "--output",
    "--non-interactive",
    "--allow-unpriced",
    "--model-id",
    "--prompt-file",
    "--max-tokens",
    "--result-out",
    "--stream",
    "--input-file",
    "--top-n",
    "--model",
    "--version-tag",
    "--image",
    "--task",
}


def configure(parser: Parser) -> None:
    from yorunge.cli import common

    common(parser, context=False)
    actions = parser.add_subparsers(dest="action", required=True)

    def add(name: str, help: str, task: str | None) -> Parser:
        sub = actions.add_parser(name, help=help)
        common(sub, context=False)
        sub.add_argument("--config", type=Path, default=SUPPRESS, help="TOML profil dosyası")
        sub.add_argument("--profile", default=SUPPRESS, help="Profil adı")
        if task is not None:
            sub.add_argument(
                "--model-id", required=True, help="EVREN LLM kataloğundaki tam model kimliği"
            )
            sub.epilog = f"Model bul: yorunge models list --service evren-llm --task {task}"
        sub.add_argument("--result-out", type=Path, help="Yeni bir dosyaya doğrulanmış JSON yaz")
        sub.add_argument(
            "--allow-unpriced",
            action="store_true",
            help="Kesin ücret tavanı bilinmeyen tek isteğe izin ver",
        )
        return sub

    chat = add("chat", "Ücret doğurabilen tek EVREN LLM metin isteği", "chat")
    chat.add_argument("--prompt-file", type=Path, required=True, help="UTF-8 metin dosyası veya -")
    chat.add_argument("--max-tokens", required=True, type=int, help="Üretim sınırı (1–4096)")
    chat.add_argument("--stream", action="store_true", help="Metni geldikçe göster")

    embed = add("embed", "Metinleri sırasıyla vektöre dönüştür", "embedding")
    embed.add_argument("--input-file", type=Path, required=True, help="JSON metin dizisi veya -")
    rerank = add("rerank", "Belgeleri sorguyla ilgilerine göre sırala", "rerank")
    rerank.add_argument(
        "--input-file", type=Path, required=True, help="query ve documents içeren JSON veya -"
    )
    rerank.add_argument("--top-n", type=int, required=True, help="Dönecek belge sayısı")

    predict = add("predict", "Seçili Platform sürümüyle tek görselde nesne tespiti", None)
    predict.add_argument("--model", required=True, help="Katalogda görünen OWNER/SLUG")
    predict.add_argument("--version-tag", required=True, help="Tam sürüm etiketi")
    predict.add_argument("--image", type=Path, required=True, help="Yerel JPEG veya PNG")
    predict.add_argument(
        "--task", choices=("detect",), required=True, help="EVREN’de doğruladığınız model görevi"
    )
    predict.epilog = (
        "Sürüm bul: yorunge models show --service evren-platform --model OWNER/SLUG --versions"
    )


def _preflight(args: Namespace) -> None:
    from yorunge.cli import reject_context
    from yorunge.domain.catalog import segment
    from yorunge.domain.inference import require_approval

    reject_context(args, ("project",))
    require_approval(args.allow_unpriced)
    segment(args.model_id)


def _read_source(path: Path) -> bytes:
    from yorunge.adapters.inference_files import read_file
    from yorunge.domain.errors import YorungeError
    from yorunge.domain.inference import INPUT_LIMIT

    if path != Path("-"):
        return read_file(path, INPUT_LIMIT)
    if sys.stdin is None or sys.stdin.isatty():
        raise YorungeError("input_invalid")
    source = getattr(sys.stdin, "buffer", None)
    if source is None:
        raise YorungeError("input_invalid")
    content: bytes = source.read(INPUT_LIMIT + 1)
    if len(content) > INPUT_LIMIT:
        raise YorungeError("input_budget_exceeded")
    return content


def prompt_text(args: Namespace) -> str:
    from yorunge.domain.errors import YorungeError
    from yorunge.domain.inference import require_max_tokens

    _preflight(args)
    require_max_tokens(args.max_tokens)
    try:
        return _read_source(args.prompt_file).decode("utf-8", errors="strict")
    except UnicodeError:
        raise YorungeError("input_invalid") from None


def dispatch(
    args: Namespace,
) -> Result[ChatResult] | Result[EmbeddingResult] | Result[RerankResult] | Result[VisionResult]:
    from yorunge import api
    from yorunge.application.response_json import parse_json
    from yorunge.cli import reject_context
    from yorunge.domain.errors import YorungeError
    from yorunge.domain.inference import INPUT_LIMIT, RERANK_DOCUMENT_LIMIT, require_top_n

    options = {
        "allow_unpriced": args.allow_unpriced,
        "result_out": args.result_out,
        "config": getattr(args, "config", None),
        "profile": getattr(args, "profile", None),
    }
    if args.action == "chat":
        return api.chat(args.model_id, prompt_text(args), max_tokens=args.max_tokens, **options)

    if args.action == "predict":
        reject_context(args, ("project",))
        return api.predict(args.model, args.version_tag, args.image, task=args.task, **options)
    _preflight(args)
    if args.action == "rerank":
        require_top_n(args.top_n, RERANK_DOCUMENT_LIMIT)
    source = _read_source(args.input_file)
    try:
        decoded = parse_json(source, max_bytes=INPUT_LIMIT)
    except YorungeError:
        raise YorungeError("input_invalid") from None
    if args.action == "embed":
        if type(decoded) is not list:
            raise YorungeError("input_invalid")
        return api.embed(args.model_id, decoded, **options)
    if type(decoded) is not dict or set(decoded) != {"query", "documents"}:
        raise YorungeError("input_invalid")
    return api.rerank(
        args.model_id,
        cast(str, decoded["query"]),
        cast(list[str], decoded["documents"]),
        top_n=args.top_n,
        **options,
    )


def text(data: Model, args: Namespace, *, content: bool = True) -> str:
    from yorunge.domain.inference import (
        ChatResult,
        EmbeddingResult,
        InferenceMetadata,
        RerankResult,
        visible_text,
    )
    from yorunge.domain.vision import VisionResult

    assert isinstance(data, InferenceMetadata)
    usage = data.usage
    tokens = (
        "bilinmiyor" if usage is None or usage.total_tokens is None else str(usage.total_tokens)
    )
    result = [
        f"Profil {visible_text(data.profile)} · model {data.model_id}",
        f"İstek {data.request_id or 'bilinmiyor'} · toplam token {tokens}",
    ]
    if isinstance(data, ChatResult):
        if data.finish_reason == "length":
            result.append("Yanıt üretim sınırında bitti.")
        if args.result_out is None and content:
            result.extend(("", visible_text(data.content)))
    elif isinstance(data, EmbeddingResult):
        result.append(f"{len(data.vectors)} vektör · her biri {data.dimension} boyutlu")
        if args.result_out is None:
            result.append("Vektörler için --output json veya --result-out FILE kullanın.")
    elif isinstance(data, RerankResult):
        result.append(f"{data.documents_scored} belge puanlandı · {len(data.results)} sonuç")
        if args.result_out is None:
            result.extend(f"Belge {row.index} · skor {row.score}" for row in data.results)
    elif isinstance(data, VisionResult):
        result.append(f"Sürüm {data.version_tag} · {data.version_id}")
        result.append(
            f"Görsel {data.image_width} × {data.image_height} · {len(data.detections)} tespit"
        )
        if args.result_out is None:
            result.extend(
                f"{row.class_name} · güven {row.confidence:.1%} · bbox {row.bbox}"
                for row in data.detections[:20]
            )
            if len(data.detections) > 20:
                result.append("İlk 20 tespit gösterildi. Tümü için --output json kullanın.")
    if args.result_out is not None:
        result.append(f"Sonuç dosyası {visible_text(str(args.result_out))}")
    return "\n".join(result)


def request_id_hint(error: YorungeError) -> str | None:
    from yorunge.domain.errors import InferenceFailure

    if isinstance(error, InferenceFailure) and error.request_id is not None:
        return f"Sağlayıcı istek kimliği {error.request_id}"
    return None


@contextmanager
def _interruptible_output(owned_sigint: bool) -> Iterator[None]:
    """Interrupt a blocked pipe on the first SIGINT while the CLI owns the signal."""
    if not owned_sigint:
        yield
        return
    previous = signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, previous)


def stream(args: Namespace, renderer: OutputRenderer) -> int:
    import asyncio

    from yorunge import api
    from yorunge.adapters.inference_stream import ChatStream
    from yorunge.domain.errors import InferenceFailure, YorungeError
    from yorunge.domain.inference import visible_text
    from yorunge.domain.inference_events import ChatDeltaEvent, ChatErrorEvent, ChatResultEvent

    source = api.chat_stream(
        args.model_id,
        prompt_text(args),
        max_tokens=args.max_tokens,
        allow_unpriced=args.allow_unpriced,
        result_out=args.result_out,
        config=getattr(args, "config", None),
        profile=getattr(args, "profile", None),
    )
    opened: ChatStream | None = None
    owned_sigint = (
        threading.current_thread() is threading.main_thread()
        and signal.getsignal(signal.SIGINT) is signal.default_int_handler
    )

    async def consume() -> int:
        nonlocal opened
        async with source as reading:
            opened = reading
            async for event in reading:
                with _interruptible_output(owned_sigint):
                    if renderer.output == "ndjson":
                        renderer.chat_event(event)
                    elif isinstance(event, ChatDeltaEvent) and renderer.output == "text":
                        renderer.partial_text(visible_text(event.payload.content))
                    elif isinstance(event, ChatResultEvent):
                        summary = "\n" + text(event.payload.data, args, content=False)
                        renderer.result(event.payload, text=summary)
                    elif isinstance(event, ChatErrorEvent):
                        return renderer.error(event.payload.error())
        return renderer.finish()

    try:
        return asyncio.run(consume())
    except KeyboardInterrupt:
        if opened is not None and opened.post_started:
            return renderer.error(InferenceFailure("inference_cancelled", opened.request_id))
        raise
    except YorungeError as error:
        if opened is not None and opened.post_started and not isinstance(error, InferenceFailure):
            error = InferenceFailure(error.code, opened.request_id)
        return renderer.error(error)
