"""Arguments and text presentation for native inference."""

from __future__ import annotations

import signal
import sys
import threading
from argparse import SUPPRESS, Namespace
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from yorunge.cli import Parser
    from yorunge.cli.output import OutputRenderer
    from yorunge.domain.errors import YorungeError
    from yorunge.domain.inference import ChatResult
    from yorunge.domain.models import Model, Result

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
}


def configure(parser: Parser) -> None:
    from yorunge.cli import common

    common(parser, context=False)
    actions = parser.add_subparsers(dest="action", required=True)
    chat = actions.add_parser("chat", help="Ücret doğurabilen tek EVREN LLM metin isteği")
    common(chat, context=False)
    chat.add_argument("--config", type=Path, default=SUPPRESS, help="TOML profil dosyası")
    chat.add_argument("--profile", default=SUPPRESS, help="Profil adı")
    chat.add_argument("--model-id", required=True, help="EVREN LLM kataloğundaki tam model kimliği")
    chat.add_argument("--prompt-file", type=Path, required=True, help="UTF-8 metin dosyası veya -")
    chat.add_argument("--max-tokens", required=True, type=int, help="Üretim sınırı (1–4096)")
    chat.add_argument("--result-out", type=Path, help="Yeni bir dosyaya doğrulanmış JSON yaz")
    chat.add_argument("--stream", action="store_true", help="Metni geldikçe göster")
    chat.add_argument(
        "--allow-unpriced",
        action="store_true",
        help="Kesin ücret tavanı bilinmeyen tek isteğe izin ver",
    )
    chat.epilog = "Model bul: yorunge models list --service evren-llm --task chat"


def prompt_text(args: Namespace) -> str:
    from yorunge.adapters.inference_files import read_file
    from yorunge.cli import reject_context
    from yorunge.domain.catalog import segment
    from yorunge.domain.errors import YorungeError
    from yorunge.domain.inference import INPUT_LIMIT, require_approval, require_max_tokens

    reject_context(args, ("project",))
    require_approval(args.allow_unpriced)
    segment(args.model_id)
    require_max_tokens(args.max_tokens)
    if args.prompt_file == Path("-"):
        if sys.stdin is None or sys.stdin.isatty():
            raise YorungeError("input_invalid")
        prompt = sys.stdin.buffer.read(INPUT_LIMIT + 1)
    else:
        prompt = read_file(args.prompt_file, INPUT_LIMIT)
    if len(prompt) > INPUT_LIMIT:
        raise YorungeError("input_budget_exceeded")
    try:
        return prompt.decode("utf-8", errors="strict")
    except UnicodeError:
        raise YorungeError("input_invalid") from None


def dispatch(args: Namespace) -> Result[ChatResult]:
    from yorunge import api

    return api.chat(
        args.model_id,
        prompt_text(args),
        max_tokens=args.max_tokens,
        allow_unpriced=args.allow_unpriced,
        result_out=args.result_out,
        config=getattr(args, "config", None),
        profile=getattr(args, "profile", None),
    )


def text(data: Model, args: Namespace, *, content: bool = True) -> str:
    from yorunge.domain.inference import ChatResult, visible_text

    assert isinstance(data, ChatResult)
    usage = data.usage
    tokens = (
        "bilinmiyor" if usage is None or usage.total_tokens is None else str(usage.total_tokens)
    )
    result = [
        f"Profil {visible_text(data.profile)} · model {data.model_id}",
        f"İstek {data.request_id or 'bilinmiyor'} · toplam token {tokens}",
    ]
    if data.finish_reason == "length":
        result.append("Yanıt üretim sınırında bitti.")
    if args.result_out is not None:
        result.append(f"Sonuç dosyası {visible_text(str(args.result_out))}")
    elif content:
        result.extend(("", visible_text(data.content)))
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
