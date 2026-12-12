"""Owned HTTP/1.1 byte transport; endpoint semantics stay in application adapters."""

from __future__ import annotations

import asyncio
import logging
import math
import os
import random
import ssl
import sys
import threading
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager, contextmanager, nullcontext
from contextvars import ContextVar
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from http.cookiejar import Cookie, CookieJar, DefaultCookiePolicy
from types import TracebackType
from typing import Protocol, TypeVar
from urllib.request import Request

import httpx

from yorunge.application.http_transport import (
    CHUNK_SIZE,
    HttpBodyCleanupFailure,
    HttpRequest,
    HttpResponseFailure,
    HttpStatusFailure,
    checked_request_id,
)
from yorunge.domain.errors import ErrorCode, YorungeError

_PRIVATE_HTTP: ContextVar[bool] = ContextVar("yorunge_private_http", default=False)
_TRANSIENT = frozenset({408, 429, 502, 503, 504})


class _PrivateLogs(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return not _PRIVATE_HTTP.get()


_LOG_FILTER = _PrivateLogs()
_LOG_LOCK = threading.Lock()


@contextmanager
def _private_logs() -> Iterator[None]:
    # Logger filters, rather than global levels/handlers, leave unrelated callers intact.
    names = {"httpx", "httpcore"} | {
        name for name in tuple(logging.Logger.manager.loggerDict) if name.startswith("httpcore.")
    }
    # Keep one inert filter installed: removing filters during another session's
    # logging iteration could skip the remaining filter and expose its record.
    with _LOG_LOCK:
        for name in names:
            logging.getLogger(name).addFilter(_LOG_FILTER)
    token = _PRIVATE_HTTP.set(True)
    try:
        yield
    finally:
        _PRIVATE_HTTP.reset(token)


class _NoCookies(DefaultCookiePolicy):
    def set_ok(self, cookie: Cookie, request: Request) -> bool:
        return False

    def return_ok(self, cookie: Cookie, request: Request) -> bool:
        return False


class _BodyLimit(Protocol):
    @property
    def max_bytes(self) -> int: ...


def _remaining(deadline: float) -> float:
    valid = type(deadline) in (int, float)
    try:
        valid = valid and math.isfinite(deadline)
    except OverflowError:
        valid = False
    if not valid:
        raise YorungeError("invalid_request")
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise YorungeError("transport_timeout")
    return remaining


def _retry_wait(value: str | None) -> float:
    jitter = random.uniform(0.0, 0.25)
    if value is None or len(value) > 128 or not value.isascii():
        return jitter
    if value.isdigit():
        return max(jitter, float(int(value)))
    try:
        when = parsedate_to_datetime(value)
        if when.tzinfo is None or when.utcoffset() is None:
            return jitter
        return max(jitter, (when.astimezone(UTC) - datetime.now(UTC)).total_seconds())
    except (ValueError, TypeError, OverflowError):
        return jitter


def _tls_failure(error: BaseException) -> bool:
    seen: set[int] = set()
    while id(error) not in seen:
        seen.add(id(error))
        if isinstance(error, ssl.SSLError):
            return True
        cause = error.__cause__ or error.__context__
        if cause is None:
            return False
        error = cause
    return False


def _bounded_headers(response: httpx.Response) -> bool:
    raw = response.headers.raw
    return (
        len(raw) <= 64
        and sum(len(key) + len(value) for key, value in raw) <= 65536
        and all(len(key) <= 128 and len(value) <= 16384 for key, value in raw)
    )


def _response_request_id(response: httpx.Response, request: _BodyLimit) -> str | None:
    if (
        isinstance(request, HttpRequest)
        and request.method == "POST"
        and request.credential is not None
        and _bounded_headers(response)
    ):
        ids = response.headers.get_list("x-request-id")
        if len(ids) == 1:
            return checked_request_id(ids[0], request.credential.secret)
    return None


class _Response:
    def __init__(self, response: httpx.Response, request: _BodyLimit) -> None:
        self.status_code = response.status_code
        self.headers = tuple(response.headers.multi_items())
        self.pull_deadline: float | None = None
        self._raw_response, self._request = response, request
        self._task = asyncio.current_task()
        self._closed, self._used = False, False

    def _owner(self) -> None:
        if self._closed or asyncio.current_task() is not self._task:
            raise YorungeError("invalid_request")

    def chunks(self) -> AsyncIterator[bytes]:
        self._owner()
        if self._used:
            raise YorungeError("invalid_request")
        self._used = True
        return _Chunks(self)


class _BodyStream(httpx.AsyncByteStream):
    def __init__(self, stream: httpx.AsyncByteStream) -> None:
        self._stream = stream
        self.exhausted = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        async for chunk in self._stream:
            yield chunk
        self.exhausted = True

    async def aclose(self) -> None:
        await self._stream.aclose()


class _Chunks(AsyncIterator[bytes]):
    def __init__(self, response: _Response) -> None:
        self._response = response
        raw = response._raw_response
        self._body: _BodyStream | None = None
        if isinstance(raw.stream, httpx.AsyncByteStream):
            # HTTPX closes the response before aiter_raw() reports EOF. Record
            # normal exhaustion first so a close failure stays distinct from a short body.
            self._body = _BodyStream(raw.stream)
            raw.stream = self._body
        # HTTPX's fixed-size chunker aggregates small reads until CHUNK_SIZE or
        # EOF. Preserve their latency, splitting only already available bytes.
        self._raw = raw.aiter_raw()
        self._pending = b""
        self._size = 0

    async def __anext__(self) -> bytes:
        deadline = self._response.pull_deadline
        if deadline is None:
            return await self._read()
        try:
            with _private_logs():
                async with asyncio.timeout(_remaining(deadline)):
                    return await self._read()
        except TimeoutError:
            pass
        raise YorungeError("transport_timeout")

    async def _read(self) -> bytes:
        self._response._owner()
        if self._pending:
            available, self._pending = self._pending[:CHUNK_SIZE], self._pending[CHUNK_SIZE:]
            return available
        chunk: bytes | None = None
        failure: ErrorCode | None = None
        try:
            chunk = await anext(self._raw)
        except (TimeoutError, httpx.TimeoutException):
            failure = "transport_timeout"
        except (httpx.HTTPError, OSError):
            failure = "transport_failed"
        if failure == "transport_failed" and self._body is not None and self._body.exhausted:
            raise HttpBodyCleanupFailure()
        if failure is not None:
            raise YorungeError(failure)
        assert chunk is not None
        self._response._owner()
        self._size += len(chunk)
        if self._size > self._response._request.max_bytes:
            raise YorungeError("invalid_response")
        chunk, self._pending = chunk[:CHUNK_SIZE], chunk[CHUNK_SIZE:]
        return chunk


_ResponseT = TypeVar("_ResponseT", bound=_Response)


class _ResponseContext(AbstractAsyncContextManager[_ResponseT]):
    def __init__(self, context: AbstractAsyncContextManager[_ResponseT]) -> None:
        self._context = context
        self._task: asyncio.Task[object] | None = None
        self._entered, self._closed = False, False

    async def __aenter__(self) -> _ResponseT:
        if self._entered or self._closed:
            raise YorungeError("invalid_request")
        self._task, self._entered = asyncio.current_task(), True
        try:
            return await self._context.__aenter__()
        except BaseException:
            self._closed = True
            raise

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool | None:
        # Check BEFORE resuming the generator or changing its timeout/ContextVar.
        if self._closed or not self._entered or asyncio.current_task() is not self._task:
            raise YorungeError("invalid_request")
        self._closed = True
        try:
            return await self._context.__aexit__(exc_type, exc, traceback)
        except YorungeError as error:
            # contextlib may attach the exception injected at yield to a mapped
            # failure; the public failure must not retain that private chain.
            error.__context__ = None
            error.__cause__ = None
            raise


class HttpxTransport:
    """An explicit loop/thread/PID-owned session; each response also owns its task."""

    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        # Injection is for trusted composition/tests, never a config/CLI policy bypass.
        self._transport = transport
        self._client: httpx.AsyncClient | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread, self._pid = threading.current_thread(), os.getpid()
        self._closed = False
        self._responses: set[httpx.Response] = set()
        self._slots = asyncio.Semaphore(2)

    async def __aenter__(self) -> HttpxTransport:
        if self._closed or self._client is not None:
            raise YorungeError("invalid_request")
        self._owner()
        try:
            transport = self._transport
            if transport is None:
                context = httpx.create_ssl_context(trust_env=False)
                # CPython accepts None; the bundled ssl typing stub declares only str.
                context.keylog_filename = None  # type: ignore[assignment]
                transport = httpx.AsyncHTTPTransport(
                    verify=context,
                    retries=0,
                    trust_env=False,
                    limits=httpx.Limits(max_connections=2, max_keepalive_connections=2),
                )
            self._client = httpx.AsyncClient(
                transport=transport,
                trust_env=False,
                follow_redirects=False,
                cookies=CookieJar(policy=_NoCookies()),
                auth=None,
                http2=False,
            )
            await self._client.__aenter__()
        except (OSError, httpx.HTTPError):
            self._closed = True
        if self._closed:
            raise YorungeError("transport_failed")
        return self

    def _owner(self) -> None:
        if self._thread is not threading.current_thread() or self._pid != os.getpid():
            raise YorungeError("invalid_request")
        loop = asyncio.get_running_loop()
        if self._loop is None:
            self._loop = loop
        elif self._loop is not loop:
            raise YorungeError("invalid_request")

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._owner()
        self._closed = True
        client = self._client
        if client is not None:
            with _private_logs():
                failed = False
                try:
                    for response in tuple(self._responses):
                        try:
                            await response.aclose()
                        except (OSError, httpx.HTTPError):
                            failed = True
                    try:
                        await client.aclose()
                    except (OSError, httpx.HTTPError):
                        failed = True
                finally:
                    client.cookies.clear()
                if failed and exc is None:
                    raise YorungeError("transport_failed") from None

    async def _pause(self, delay: float, deadline: float) -> bool:
        if delay >= _remaining(deadline):
            return False
        await asyncio.sleep(delay)
        return True

    async def _send(self, request: HttpRequest, deadline: float) -> httpx.Response:
        try:
            return await self._attempts(request, deadline)
        except OSError:
            pass
        raise YorungeError("transport_failed")

    @staticmethod
    def _wire_request(request: HttpRequest, deadline: float) -> httpx.Request:
        remaining = _remaining(deadline)
        timeout = httpx.Timeout(
            min(5.0, remaining), connect=min(5.0, remaining), pool=min(1.0, remaining)
        )
        wire = httpx.Request(
            request.method,
            request.url,
            headers=request.wire_headers(),
            content=request.content,
            extensions={"timeout": timeout.as_dict()},
        )
        if str(wire.url) != request.url:
            raise YorungeError("invalid_service_target")
        return wire

    async def _attempts(self, request: HttpRequest, deadline: float) -> httpx.Response:
        client = self._client
        assert client is not None
        attempts = 2 if request.read_only else 1
        for attempt in range(attempts):
            wire = self._wire_request(request, deadline)
            try:
                response = await client.send(wire, stream=True, auth=None, follow_redirects=False)
            except (httpx.ConnectError, httpx.ConnectTimeout) as error:
                if (
                    attempt + 1 < attempts
                    and not _tls_failure(error)
                    and await self._pause(_retry_wait(None), deadline)
                ):
                    continue
                raise
            finally:
                client.cookies.clear()
            if response.status_code in _TRANSIENT and attempt + 1 < attempts:
                wait = _retry_wait(response.headers.get("retry-after"))
                await response.aclose()
                if await self._pause(wait, deadline):
                    continue
                raise HttpStatusFailure(response.status_code)
            return response
        raise AssertionError("bounded attempts exhausted")

    def open(self, request: HttpRequest, *, deadline: float) -> _ResponseContext[_Response]:
        return _ResponseContext(self._open(request, deadline=deadline))

    def open_pull(self, request: HttpRequest, *, deadline: float) -> _ResponseContext[_Response]:
        """Use one deadline without cancelling caller work between explicit stream reads."""
        return _ResponseContext(self._open(request, deadline=deadline, pull=True))

    async def _release(
        self,
        response: httpx.Response | None,
        view: _Response | None,
        acquired: bool,
        *,
        shield: bool = False,
    ) -> bool:
        failed = False
        if view is not None:
            view._closed = True
        try:
            if response is not None:
                try:
                    if shield:  # a cancel landing in the close must not leave the connection open
                        closing = asyncio.ensure_future(response.aclose())
                        closing.add_done_callback(lambda task: task.cancelled() or task.exception())
                        await asyncio.shield(closing)
                    else:
                        await response.aclose()
                except (OSError, httpx.HTTPError):
                    failed = True
                finally:
                    self._responses.discard(response)
        finally:
            assert self._client is not None
            self._client.cookies.clear()
            if acquired:
                self._slots.release()
        return failed

    @staticmethod
    def _view(response: httpx.Response, request: _BodyLimit) -> _Response:
        if not 200 <= response.status_code < 300:
            raise HttpStatusFailure(
                response.status_code, request_id=_response_request_id(response, request)
            )
        if not _bounded_headers(response):
            raise YorungeError("invalid_response")
        encoding = response.headers.get("content-encoding", "identity")
        if encoding.lower().strip() != "identity":
            raise HttpResponseFailure(
                "invalid_response", request_id=_response_request_id(response, request)
            )
        return _Response(response, request)

    @asynccontextmanager
    async def _open(
        self, request: HttpRequest, *, deadline: float, pull: bool = False
    ) -> AsyncIterator[_Response]:
        self._owner()
        if self._closed or self._client is None or not isinstance(request, HttpRequest):
            raise YorungeError("invalid_request")
        remaining = _remaining(deadline)
        # Loop clocks need not share time.monotonic's epoch.
        end = asyncio.get_running_loop().time() + remaining
        response: httpx.Response | None = None
        view: _Response | None = None
        acquired = False
        failure: ErrorCode | None = None
        with nullcontext() if pull else _private_logs():
            try:
                async with asyncio.timeout_at(end) as timeout:
                    with _private_logs() if pull else nullcontext():
                        async with asyncio.timeout(min(1.0, _remaining(deadline))):
                            await self._slots.acquire()
                        acquired = True
                        response = await self._send(request, deadline)
                        self._responses.add(response)
                        view = self._view(response, request)
                    if pull:
                        view.pull_deadline = deadline
                        timeout.reschedule(None)
                    yield view
                    _remaining(deadline)
            except (TimeoutError, httpx.TimeoutException):
                failure = "transport_timeout"
            except httpx.InvalidURL:
                failure = "invalid_request"
            except httpx.HTTPError:
                failure = "transport_failed"
            finally:
                pending_error = sys.exc_info()[0] is not None
                with _private_logs() if pull else nullcontext():
                    close_failed = await self._release(response, view, acquired)
                if close_failed and not pending_error and failure is None:
                    failure = "transport_failed"
        # Raising outside except/finally removes private HTTPX request/context chains.
        if failure is not None:
            raise YorungeError(failure)
