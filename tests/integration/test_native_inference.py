"""Native chat through a real TLS connection with synthetic credentials only."""

from __future__ import annotations

import json
import socket

import pytest

from tests.fixtures.http_server import Reply, TlsServer, certificate, loopback_sockets
from yorunge import api
from yorunge.adapters import inference_http
from yorunge.adapters.http_session import HttpSession
from yorunge.adapters.http_transport import HttpxTransport
from yorunge.cli import main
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


def rig(certificates, monkeypatch, response, *, task="chat"):
    server = TlsServer(
        certificates,
        {
            MODEL_PATH: reply({"id": MODEL, "task": task, "created": 1}),
            POST_PATH: response,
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
    assert [item.path for item in server.requests] == [MODEL_PATH, POST_PATH]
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
    with rig(certificates, monkeypatch, Reply(status=status)) as server:
        with pytest.raises(YorungeError) as error:
            api.chat(MODEL, "test", max_tokens=16, allow_unpriced=True, config=profile)
    assert error.value.code == code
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
