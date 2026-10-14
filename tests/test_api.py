"""Unit tests for custom_components/intergas_xtend/api.py.

Two groups:

* Parser tests call ``XtendApi._parse_stats`` directly with a body string.
* Round-trip tests run ``XtendApi.async_get_stats`` against a small ``aiohttp.web``
  app started by the ``aiohttp_server`` fixture (pytest-aiohttp). The app listens on
  127.0.0.1, the only host the Home Assistant test plugin allows sockets for. The
  client is pointed at ``host:port`` of that server, so the request goes over a real
  TCP connection and the whole aiohttp path (timeout, status, body) is exercised.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
import json
from pathlib import Path

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestServer
import pytest

from custom_components.intergas_xtend import api as api_module
from custom_components.intergas_xtend.api import (
    XtendApi,
    XtendAuthError,
    XtendConnectionError,
    XtendError,
    XtendResponseError,
)
from custom_components.intergas_xtend.const import (
    AUTH_PATH,
    PARAMS_PATH,
    RESET_WARNING_PATH,
    SERVICE_CODE,
    STATS_FIELDS,
    STATS_PATH,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"

Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]
ServerFactory = Callable[[Handler], Awaitable[TestServer]]


# --------------------------------------------------------------------------- #
# Parser                                                                       #
# --------------------------------------------------------------------------- #


def test_parse_fixture_returns_stats_unchanged() -> None:
    # Verify step of the parser item: 32 keys, firmware string stays a string.
    # The capture predates the statistics fields, so it is a subset of
    # STATS_FIELDS.
    body = (FIXTURES / "stats_values.json").read_text(encoding="utf-8")
    stats = XtendApi._parse_stats(body)
    assert isinstance(stats, dict)
    assert len(stats) == 32
    assert set(stats) < set(STATS_FIELDS)
    assert stats["47e0"] == "V1.20-"
    assert stats == json.loads(body)["stats"]


def test_parse_keeps_ints_and_sentinels_raw() -> None:
    # No scaling and no sentinel handling in api.py; that is the sensor layer.
    body = (FIXTURES / "stats_values.json").read_text(encoding="utf-8")
    stats = XtendApi._parse_stats(body)
    assert stats["79b3"] == 2641
    assert isinstance(stats["79b3"], int)
    assert stats["6206"] == 32767
    assert stats["7940"] == 255
    assert stats["8439"] == 0


@pytest.mark.parametrize(
    "body",
    [
        "not json",
        "",
        '{"stats": {',
    ],
)
def test_parse_invalid_json_raises_response_error(body: str) -> None:
    with pytest.raises(XtendResponseError):
        XtendApi._parse_stats(body)


@pytest.mark.parametrize(
    "body",
    [
        '{"other": {}}',
        "{}",
        '{"stats": null}',
        '{"stats": []}',
        '{"stats": "V1.20-"}',
        "[]",
        '"stats"',
        "42",
    ],
)
def test_parse_wrong_shape_raises_response_error(body: str) -> None:
    with pytest.raises(XtendResponseError):
        XtendApi._parse_stats(body)


# --------------------------------------------------------------------------- #
# HTTP round trip against a mocked device                                      #
# --------------------------------------------------------------------------- #


@pytest.fixture
async def session() -> AsyncIterator[aiohttp.ClientSession]:
    """Plain aiohttp session, the role Home Assistant's shared session plays."""
    async with aiohttp.ClientSession() as client_session:
        yield client_session


@pytest.fixture
def xtend_server(
    socket_enabled: None, aiohttp_server: Callable[..., Awaitable[TestServer]]
) -> ServerFactory:
    """Start a fake Xtend that answers GET /api/stats/values with ``handler``.

    The Home Assistant test plugin blocks sockets in every test. ``socket_enabled``
    (pytest-socket) lifts that for this test, the same way the plugin's own
    ``hass_client`` fixture does; the server only listens on 127.0.0.1.
    """

    async def _start(handler: Handler) -> TestServer:
        app = web.Application()
        app.router.add_get(STATS_PATH, handler)
        return await aiohttp_server(app)

    return _start


def _host(server: TestServer) -> str:
    # XtendApi builds ``http://{host}/...``; a host with a port works unchanged.
    return f"{server.host}:{server.port}"


def _text_handler(body: str, status: int = 200) -> Handler:
    async def handler(request: web.Request) -> web.Response:
        return web.Response(text=body, status=status)

    return handler


async def test_get_stats_returns_fixture_dict(
    session: aiohttp.ClientSession,
    xtend_server: ServerFactory,
    stats_payload: dict[str, int | str],
) -> None:
    body = (FIXTURES / "stats_values.json").read_text(encoding="utf-8")
    server = await xtend_server(_text_handler(body))

    stats = await XtendApi(session, _host(server)).async_get_stats()

    assert len(stats) == 32
    assert stats == stats_payload
    assert stats["47e0"] == "V1.20-"
    assert stats["79b3"] == 2641


async def test_get_stats_sends_all_fields_in_order(
    session: aiohttp.ClientSession, xtend_server: ServerFactory
) -> None:
    seen: list[web.Request] = []

    async def handler(request: web.Request) -> web.Response:
        seen.append(request)
        return web.Response(text='{"stats": {}}')

    server = await xtend_server(handler)
    await XtendApi(session, _host(server)).async_get_stats()

    assert len(seen) == 1
    request = seen[0]
    assert request.method == "GET"
    assert request.path == STATS_PATH
    assert request.query["fields"] == ",".join(STATS_FIELDS)
    assert request.query["fields"].split(",") == list(STATS_FIELDS)
    # Verify step of the statistics item: one request with all 55 ids.
    assert len(request.query["fields"].split(",")) == len(STATS_FIELDS) == 55


async def test_connection_refused_raises_connection_error(
    session: aiohttp.ClientSession, xtend_server: ServerFactory
) -> None:
    # Start a server only to get a port that is known to be free, then close it so
    # the next connect is refused. This is what happens once the AP is off.
    server = await xtend_server(_text_handler('{"stats": {}}'))
    host = _host(server)
    await server.close()

    with pytest.raises(XtendConnectionError):
        await XtendApi(session, host).async_get_stats()


async def test_timeout_raises_connection_error(
    session: aiohttp.ClientSession,
    xtend_server: ServerFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    release = asyncio.Event()

    async def handler(request: web.Request) -> web.Response:
        # Hold the response until the test releases it, so the client times out
        # and the server can still shut down quickly afterwards.
        await release.wait()
        return web.Response(text='{"stats": {}}')

    server = await xtend_server(handler)
    monkeypatch.setattr(api_module, "REQUEST_TIMEOUT", 0.1)
    try:
        with pytest.raises(XtendConnectionError):
            await XtendApi(session, _host(server)).async_get_stats()
    finally:
        release.set()


@pytest.mark.parametrize("status", [500, 404, 302])
async def test_non_200_status_raises_response_error(
    session: aiohttp.ClientSession, xtend_server: ServerFactory, status: int
) -> None:
    server = await xtend_server(_text_handler("Internal Server Error", status))

    with pytest.raises(XtendResponseError) as excinfo:
        await XtendApi(session, _host(server)).async_get_stats()
    assert str(status) in str(excinfo.value)


@pytest.mark.parametrize("body", ["not json", '{"other": {}}'])
async def test_bad_body_raises_response_error(
    session: aiohttp.ClientSession, xtend_server: ServerFactory, body: str
) -> None:
    server = await xtend_server(_text_handler(body))

    with pytest.raises(XtendResponseError):
        await XtendApi(session, _host(server)).async_get_stats()


# --------------------------------------------------------------------------- #
# Auth, installer parameters and notification reset                           #
# --------------------------------------------------------------------------- #

# Fake token for the tests. Never put a real token from the device here.
FAKE_TOKEN = "fake-token-0123"
FAKE_COOKIE = f"auth={FAKE_TOKEN}SERVICE"

RoutesFactory = Callable[[dict[tuple[str, str], Handler]], Awaitable[TestServer]]


@pytest.fixture
def xtend_routes(
    socket_enabled: None, aiohttp_server: Callable[..., Awaitable[TestServer]]
) -> RoutesFactory:
    """Start a fake Xtend with one handler per (method, path)."""

    async def _start(routes: dict[tuple[str, str], Handler]) -> TestServer:
        app = web.Application()
        for (method, path), handler in routes.items():
            app.router.add_route(method, path, handler)
        return await aiohttp_server(app)

    return _start


class Recorder:
    """Record every request a handler sees: method, path, cookie and JSON body."""

    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def handler(self, *responses: tuple[int, str]) -> Handler:
        """Answer with ``responses`` in order; the last one repeats."""
        answers = list(responses)

        async def _handle(request: web.Request) -> web.Response:
            body = await request.text()
            self.calls.append(
                {
                    "method": request.method,
                    "path": request.path,
                    "cookie": request.headers.get("Cookie"),
                    "json": json.loads(body) if body else None,
                }
            )
            status, text = answers.pop(0) if len(answers) > 1 else answers[0]
            return web.Response(status=status, text=text)

        return _handle


AUTH_OK = (200, json.dumps({"token": FAKE_TOKEN, "role": "SERVICE"}))
PARAMS_BODY = json.dumps({"params": {"P000": 1, "P046": 1, "P255": 0}})


async def test_authenticate_builds_cookie_from_token_and_role(
    session: aiohttp.ClientSession, xtend_routes: RoutesFactory
) -> None:
    auth, write = Recorder(), Recorder()
    server = await xtend_routes(
        {
            ("POST", AUTH_PATH): auth.handler(AUTH_OK),
            ("POST", PARAMS_PATH): write.handler((200, "{}")),
        }
    )
    api = XtendApi(session, _host(server))

    await api.async_authenticate()
    await api.async_set_params({"P046": 1})

    assert auth.calls == [
        {"method": "POST", "path": AUTH_PATH, "cookie": None, "json": {"code": "15"}}
    ]
    assert SERVICE_CODE == "15"
    assert write.calls[0]["cookie"] == FAKE_COOKIE


async def test_get_params_returns_dict_and_sends_no_cookie(
    session: aiohttp.ClientSession, xtend_routes: RoutesFactory
) -> None:
    auth, read = Recorder(), Recorder()
    server = await xtend_routes(
        {
            ("POST", AUTH_PATH): auth.handler(AUTH_OK),
            ("GET", PARAMS_PATH): read.handler((200, PARAMS_BODY)),
        }
    )
    api = XtendApi(session, _host(server))
    # Even with a cookie in memory the read goes without it.
    await api.async_authenticate()

    params = await api.async_get_params()

    assert params == {"P000": 1, "P046": 1, "P255": 0}
    assert len(read.calls) == 1
    assert read.calls[0]["cookie"] is None
    assert len(auth.calls) == 1


async def test_set_params_logs_in_first_and_sends_exact_body(
    session: aiohttp.ClientSession, xtend_routes: RoutesFactory
) -> None:
    auth, write = Recorder(), Recorder()
    server = await xtend_routes(
        {
            ("POST", AUTH_PATH): auth.handler(AUTH_OK),
            ("POST", PARAMS_PATH): write.handler((200, "{}")),
        }
    )

    await XtendApi(session, _host(server)).async_set_params({"P046": 0})

    assert len(auth.calls) == 1
    assert write.calls == [
        {
            "method": "POST",
            "path": PARAMS_PATH,
            "cookie": FAKE_COOKIE,
            "json": {"params": {"P046": 0}},
        }
    ]


@pytest.mark.parametrize("refused", [401, 403])
async def test_write_refused_once_reauthenticates_and_retries_once(
    session: aiohttp.ClientSession, xtend_routes: RoutesFactory, refused: int
) -> None:
    auth, write = Recorder(), Recorder()
    server = await xtend_routes(
        {
            ("POST", AUTH_PATH): auth.handler(AUTH_OK),
            ("POST", PARAMS_PATH): write.handler((refused, ""), (200, "{}")),
        }
    )

    await XtendApi(session, _host(server)).async_set_params({"P046": 1})

    assert len(auth.calls) == 2
    assert len(write.calls) == 2
    assert all(call["cookie"] == FAKE_COOKIE for call in write.calls)


async def test_write_refused_twice_raises_auth_error_without_token(
    session: aiohttp.ClientSession, xtend_routes: RoutesFactory
) -> None:
    auth, write = Recorder(), Recorder()
    server = await xtend_routes(
        {
            ("POST", AUTH_PATH): auth.handler(AUTH_OK),
            ("POST", PARAMS_PATH): write.handler((401, "")),
        }
    )

    with pytest.raises(XtendAuthError) as excinfo:
        await XtendApi(session, _host(server)).async_set_params({"P046": 1})

    assert len(auth.calls) == 2
    assert len(write.calls) == 2
    assert FAKE_TOKEN not in str(excinfo.value)


@pytest.mark.parametrize("status", [401, 403])
async def test_refused_service_code_raises_auth_error(
    session: aiohttp.ClientSession, xtend_routes: RoutesFactory, status: int
) -> None:
    write = Recorder()
    server = await xtend_routes(
        {
            ("POST", AUTH_PATH): Recorder().handler((status, "")),
            ("POST", PARAMS_PATH): write.handler((200, "{}")),
        }
    )

    with pytest.raises(XtendAuthError):
        await XtendApi(session, _host(server)).async_set_params({"P046": 1})
    assert write.calls == []


@pytest.mark.parametrize(
    "body",
    [
        '{"role": "SERVICE"}',
        '{"token": "", "role": "SERVICE"}',
        '{"token": 12, "role": "SERVICE"}',
        f'{{"token": "{FAKE_TOKEN}"}}',
    ],
)
async def test_auth_response_without_token_or_role_raises_auth_error(
    session: aiohttp.ClientSession, xtend_routes: RoutesFactory, body: str
) -> None:
    server = await xtend_routes({("POST", AUTH_PATH): Recorder().handler((200, body))})

    with pytest.raises(XtendAuthError):
        await XtendApi(session, _host(server)).async_authenticate()


async def test_reset_warning_sends_code_without_cookie(
    session: aiohttp.ClientSession, xtend_routes: RoutesFactory
) -> None:
    auth, reset = Recorder(), Recorder()
    server = await xtend_routes(
        {
            ("POST", AUTH_PATH): auth.handler(AUTH_OK),
            ("POST", RESET_WARNING_PATH): reset.handler((200, "")),
        }
    )

    await XtendApi(session, _host(server)).async_reset_warning(82)

    assert reset.calls == [
        {
            "method": "POST",
            "path": RESET_WARNING_PATH,
            "cookie": None,
            "json": {"code": 82},
        }
    ]
    assert auth.calls == []


@pytest.mark.parametrize("body", ["not json", '{"other": {}}', '{"params": []}', "[]"])
async def test_get_params_bad_body_raises_response_error(
    session: aiohttp.ClientSession, xtend_routes: RoutesFactory, body: str
) -> None:
    server = await xtend_routes({("GET", PARAMS_PATH): Recorder().handler((200, body))})

    with pytest.raises(XtendResponseError):
        await XtendApi(session, _host(server)).async_get_params()


def _calls(api: XtendApi) -> dict[str, Callable[[], Awaitable[object]]]:
    return {
        "auth": api.async_authenticate,
        "get_params": api.async_get_params,
        "set_params": lambda: api.async_set_params({"P046": 1}),
        "reset": lambda: api.async_reset_warning(82),
    }


@pytest.mark.parametrize("call", ["auth", "get_params", "set_params", "reset"])
async def test_new_calls_map_non_200_to_response_error(
    session: aiohttp.ClientSession, xtend_routes: RoutesFactory, call: str
) -> None:
    error = (500, "Internal Server Error")
    server = await xtend_routes(
        {
            # Auth answers 500 only in the auth case; set_params needs a login.
            ("POST", AUTH_PATH): Recorder().handler(
                error if call == "auth" else AUTH_OK
            ),
            ("GET", PARAMS_PATH): Recorder().handler(error),
            ("POST", PARAMS_PATH): Recorder().handler(error),
            ("POST", RESET_WARNING_PATH): Recorder().handler(error),
        }
    )

    with pytest.raises(XtendResponseError) as excinfo:
        await _calls(XtendApi(session, _host(server)))[call]()
    assert "500" in str(excinfo.value)


@pytest.mark.parametrize("call", ["auth", "get_params", "set_params", "reset"])
async def test_new_calls_map_timeout_to_connection_error(
    session: aiohttp.ClientSession,
    xtend_routes: RoutesFactory,
    monkeypatch: pytest.MonkeyPatch,
    call: str,
) -> None:
    release = asyncio.Event()

    async def slow(request: web.Request) -> web.Response:
        await release.wait()
        return web.Response(text="{}")

    server = await xtend_routes(
        {
            ("POST", AUTH_PATH): slow
            if call == "auth"
            else Recorder().handler(AUTH_OK),
            ("GET", PARAMS_PATH): slow,
            ("POST", PARAMS_PATH): slow,
            ("POST", RESET_WARNING_PATH): slow,
        }
    )
    monkeypatch.setattr(api_module, "REQUEST_TIMEOUT", 0.1)
    try:
        with pytest.raises(XtendConnectionError):
            await _calls(XtendApi(session, _host(server)))[call]()
    finally:
        release.set()


def test_auth_error_is_an_xtend_error() -> None:
    # The coordinator catches XtendError; an auth failure must be caught too.
    assert issubclass(XtendAuthError, XtendError)
