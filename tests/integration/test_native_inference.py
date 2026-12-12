"""Native chat through a real TLS connection with synthetic credentials only."""

from __future__ import annotations

import asyncio
import io
import json
import os
import selectors
import signal
import socket
import subprocess
import sys
import threading
import time
from dataclasses import replace
from types import SimpleNamespace

import httpx
import pytest

from tests.fixtures.http_server import (
    LoopbackTransport,
    Reply,
    TlsServer,
    certificate,
    loopback_sockets,
)
from yorunge import api
from yorunge.adapters import inference_http, inference_stream
from yorunge.adapters.http_session import HttpSession
from yorunge.adapters.http_transport import HttpxTransport
from yorunge.cli import main
from yorunge.cli import output as cli_output
from yorunge.cli.output import OutputRenderer
from yorunge.domain.errors import YorungeError

CONNECT = socket.socket.connect
CONNECT_EX = socket.socket.connect_ex
GETADDRINFO = socket.getaddrinfo

KEY = "inference-synthetic-secret"
MODEL = "synthetic-chat"
MODEL_PATH = f"/v1/models/{MODEL}"
POST_PATH = "/v1/chat/completions"


def reply(payload, *, request_id=None):
    headers = {}
    if request_id is not None:
        headers["X-Request-ID"] = request_id
    return Reply(
        body=json.dumps(payload, ensure_ascii=False).encode(), headers=tuple(headers.items())
    )


def completion(**overrides):
    return {
        "id": "completion-a",
        "model": MODEL,
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": "Merhaba"},
            }
        ],
        "usage": {"prompt_tokens": 7, "completion_tokens": 2, "total_tokens": 9},
    } | overrides


@pytest.fixture(autouse=True)
def actual_loopback_only():
    with loopback_sockets(CONNECT, CONNECT_EX, GETADDRINFO):
        yield


@pytest.fixture(scope="module")
def certificates(tmp_path_factory):
    return certificate(tmp_path_factory.mktemp("inference-tls"), names=("localhost",))


@pytest.fixture
def profile(tmp_path, monkeypatch):
    path = tmp_path / "inference.toml"
    path.write_text("""
schema_version = 1
active_profile = "proof"

[profiles.proof]
llm_url = "https://localhost/v1"
llm_key_env = "TEST_NATIVE_INFERENCE_KEY"
""")
    monkeypatch.setenv("TEST_NATIVE_INFERENCE_KEY", KEY)
    return path


def rig(certificates, monkeypatch, response, *, task="chat", endpoint=POST_PATH):
    server = TlsServer(
        certificates,
        {
            MODEL_PATH: reply({"id": MODEL, "task": task, "created": 1}),
            endpoint: response,
        },
    )
    monkeypatch.setattr(
        inference_http,
        "HttpSession",
        lambda: HttpSession(
            transport_factory=lambda: HttpxTransport(
                transport=server.transport(hostname="localhost")
            )
        ),
    )
    return server


def test_chat_api_binds_model_and_single_post(certificates, monkeypatch, profile, tmp_path):
    out = tmp_path / "result.json"
    with rig(certificates, monkeypatch, reply(completion(), request_id="request-a")) as server:
        result = api.chat(
            MODEL, "Günaydın", max_tokens=16, allow_unpriced=True, config=profile, result_out=out
        )
    assert [(item.method, item.path) for item in server.requests] == [
        ("GET", MODEL_PATH),
        ("POST", POST_PATH),
    ]
    assert [item.header("Authorization") for item in server.requests] == [f"Bearer {KEY}"] * 2
    assert json.loads(server.requests[-1].body) == {
        "model": MODEL,
        "messages": [{"role": "user", "content": "Günaydın"}],
        "max_tokens": 16,
        "stream": False,
        "evren_tools": False,
    }
    assert result.data.content == "Merhaba"
    assert result.data.request_id == "request-a"
    assert result.data.completion_id == "completion-a"
    assert result.data.usage.total_tokens == 9
    assert json.loads(out.read_bytes()) == result.model_dump(mode="json")


@pytest.mark.parametrize(("source", "expected"), [("-", "stdin"), ("./-", "file")])
def test_chat_cli_recognizes_only_literal_stdin_marker(
    certificates, monkeypatch, profile, tmp_path, source, expected
):
    (tmp_path / "-").write_text("file", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"stdin"), encoding="utf-8"))
    with rig(certificates, monkeypatch, reply(completion())) as server:
        assert (
            main(
                [
                    "inference",
                    "chat",
                    "--model-id",
                    MODEL,
                    "--max-tokens",
                    "16",
                    "--allow-unpriced",
                    "--config",
                    str(profile),
                    "--prompt-file",
                    source,
                ]
            )
            == 0
        )
    assert json.loads(server.requests[-1].body)["messages"][0]["content"] == expected


def test_chat_local_gates_precede_all_network(certificates, monkeypatch, profile, tmp_path):
    out = tmp_path / "result.json"
    out.write_text("keep")
    with rig(certificates, monkeypatch, reply(completion())) as server:
        with pytest.raises(YorungeError) as missing:
            api.chat(MODEL, "test", max_tokens=16, config=profile)
        with pytest.raises(YorungeError) as exists:
            api.chat(
                MODEL, "test", max_tokens=16, allow_unpriced=True, config=profile, result_out=out
            )
        with pytest.raises(YorungeError) as leaks:
            api.chat(MODEL, KEY, max_tokens=16, allow_unpriced=True, config=profile)
    assert missing.value.code == "approval_required"
    assert exists.value.code == "inference_output_exists"
    assert leaks.value.code == "invalid_request"
    assert not server.requests
    assert out.read_text() == "keep"


@pytest.mark.parametrize(
    "status, code",
    [
        (402, "inference_payment_required"),
        (403, "remote_access_denied"),
        (429, "remote_rate_limited"),
        (502, "inference_uncertain"),
    ],
)
def test_post_denial_is_never_retried(certificates, monkeypatch, profile, status, code):
    with rig(
        certificates, monkeypatch, Reply(status=status, headers=(("X-Request-ID", "edge/r42"),))
    ) as server:
        with pytest.raises(YorungeError) as error:
            api.chat(MODEL, "test", max_tokens=16, allow_unpriced=True, config=profile)
    assert error.value.code == code
    assert error.value.envelope()["details"] == {"request_id": "edge/r42"}
    assert [item.path for item in server.requests] == [MODEL_PATH, POST_PATH]


@pytest.mark.parametrize(
    "body",
    [
        completion(choices=[]),
        completion(error={"code": "bad"}),
        completion(model="different"),
        completion(ext=KEY),
    ],
)
def test_invalid_remote_body_reports_uncertainty_and_keeps_safe_id(
    certificates, monkeypatch, profile, body
):
    with rig(certificates, monkeypatch, reply(body, request_id="request-b")) as server:
        with pytest.raises(YorungeError) as error:
            api.chat(MODEL, "test", max_tokens=16, allow_unpriced=True, config=profile)
    assert error.value.code == "inference_uncertain"
    assert error.value.envelope()["details"] == {"request_id": "request-b"}
    assert KEY not in repr(error.value.envelope())
    assert [item.path for item in server.requests] == [MODEL_PATH, POST_PATH]


def test_wrong_catalog_task_suppresses_post(certificates, monkeypatch, profile):
    with rig(certificates, monkeypatch, reply(completion()), task="embedding") as server:
        with pytest.raises(YorungeError) as error:
            api.chat(MODEL, "test", max_tokens=16, allow_unpriced=True, config=profile)
    assert error.value.code == "model_task_mismatch"
    assert [item.path for item in server.requests] == [MODEL_PATH]


def test_chat_cli_keeps_stdout_machine_readable(
    certificates, monkeypatch, profile, tmp_path, capsys
):
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("Sentetik soru", encoding="utf-8")
    with rig(certificates, monkeypatch, reply(completion(usage=None))) as server:
        assert (
            main(
                [
                    "inference",
                    "chat",
                    "--model-id",
                    MODEL,
                    "--max-tokens",
                    "16",
                    "--allow-unpriced",
                    "--config",
                    str(profile),
                    "--prompt-file",
                    str(prompt),
                    "--output",
                    "ndjson",
                ]
            )
            == 0
        )
    seen = capsys.readouterr()
    event = json.loads(seen.out)
    assert event["event"] == "result"
    assert event["payload"]["data"]["usage"] is None
    assert seen.err == ""
    assert [item.path for item in server.requests] == [MODEL_PATH, POST_PATH]


@pytest.mark.parametrize(
    "ids, expected",
    [
        (("provider-request",), "provider-request"),
        ((KEY,), None),
        (("provider-request", "ambiguous"), None),
    ],
)
def test_http_502_retains_only_a_safe_single_request_id(
    certificates, monkeypatch, profile, ids, expected
):
    reply_502 = Reply(status=502, headers=tuple(("X-Request-ID", item) for item in ids))
    with rig(certificates, monkeypatch, reply_502) as server:
        with pytest.raises(YorungeError) as error:
            api.chat(MODEL, "test", max_tokens=16, allow_unpriced=True, config=profile)
    assert error.value.code == "inference_uncertain"
    assert error.value.envelope()["details"] == {"request_id": expected}
    assert [item.path for item in server.requests] == [MODEL_PATH, POST_PATH]


def test_cli_rejects_invalid_max_before_stdin(monkeypatch, capsys):
    class Unreadable:
        def isatty(self):
            raise AssertionError("invalid options must not inspect stdin")

    monkeypatch.setattr("sys.stdin", Unreadable())
    assert (
        main(
            [
                "inference",
                "chat",
                "--model-id",
                MODEL,
                "--prompt-file",
                "-",
                "--max-tokens",
                "0",
                "--allow-unpriced",
                "--output",
                "json",
            ]
        )
        == 2
    )
    captured = capsys.readouterr()
    assert captured.out == ""
    assert json.loads(captured.err)["code"] == "invalid_request"


def test_text_summary_names_result_path(certificates, monkeypatch, profile, tmp_path, capsys):
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("Sentetik soru", encoding="utf-8")
    target = tmp_path / "result.json"
    with rig(certificates, monkeypatch, reply(completion())):
        assert (
            main(
                [
                    "inference",
                    "chat",
                    "--model-id",
                    MODEL,
                    "--max-tokens",
                    "16",
                    "--allow-unpriced",
                    "--config",
                    str(profile),
                    "--prompt-file",
                    str(prompt),
                    "--result-out",
                    str(target),
                ]
            )
            == 0
        )
    assert str(target) in capsys.readouterr().out
    assert json.loads(target.read_bytes())["data"]["content"] == "Merhaba"


def test_truncated_body_keeps_paid_post_uncertain(certificates, monkeypatch, profile):
    truncated = replace(reply(completion(), request_id="cut"), truncate_at=4)
    with rig(certificates, monkeypatch, truncated) as server:
        with pytest.raises(YorungeError) as error:
            api.chat(MODEL, "test", max_tokens=16, allow_unpriced=True, config=profile)
    assert error.value.code == "inference_uncertain"
    assert error.value.envelope()["details"] == {"request_id": "cut"}
    assert [(item.method, item.path) for item in server.requests] == [
        ("GET", MODEL_PATH),
        ("POST", POST_PATH),
    ]


def test_expired_budget_after_model_read_sends_no_post(certificates, monkeypatch, profile):
    now = time.monotonic()
    times = iter((now, now + 31))
    monkeypatch.setattr(inference_http, "time", SimpleNamespace(monotonic=lambda: next(times)))
    with rig(certificates, monkeypatch, reply(completion())) as server:
        with pytest.raises(YorungeError) as error:
            api.chat(MODEL, "test", max_tokens=16, allow_unpriced=True, config=profile)
    assert error.value.code == "transport_timeout"
    assert [item.path for item in server.requests] == [MODEL_PATH]


def test_sigint_after_post_headers_preserves_request_id(certificates, monkeypatch, profile):
    read_id = inference_http.request_id

    def interrupt(headers, secret):
        result = read_id(headers, secret)
        signal.raise_signal(signal.SIGINT)
        return result

    monkeypatch.setattr(inference_http, "request_id", interrupt)
    with rig(certificates, monkeypatch, reply(completion(), request_id="sigint")) as server:
        with pytest.raises(YorungeError) as error:
            api.chat(MODEL, "test", max_tokens=16, allow_unpriced=True, config=profile)
    assert error.value.code == "inference_cancelled"
    assert error.value.exit_code == 6
    assert error.value.envelope()["details"] == {"request_id": "sigint"}
    assert [item.path for item in server.requests] == [MODEL_PATH, POST_PATH]


def test_post_result_target_race_preserves_existing_file(
    certificates, monkeypatch, profile, tmp_path
):
    target = tmp_path / "result.json"

    def take_target(_request, _count):
        with target.open("x", encoding="utf-8") as stream:
            stream.write("keep")
        return reply(completion(), request_id="file-conflict")

    with rig(certificates, monkeypatch, take_target) as server:
        with pytest.raises(YorungeError) as error:
            api.chat(
                MODEL, "test", max_tokens=16, allow_unpriced=True, config=profile, result_out=target
            )
    assert error.value.code == "inference_output_conflict"
    assert error.value.envelope()["details"] == {"request_id": "file-conflict"}
    assert target.read_text() == "keep"
    assert [item.path for item in server.requests] == [MODEL_PATH, POST_PATH]


def test_fixed_request_role_is_not_user_input(certificates, monkeypatch, profile):
    monkeypatch.setenv("TEST_NATIVE_INFERENCE_KEY", "user")
    with rig(certificates, monkeypatch, reply(completion())) as server:
        assert api.chat(
            MODEL, "test", max_tokens=16, allow_unpriced=True, config=profile
        ).data.content
    assert [item.path for item in server.requests] == [MODEL_PATH, POST_PATH]


def fail_post_body(monkeypatch, phase):
    handle = LoopbackTransport.handle_async_request
    observed = []

    class FailingBody(httpx.AsyncByteStream):
        def __init__(self, body):
            self.body = body

        async def __aiter__(self):
            async for chunk in self.body:
                yield chunk
            if phase == "read":
                observed.append("read")
                raise httpx.ReadError("synthetic incomplete response")

        async def aclose(self):
            await self.body.aclose()
            if phase == "close":
                observed.append("close")
                raise OSError("synthetic body close failure")

    async def failing_post(self, request):
        response = await handle(self, request)
        if request.method == "POST":
            response.stream = FailingBody(response.stream)
        return response

    monkeypatch.setattr(LoopbackTransport, "handle_async_request", failing_post)
    return observed


@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("phase", ["session", "response", "body"])
def test_cleanup_error_preserves_verified_result(
    certificates, monkeypatch, profile, tmp_path, streaming, phase
):
    target = tmp_path / "verified.json"
    close = HttpxTransport.__aexit__
    release = HttpxTransport._release

    async def failed_close(self, *args):
        await close(self, *args)
        raise YorungeError("transport_failed")

    async def failed_release(self, response, *args, **kwargs):
        failed = await release(self, response, *args, **kwargs)
        return failed or (response is not None and response.request.method == "POST")

    body_closes = None
    if phase == "session":
        monkeypatch.setattr(HttpxTransport, "__aexit__", failed_close)
    elif phase == "response":
        monkeypatch.setattr(HttpxTransport, "_release", failed_release)
    else:
        body_closes = fail_post_body(monkeypatch, "close")

    async def stream_result():
        async with api.chat_stream(
            MODEL, "test", max_tokens=16, allow_unpriced=True, config=profile, result_out=target
        ) as stream:
            records = [item async for item in stream]
        assert [item.event for item in records] == ["delta", "result"]
        return records[-1].payload

    if streaming:
        message = sse_delta("Merhaba", finish="stop") + b"data: [DONE]\n\n"
        with sse_rig(certificates, monkeypatch, sse_reply(message)) as server:
            result = asyncio.run(stream_result())
        assert result.data.request_id == "sse-id"
    else:
        with rig(certificates, monkeypatch, reply(completion(), request_id="cleanup")) as server:
            result = api.chat(
                MODEL, "test", max_tokens=16, allow_unpriced=True, config=profile, result_out=target
            )
        assert result.data.request_id == "cleanup"
    assert result.data.content == "Merhaba"
    assert json.loads(target.read_bytes()) == result.model_dump(mode="json")
    assert [item.path for item in server.requests] == [MODEL_PATH, POST_PATH]
    if body_closes is not None:
        assert body_closes == ["close"]


@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("phase", ["read", "close"])
def test_response_failure_requires_framing_and_valid_body(
    certificates, monkeypatch, profile, tmp_path, streaming, phase
):
    target = tmp_path / "verified.json"
    observed = fail_post_body(monkeypatch, phase)

    async def collect():
        async with api.chat_stream(
            MODEL, "test", max_tokens=16, allow_unpriced=True, config=profile, result_out=target
        ) as stream:
            return [item async for item in stream]

    if streaming:
        body = sse_delta("Merhaba", finish="stop")
        if phase == "read":
            body += b"data: [DONE]\n\n"
        with sse_rig(certificates, monkeypatch, sse_reply(body)) as server:
            records = asyncio.run(collect())
        assert [item.event for item in records] == ["delta", "error"]
        assert records[-1].payload.code == "stream_interrupted"
        assert records[-1].payload.details.request_id == "sse-id"
    else:
        body = completion() if phase == "read" else completion(choices=[])
        with rig(certificates, monkeypatch, reply(body, request_id="cleanup")) as server:
            with pytest.raises(YorungeError) as error:
                api.chat(
                    MODEL,
                    "test",
                    max_tokens=16,
                    allow_unpriced=True,
                    config=profile,
                    result_out=target,
                )
        assert error.value.code == "inference_uncertain"
        assert error.value.envelope()["details"] == {"request_id": "cleanup"}
    assert observed == [phase]
    assert not target.exists()
    assert [item.path for item in server.requests] == [MODEL_PATH, POST_PATH]


def test_sigint_during_model_read_does_not_indicate_post(certificates, monkeypatch, profile):
    read_model = inference_http.read_llm_model

    async def interrupt(*args):
        await read_model(*args)
        signal.raise_signal(signal.SIGINT)
        await asyncio.sleep(0)

    monkeypatch.setattr(inference_http, "read_llm_model", interrupt)
    with rig(certificates, monkeypatch, reply(completion())) as server:
        with pytest.raises(KeyboardInterrupt):
            api.chat(MODEL, "test", max_tokens=16, allow_unpriced=True, config=profile)
    assert [item.path for item in server.requests] == [MODEL_PATH]


def test_encoding_rejection_still_keeps_checked_request_id(certificates, monkeypatch, profile):
    rejected = Reply(headers=(("Content-Encoding", "gzip"), ("X-Request-ID", "edge/r42")))
    with rig(certificates, monkeypatch, rejected) as server:
        with pytest.raises(YorungeError) as error:
            api.chat(MODEL, "test", max_tokens=16, allow_unpriced=True, config=profile)
    assert error.value.code == "inference_uncertain"
    assert error.value.envelope()["details"] == {"request_id": "edge/r42"}
    assert [item.path for item in server.requests] == [MODEL_PATH, POST_PATH]


@pytest.mark.parametrize(
    "write_error, code",
    [(KeyboardInterrupt, "inference_cancelled"), (BrokenPipeError, "output_closed")],
)
def test_cli_output_failure_carries_completed_request_id(
    certificates, monkeypatch, profile, tmp_path, capsys, write_error, code
):
    class ClosedOutput:
        def write(self, _data):
            raise write_error

    prompt = tmp_path / "prompt.txt"
    prompt.write_text("Sentetik soru", encoding="utf-8")
    with (
        rig(certificates, monkeypatch, reply(completion(), request_id="pipe")),
        monkeypatch.context() as io,
    ):
        io.setattr("sys.stdout", ClosedOutput())
        assert (
            main(
                [
                    "inference",
                    "chat",
                    "--model-id",
                    MODEL,
                    "--max-tokens",
                    "16",
                    "--allow-unpriced",
                    "--config",
                    str(profile),
                    "--prompt-file",
                    str(prompt),
                    "--output",
                    "json",
                ]
            )
            == 6
        )
    error = json.loads(capsys.readouterr().err)
    assert error["code"] == code
    assert error["details"] == {"request_id": "pipe"}


def test_session_loop_error_after_decode_preserves_dispatch_id(certificates, monkeypatch, profile):
    from yorunge.application import inference as decoder

    parse = decoder.chat_result

    def call(*args):
        result = parse(*args)
        asyncio.get_running_loop().call_exception_handler(
            {"message": "synthetic owned-session failure", "exception": RuntimeError()}
        )
        return result

    monkeypatch.setattr(decoder, "chat_result", call)
    with rig(certificates, monkeypatch, reply(completion(), request_id="runner")):
        with pytest.raises(YorungeError) as error:
            api.chat(MODEL, "test", max_tokens=16, allow_unpriced=True, config=profile)
    assert error.value.code == "inference_uncertain"
    assert error.value.envelope()["details"] == {"request_id": "runner"}


def sse_delta(content=None, *, finish=None, model_id=MODEL):
    delta = {"content": content} if content is not None else {}
    return sse_frame(
        {
            "id": "stream-completion",
            "model": model_id,
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
        }
    )


def sse_frame(value):
    return b"data: " + json.dumps(value, ensure_ascii=False).encode() + b"\n\n"


def sse_reply(data, **options):
    return Reply(
        body=data,
        headers=(("Content-Type", "text/event-stream"), ("X-Request-ID", "sse-id")),
        **options,
    )


def sse_rig(certificates, monkeypatch, response):
    server = rig(certificates, monkeypatch, response)
    monkeypatch.setattr(
        inference_stream,
        "HttpxTransport",
        lambda: HttpxTransport(transport=server.transport(hostname="localhost")),
    )
    return server


def test_stream_cli_ndjson_keeps_v2_and_usage_for_split_frames(
    certificates, monkeypatch, profile, tmp_path, capsys
):
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("Bir kısa örnek", encoding="utf-8")
    stream = (
        b": keepalive\r\n\r\n"
        + sse_delta("Merhaba 🌱")
        + sse_delta(" dünya", finish="stop")
        + sse_frame({"model": MODEL, "choices": [], "usage": {"total_tokens": 13}})
        + b"data: [DONE]\r\n\r\n"
    )
    with sse_rig(certificates, monkeypatch, sse_reply(stream, chunk_size=3)) as server:
        assert (
            main(
                [
                    "inference",
                    "chat",
                    "--model-id",
                    MODEL,
                    "--max-tokens",
                    "16",
                    "--allow-unpriced",
                    "--config",
                    str(profile),
                    "--prompt-file",
                    str(prompt),
                    "--stream",
                    "--output",
                    "ndjson",
                ]
            )
            == 0
        )
    captured = capsys.readouterr()
    assert captured.err == ""
    events = [json.loads(line) for line in captured.out.splitlines()]
    assert [event["event"] for event in events] == ["delta", "delta", "result"]
    assert {event["schema_version"] for event in events} == {2}
    assert [event["sequence"] for event in events] == [1, 2, 3]
    assert len({event["stream_id"] for event in events}) == 1
    result = events[-1]["payload"]["data"]
    assert result["content"] == "Merhaba 🌱 dünya"
    assert result["usage"] == {"prompt_tokens": None, "completion_tokens": None, "total_tokens": 13}
    assert result["request_id"] == "sse-id"
    assert [item.path for item in server.requests] == [MODEL_PATH, POST_PATH]
    assert server.requests[-1].method == "POST"
    assert json.loads(server.requests[-1].body)["stream_options"] == {"include_usage": True}


@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("committed", [False, True])
@pytest.mark.parametrize("output", ["json", "ndjson"])
def test_cli_terminal_stays_single_through_stdout_interrupt(
    certificates, monkeypatch, profile, tmp_path, capsys, streaming, committed, output
):
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("test", encoding="utf-8")
    write_stdout = OutputRenderer._write_stdout
    write_utf8 = cli_output.write_utf8

    def interrupt_after_write(self, message, **kwargs):
        write_stdout(self, message, **kwargs)
        if kwargs.get("terminal"):
            signal.raise_signal(signal.SIGINT)

    def interrupt_before_commit(message, sink):
        write_utf8(message, sink)
        encoded = message.encode("utf-8") if isinstance(message, str) else message
        if output == "json" or b'"event":"result"' in encoded:
            signal.raise_signal(signal.SIGINT)

    if committed:
        monkeypatch.setattr(OutputRenderer, "_write_stdout", interrupt_after_write)
    else:
        monkeypatch.setattr(cli_output, "write_utf8", interrupt_before_commit)
    args = [
        "inference",
        "chat",
        "--model-id",
        MODEL,
        "--max-tokens",
        "16",
        "--allow-unpriced",
        "--config",
        str(profile),
        "--prompt-file",
        str(prompt),
        "--output",
        output,
    ]
    if streaming:
        args.append("--stream")
        body = sse_delta("önce ") + sse_delta("sonra", finish="stop") + b"data: [DONE]\n\n"
        server = sse_rig(certificates, monkeypatch, sse_reply(body))
    else:
        server = rig(certificates, monkeypatch, reply(completion()))
    with server:
        assert main(args) == (0 if committed else 6)
    captured = capsys.readouterr()
    if committed:
        assert captured.err == ""
    else:
        assert json.loads(captured.err)["code"] == "inference_cancelled"
    if output == "json":
        assert json.loads(captured.out)["data"]["content"] == (
            "önce sonra" if streaming else "Merhaba"
        )
    else:
        kinds = [json.loads(line)["event"] for line in captured.out.splitlines()]
        assert kinds == (["delta", "delta", "result"] if streaming else ["result"])
    assert [item.path for item in server.requests] == [MODEL_PATH, POST_PATH]


def test_sse_preserves_first_delta_after_split_bom(certificates, monkeypatch, profile):
    message = (
        b"\xef\xbb\xbf"
        + sse_delta("ilk")
        + sse_delta(" ikinci", finish="stop")
        + b"data: [DONE]\n\n"
    )

    async def read():
        async with api.chat_stream(
            MODEL, "test", max_tokens=16, allow_unpriced=True, config=profile
        ) as stream:
            return [item async for item in stream]

    with sse_rig(certificates, monkeypatch, sse_reply(message, chunk_size=1)):
        records = asyncio.run(read())
    assert records[-1].event == "result"
    assert all(item.event == "delta" for item in records[:-1])
    assert records[0].payload.content == "ilk"
    assert "".join(item.payload.content for item in records[:-1]) == "ilk ikinci"
    assert records[-1].payload.data.content == "ilk ikinci"


@pytest.mark.parametrize(
    "second, expected",
    [
        (sse_delta(finish="stop"), "stream_interrupted"),
        (sse_delta(finish="stop") + b"data: [DONE]\n\n" + sse_delta("late"), "inference_uncertain"),
        (sse_delta("different", model_id="wrong"), "inference_uncertain"),
        (sse_frame({"error": {"message": "bad"}}), "inference_uncertain"),
    ],
)
def test_v2_started_stream_reports_one_error_and_no_result(
    certificates, monkeypatch, profile, second, expected
):
    async def read():
        async with api.chat_stream(
            MODEL, "test", max_tokens=16, allow_unpriced=True, config=profile
        ) as stream:
            return [item async for item in stream]

    with sse_rig(certificates, monkeypatch, sse_reply(sse_delta("first") + second)) as server:
        records = asyncio.run(read())
    assert [item.event for item in records] == ["delta", "error"]
    assert records[-1].payload.code == expected
    assert records[-1].payload.details.request_id == "sse-id"
    assert [item.path for item in server.requests] == [MODEL_PATH, POST_PATH]


def test_sse_never_publishes_secret_split_across_deltas(certificates, monkeypatch, profile):
    stream = sse_delta("answer " + KEY[:8]) + sse_delta(KEY[8:]) + sse_delta(finish="stop")

    async def read():
        async with api.chat_stream(
            MODEL, "test", max_tokens=16, allow_unpriced=True, config=profile
        ) as owned:
            return [item async for item in owned]

    with sse_rig(certificates, monkeypatch, sse_reply(stream)):
        records = asyncio.run(read())
    assert [item.event for item in records] == ["delta", "error"]
    assert records[0].payload.content == "answer "
    assert KEY not in "".join(item.model_dump_json() for item in records)


@pytest.mark.parametrize("line_end", [b"\n", b"\r"])
def test_sse_early_exit_closes_without_terminal_or_replay(
    certificates, monkeypatch, profile, line_end
):
    first = sse_delta("first").replace(b"\n", line_end)
    release = threading.Event()
    wire = sse_reply(
        first + sse_delta(finish="stop") + b"data: [DONE]\n\n",
        chunk_size=len(first),
        after_first_chunk=lambda: release.wait(5),
    )

    async def read():
        async with asyncio.timeout(4):
            async with api.chat_stream(
                MODEL, "test", max_tokens=16, allow_unpriced=True, config=profile
            ) as stream:
                assert (await anext(stream)).payload.content == "first"

    with sse_rig(certificates, monkeypatch, wire) as server:
        try:
            asyncio.run(read())
        finally:
            release.set()
    assert [item.path for item in server.requests] == [MODEL_PATH, POST_PATH]


SUBPROCESS_CLIENT = """
import os,signal,socket,ssl,sys
from tests.fixtures.http_server import LoopbackTransport,loopback_sockets
from yorunge.adapters import inference_http, inference_stream
from yorunge.adapters.http_session import HttpSession
from yorunge.adapters.http_transport import HttpxTransport
from yorunge.cli import main, output
ca, port, *argv = sys.argv[1:]

# A readable pipe can precede the renderer's acknowledgement of the write.
signal_case = os.getenv("TEST_NATIVE_INFERENCE_SIGNAL_CASE")
if signal_case == "sigint":
    render = output.OutputRenderer.chat_event
    def signal_ready(self, event):
        render(self, event)
        if event.event == "delta":
            os.write(sys.stderr.fileno(), b"fixture delta acknowledged\\n")
    output.OutputRenderer.chat_event = signal_ready
elif signal_case == "sigint_during_write":
    write = output.write_utf8
    def interrupt_write(message, sink):
        write(message, sink)
        encoded = message.encode("utf-8") if isinstance(message, str) else message
        if b'"event":"delta"' in encoded:
            signal.raise_signal(signal.SIGINT)
    output.write_utf8 = interrupt_write

def transport():
    return HttpxTransport(
        transport=LoopbackTransport(int(port),ssl.create_default_context(cafile=ca))
    )
inference_stream.HttpxTransport = transport
inference_http.HttpSession = lambda: HttpSession(transport_factory=transport)
with loopback_sockets(socket.socket.connect,socket.socket.connect_ex,socket.getaddrinfo):
    raise SystemExit(main(argv))
"""


@pytest.mark.parametrize("action", ["sigint", "sigint_during_write", "pipe"])
def test_sse_process_cancellation_or_broken_pipe(
    certificates, monkeypatch, profile, tmp_path, action
):
    first = sse_delta("first")
    release = threading.Event()
    wire = sse_reply(
        first + sse_delta("second") + sse_delta(finish="stop") + b"data: [DONE]\n\n",
        chunk_size=len(first),
        after_first_chunk=lambda: release.wait(8),
    )
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("synthetic", encoding="utf-8")
    with sse_rig(certificates, monkeypatch, wire) as server:
        process = subprocess.Popen(
            [
                sys.executable,
                "-c",
                SUBPROCESS_CLIENT,
                str(certificates[0]),
                str(server.port),
                "inference",
                "chat",
                "--model-id",
                MODEL,
                "--max-tokens",
                "16",
                "--allow-unpriced",
                "--config",
                str(profile),
                "--prompt-file",
                str(prompt),
                "--stream",
                "--output",
                "ndjson",
            ],
            env={
                "PATH": os.environ["PATH"],
                "TEST_NATIVE_INFERENCE_KEY": KEY,
                "TEST_NATIVE_INFERENCE_SIGNAL_CASE": action,
            },
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                assert selector.select(timeout=8), "first delta never arrived before release"
                assert json.loads(process.stdout.readline())["event"] == "delta"
                if action == "sigint":
                    selector.unregister(process.stdout)
                    selector.register(process.stderr, selectors.EVENT_READ)
                    assert selector.select(timeout=6), "renderer never acknowledged the delta"
                    assert process.stderr.readline() == b"fixture delta acknowledged\n"
            if action == "sigint":
                process.send_signal(signal.SIGINT)
                stdout, stderr = process.communicate(timeout=6)
                assert stderr == b"", stderr
                event = json.loads(stdout)
                assert event["event"] == "error"
                assert event["payload"]["code"] == "inference_cancelled"
            elif action == "sigint_during_write":
                stdout, stderr = process.communicate(timeout=6)
                assert stdout == b"", stdout
                assert json.loads(stderr)["code"] == "inference_cancelled"
            else:
                process.stdout.close()
                release.set()
                process.wait(timeout=6)
                assert json.loads(process.stderr.read())["code"] == "output_closed"
            assert process.returncode == 6
        finally:
            release.set()
            if process.poll() is None:
                process.kill()
                process.wait(timeout=6)
            if not process.stdout.closed:
                process.stdout.close()
            process.stderr.close()
    assert [item.path for item in server.requests] == [MODEL_PATH, POST_PATH]


@pytest.mark.parametrize("coalesced", [False, True])
def test_consumer_work_is_not_cancelled_by_stream_deadline(
    certificates, monkeypatch, profile, coalesced
):
    monkeypatch.setattr(inference_http, "SECONDS", 1.0)
    first = sse_delta("first")
    if coalesced:
        first += sse_delta("buffered")
    held = threading.Event()
    wire = sse_reply(
        first + sse_delta(finish="stop"),
        chunk_size=len(first),
        after_first_chunk=lambda: held.wait(4),
    )

    async def read():
        async with api.chat_stream(
            MODEL, "test", max_tokens=16, allow_unpriced=True, config=profile
        ) as stream:
            assert (await anext(stream)).event == "delta"
            await asyncio.sleep(1.05)
            result = await anext(stream)
            assert result.event == "error"
            assert result.payload.details.request_id == "sse-id"
            assert asyncio.current_task().cancelling() == 0

    with sse_rig(certificates, monkeypatch, wire) as server:
        try:
            asyncio.run(read())
        finally:
            held.set()
    assert [item.path for item in server.requests] == [MODEL_PATH, POST_PATH]


def test_foreign_task_cannot_close_owned_sse(certificates, monkeypatch, profile):
    async def read():
        async with api.chat_stream(
            MODEL, "test", max_tokens=16, allow_unpriced=True, config=profile
        ) as stream:
            assert (await anext(stream)).event == "delta"
            foreign_close = asyncio.create_task(stream.__aexit__(None, None, None))
            with pytest.raises(YorungeError) as error:
                await foreign_close
            assert error.value.code == "invalid_request"
            assert (await anext(stream)).event == "result"

    wire = sse_reply(sse_delta("first", finish="stop") + b"data: [DONE]\n\n")
    with sse_rig(certificates, monkeypatch, wire):
        asyncio.run(read())


@pytest.mark.parametrize("split", [False, True])
def test_sse_crlf_budget_is_independent_of_chunk_boundary(split):
    from yorunge.application.inference_stream import SSE_FRAME_LIMIT, SseFrames
    from yorunge.domain.credentials import SecretValue

    frames = SseFrames(SecretValue(KEY))
    line = b"data: " + b"x" * (SSE_FRAME_LIMIT - len(b"data: ") - 1)
    chunks = (line + b"\r", b"\n\n") if split else (line + b"\r\n\n",)
    with pytest.raises(YorungeError) as error:
        for chunk in chunks:
            list(frames.feed(chunk))
    assert error.value.code == "invalid_response"


def test_sse_multi_byte_credential_prefix_is_never_released():
    from yorunge.application.inference_stream import DeltaGuard
    from yorunge.domain.credentials import SecretValue

    guard = DeltaGuard(SecretValue("éééé"))
    assert guard.feed("prefix éé") == "prefix "
    with pytest.raises(YorungeError) as error:
        guard.feed("éé suffix")
    assert error.value.code == "invalid_response"


@pytest.mark.parametrize("kind", [b":", b"id:", b"retry:", b"extension:"])
def test_sse_ignored_fields_are_still_secret_checked(kind):
    from yorunge.application.inference_stream import SseFrames
    from yorunge.domain.credentials import SecretValue

    frames = SseFrames(SecretValue(KEY))
    records = frames.feed(kind + b" " + KEY.encode() + b"\n\n")
    with pytest.raises(YorungeError) as error:
        next(records)
    assert error.value.code == "invalid_response"


def test_sse_truncation_after_invisible_record_is_a_stream_interruption(
    certificates, monkeypatch, profile
):
    first = sse_delta()
    wire = sse_reply(
        first + sse_delta("unused") + sse_delta(finish="stop"),
        truncate_at=len(first),
    )

    async def read():
        async with api.chat_stream(
            MODEL, "test", max_tokens=16, allow_unpriced=True, config=profile
        ) as stream:
            with pytest.raises(YorungeError) as error:
                await anext(stream)
        return error.value

    with sse_rig(certificates, monkeypatch, wire) as server:
        error = asyncio.run(read())
    assert error.code == "stream_interrupted"
    assert error.envelope()["details"] == {"request_id": "sse-id"}
    assert [item.path for item in server.requests] == [MODEL_PATH, POST_PATH]


def test_partial_usage_cannot_exceed_total():
    from yorunge.application.inference import usage

    with pytest.raises(YorungeError) as error:
        usage({"prompt_tokens": 7, "total_tokens": 3})
    assert error.value.code == "invalid_response"


def test_stream_process_first_sigint_interrupts_an_unread_full_pipe(
    certificates, monkeypatch, profile, tmp_path
):
    output = sse_delta("a" * 61000) + sse_delta("b" * 61000, finish="stop") + b"data: [DONE]\n\n"
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("synthetic", encoding="utf-8")
    with sse_rig(certificates, monkeypatch, sse_reply(output)) as server:
        process = subprocess.Popen(
            [
                sys.executable,
                "-c",
                SUBPROCESS_CLIENT,
                str(certificates[0]),
                str(server.port),
                "inference",
                "chat",
                "--model-id",
                MODEL,
                "--max-tokens",
                "16",
                "--allow-unpriced",
                "--config",
                str(profile),
                "--prompt-file",
                str(prompt),
                "--stream",
                "--output",
                "ndjson",
            ],
            env={"PATH": os.environ["PATH"], "TEST_NATIVE_INFERENCE_KEY": KEY},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                assert selector.select(timeout=8), "stream never started writing output"
            # Keep stdout unread until after exit, including the time taken to fill the pipe.
            time.sleep(0.2)
            assert process.poll() is None
            process.send_signal(signal.SIGINT)
            assert process.wait(timeout=4) == 6
            assert json.loads(process.stderr.read())["details"] == {"request_id": "sse-id"}
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=6)
            process.stdout.close()
            process.stderr.close()
    assert [item.path for item in server.requests] == [MODEL_PATH, POST_PATH]


def test_embedding_vectors_restore_input_order_and_publish(
    certificates, monkeypatch, profile, tmp_path, capsys
):
    query = tmp_path / "texts.json"
    query.write_text('["birinci","ikinci"]', encoding="utf-8")
    target = tmp_path / "vectors.json"
    response = reply(
        {
            "model": MODEL,
            "data": [
                {"index": 1, "embedding": [0.4, 0]},
                {"index": 0, "embedding": [0.1, -0.2]},
            ],
            "usage": {"prompt_tokens": 4, "total_tokens": 4},
        },
        request_id="vector-request",
    )
    with rig(
        certificates, monkeypatch, response, task="embedding", endpoint="/v1/embeddings"
    ) as server:
        assert (
            main(
                [
                    "inference",
                    "embed",
                    "--model-id",
                    MODEL,
                    "--input-file",
                    str(query),
                    "--config",
                    str(profile),
                    "--allow-unpriced",
                    "--result-out",
                    str(target),
                    "--output",
                    "json",
                ]
            )
            == 0
        )
    captured = capsys.readouterr()
    assert captured.err == ""
    assert captured.out.encode() == target.read_bytes()
    result = json.loads(captured.out)["data"]
    assert result["dimension"] == 2
    assert result["vectors"] == [
        {"index": 0, "values": [0.1, -0.2]},
        {"index": 1, "values": [0.4, 0.0]},
    ]
    assert result["usage"]["completion_tokens"] is None
    assert [(row.method, row.path) for row in server.requests] == [
        ("GET", MODEL_PATH),
        ("POST", "/v1/embeddings"),
    ]
    assert json.loads(server.requests[-1].body) == {"model": MODEL, "input": ["birinci", "ikinci"]}


@pytest.mark.parametrize(
    "rows",
    [
        [{"index": 0, "embedding": [1]}],
        [{"index": 0, "embedding": [1]}, {"index": 0, "embedding": [2]}],
        [{"index": False, "embedding": [1]}, {"index": 1, "embedding": [2]}],
        [{"index": 0, "embedding": [1]}, {"index": 2, "embedding": [2]}],
        [{"index": 0, "embedding": [1]}, {"index": 1, "embedding": [1, 2]}],
        [{"index": 0, "embedding": [1]}, {"index": 1, "embedding": [False]}],
        [{"index": 0, "embedding": [1]}, {"index": 1, "embedding": [float("nan")]}],
    ],
)
def test_bad_embedding_rows_are_uncertain_without_second_post(
    certificates, monkeypatch, profile, rows
):
    response = reply({"model": MODEL, "data": rows}, request_id="bad-vector")
    with rig(
        certificates, monkeypatch, response, task="embedding", endpoint="/v1/embeddings"
    ) as server:
        with pytest.raises(YorungeError) as error:
            api.embed(MODEL, ["first", "second"], allow_unpriced=True, config=profile)
    assert error.value.code == "inference_uncertain"
    assert len(server.requests) == 2


def test_qwen_embedding_width_fits_bounded_json_result(certificates, monkeypatch, profile):
    count, width = 12, 4096
    response = reply(
        {
            "model": MODEL,
            "data": [{"index": index, "embedding": [0.5] * width} for index in range(count)],
        }
    )
    with rig(certificates, monkeypatch, response, task="embedding", endpoint="/v1/embeddings"):
        data = api.embed(
            MODEL, [f"item {i}" for i in range(count)], allow_unpriced=True, config=profile
        ).data
    assert len(data.vectors) == count
    assert data.dimension == width
    assert data.vectors[-1].index == count - 1
    assert data.vectors[-1].values == (0.5,) * width


@pytest.mark.parametrize("top_n", [1, 2, 3])
def test_rerank_scores_all_documents_then_keeps_requested_prefix(
    certificates, monkeypatch, profile, top_n
):
    response = reply(
        {
            "results": [
                {"index": 2, "relevance_score": 0.2},
                {"index": 1, "relevance_score": 0.7},
                {"index": 0, "relevance_score": 0.7},
            ],
        }
    )
    with rig(certificates, monkeypatch, response, task="rerank", endpoint="/v1/rerank") as server:
        data = api.rerank(
            MODEL, "q", ("a", "b", "c"), top_n=top_n, allow_unpriced=True, config=profile
        ).data
    assert data.documents_scored == 3
    assert [(row.index, row.score) for row in data.results] == [(0, 0.7), (1, 0.7), (2, 0.2)][
        :top_n
    ]
    assert data.usage is None
    assert json.loads(server.requests[-1].body) == {
        "model": MODEL,
        "query": "q",
        "documents": ["a", "b", "c"],
    }


@pytest.mark.parametrize(
    "rows",
    [
        [{"index": 1, "relevance_score": 0.5}],
        [{"index": 0, "relevance_score": 0.5}, {"index": 0, "relevance_score": 0.4}],
        [{"index": 0, "relevance_score": 0.5}, {"index": 1, "relevance_score": float("inf")}],
    ],
)
def test_rerank_rejects_incomplete_or_invalid_scores(certificates, monkeypatch, profile, rows):
    with rig(
        certificates, monkeypatch, reply({"results": rows}), task="rerank", endpoint="/v1/rerank"
    ):
        with pytest.raises(YorungeError) as error:
            api.rerank(
                MODEL, "q", ["first", "second"], top_n=1, allow_unpriced=True, config=profile
            )
    assert error.value.code == "inference_uncertain"


def test_rerank_cli_shows_original_index_without_echoing_documents(
    certificates, monkeypatch, profile, tmp_path, capsys
):
    source = tmp_path / "query.json"
    source.write_text('{"query":"q","documents":["hidden phrase","text two"]}', encoding="utf-8")
    response = reply(
        {
            "model": MODEL,
            "results": [{"index": 0, "relevance_score": 0}, {"index": 1, "relevance_score": 1}],
        }
    )
    with rig(certificates, monkeypatch, response, task="rerank", endpoint="/v1/rerank") as server:
        assert (
            main(
                [
                    "inference",
                    "rerank",
                    "--model-id",
                    MODEL,
                    "--input-file",
                    str(source),
                    "--top-n",
                    "1",
                    "--config",
                    str(profile),
                    "--allow-unpriced",
                ]
            )
            == 0
        )
    captured = capsys.readouterr()
    assert captured.err == ""
    assert "Belge 1 · skor 1.0" in captured.out
    assert "hidden phrase" not in captured.out
    assert [item.path for item in server.requests] == [MODEL_PATH, "/v1/rerank"]


def test_batch_limits_and_cost_gate_are_checked_before_catalog(certificates, monkeypatch, profile):
    with rig(certificates, monkeypatch, reply(completion())) as server:
        with pytest.raises(YorungeError) as embed_cost:
            api.embed(MODEL, ["valid"], config=profile)
        with pytest.raises(YorungeError) as embed_count:
            api.embed(MODEL, ["item"] * 13, allow_unpriced=True, config=profile)
        with pytest.raises(YorungeError) as rerank_top:
            api.rerank(MODEL, "q", ["item"], top_n=2, allow_unpriced=True, config=profile)
    assert embed_cost.value.code == "approval_required"
    assert embed_count.value.code == rerank_top.value.code == "invalid_request"
    assert not server.requests


@pytest.mark.parametrize("provider_model", [None, "another"])
def test_embedding_model_field_is_optional_but_must_match_when_present(
    certificates, monkeypatch, profile, provider_model
):
    body = {"data": [{"index": 0, "embedding": [0.5]}]}
    if provider_model is not None:
        body["model"] = provider_model
    with rig(
        certificates, monkeypatch, reply(body), task="embedding", endpoint="/v1/embeddings"
    ) as server:
        if provider_model is None:
            result = api.embed(MODEL, ["input"], allow_unpriced=True, config=profile)
            assert result.data.model_id == MODEL
        else:
            with pytest.raises(YorungeError) as error:
                api.embed(MODEL, ["input"], allow_unpriced=True, config=profile)
            assert error.value.code == "inference_uncertain"
    assert [item.path for item in server.requests] == [MODEL_PATH, "/v1/embeddings"]


def test_embed_payload_byte_budget_matches_ndjson_and_no_clobber_file_in_process(
    certificates, monkeypatch, profile, tmp_path
):
    count = 12
    vector = [float("-1.2345678901234567e-7")] * 3548 + [0] * 548
    response = Reply(
        body=json.dumps(
            {
                "model": MODEL,
                "data": [{"index": index, "embedding": vector} for index in range(count)],
            },
            separators=(",", ":"),
        ).encode()
    )
    source = tmp_path / "input.json"
    source.write_text(json.dumps([f"item {index}" for index in range(count)]))
    out = tmp_path / "vectors.json"
    with rig(
        certificates, monkeypatch, response, task="embedding", endpoint="/v1/embeddings"
    ) as server:
        command = [
            sys.executable,
            "-c",
            SUBPROCESS_CLIENT,
            str(certificates[0]),
            str(server.port),
            "inference",
            "embed",
            "--model-id",
            MODEL,
            "--input-file",
            str(source),
            "--config",
            str(profile),
            "--allow-unpriced",
            "--result-out",
            str(out),
            "--output",
            "ndjson",
        ]
        env = {"PATH": os.environ["PATH"], "TEST_NATIVE_INFERENCE_KEY": KEY}
        delivered = subprocess.run(command, env=env, capture_output=True, timeout=20)
        assert delivered.returncode == 0, delivered.stderr
        assert delivered.stderr == b""
        original = out.read_bytes()
        assert json.loads(delivered.stdout)["payload"] == json.loads(original)
        assert b'"payload":' + original.rstrip(b"\n") in delivered.stdout
        clash = subprocess.run(command, env=env, capture_output=True, timeout=20)
        assert clash.returncode == 2
        assert clash.stdout == b""
        assert json.loads(clash.stderr)["code"] == "inference_output_exists"
        assert out.read_bytes() == original
    assert [item.path for item in server.requests] == [MODEL_PATH, "/v1/embeddings"]


@pytest.mark.parametrize(
    "pair",
    [
        ("9007199254740992", "9007199254740993"),
        ("0.000000010000000000000000001", "0.000000010000000000000000002"),
    ],
)
def test_rerank_sorts_provider_scores_before_float_rounding(
    certificates, monkeypatch, profile, pair
):
    left, right = pair
    raw = (
        '{"results":[{"index":0,"relevance_score":'
        + left
        + '},{"index":1,"relevance_score":'
        + right
        + "}]}"
    ).encode()
    with rig(certificates, monkeypatch, Reply(body=raw), task="rerank", endpoint="/v1/rerank"):
        result = api.rerank(
            MODEL, "q", ["first", "second"], top_n=1, allow_unpriced=True, config=profile
        )
    assert result.data.results[0].index == 1
