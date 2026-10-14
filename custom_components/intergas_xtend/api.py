"""Thin aiohttp client for the Intergas Xtend REST interface.

This module must stay importable without Home Assistant, so it imports nothing
from it. The caller passes in the aiohttp session (Home Assistant's shared
session in production, a test session in the unit tests).

Endpoint and field ids come from ``const.py``; the status endpoint was captured
from the device on 2026-10-06, the auth, params and reset endpoints on
2026-10-14 (firmware V1.20-), not guessed. See docs/params-api.md.

The auth token is a secret: it is kept in memory only and never logged or put
in an exception message.
"""

from __future__ import annotations

import json
from typing import Any

import aiohttp

from .const import (
    AUTH_PATH,
    PARAMS_PATH,
    RESET_WARNING_PATH,
    SERVICE_CODE,
    STATS_FIELDS,
    STATS_PATH,
)

# Total request timeout in seconds. The Xtend answers in well under a second on
# its own access point; 5 s leaves room for a busy Wi-Fi link without delaying
# the 5-10 s poll cycle much when the access point has gone away.
REQUEST_TIMEOUT = 5

# HTTP statuses that mean "log in (again)" on an authenticated request.
_AUTH_STATUSES = frozenset({401, 403})


class XtendError(Exception):
    """Base error for the Xtend client."""


class XtendConnectionError(XtendError):
    """The device could not be reached (network error or timeout)."""


class XtendResponseError(XtendError):
    """The device answered, but not with a usable status payload."""


class XtendAuthError(XtendError):
    """The device refused the service code or the auth cookie."""


class XtendApi:
    """Talk to an Intergas Xtend over its REST interface."""

    def __init__(self, session: aiohttp.ClientSession, host: str) -> None:
        """Store the shared aiohttp session and the device host (IP or name)."""
        self._session = session
        self._host = host
        # Value of the auth cookie (token and role joined); memory only.
        self._auth_cookie: str | None = None

    @property
    def host(self) -> str:
        """Return the host this client talks to."""
        return self._host

    @property
    def stats_url(self) -> str:
        """Return the full status URL including the fields query string."""
        return f"http://{self._host}{STATS_PATH}?fields={','.join(STATS_FIELDS)}"

    def _url(self, path: str) -> str:
        return f"http://{self._host}{path}"

    async def _request(
        self,
        method: str,
        url: str,
        *,
        json_body: Any = None,
        cookie: str | None = None,
    ) -> tuple[int, str]:
        """Send one request and return (HTTP status, body text).

        Raises ``XtendConnectionError`` on network errors and timeouts. The
        cookie is sent as a header, not stored in the session's cookie jar.
        """
        timeout = aiohttp.ClientTimeout(total=REQUEST_TIMEOUT)
        headers = {"Cookie": f"auth={cookie}"} if cookie is not None else None
        try:
            async with self._session.request(
                method, url, json=json_body, headers=headers, timeout=timeout
            ) as resp:
                return resp.status, await resp.text()
        except (TimeoutError, aiohttp.ClientError) as err:
            raise XtendConnectionError(
                f"Cannot connect to Xtend at {self._host}: {err}"
            ) from err

    def _check_status(self, status: int) -> None:
        if status != 200:
            raise XtendResponseError(
                f"Unexpected HTTP status {status} from {self._host}"
            )

    async def _request_ok(self, method: str, url: str, *, json_body: Any = None) -> str:
        """Send a request without auth; raise on any status other than 200."""
        status, body = await self._request(method, url, json_body=json_body)
        self._check_status(status)
        return body

    async def _request_with_auth(
        self, method: str, url: str, *, json_body: Any = None
    ) -> str:
        """Send a request with the auth cookie; raise on any status but 200.

        Logs in first when there is no cookie yet. On 401 or 403 it logs in once
        more and retries once; a second refusal raises ``XtendAuthError``.
        """
        if self._auth_cookie is None:
            await self.async_authenticate()
        status, body = await self._request(
            method, url, json_body=json_body, cookie=self._auth_cookie
        )
        if status in _AUTH_STATUSES:
            await self.async_authenticate()
            status, body = await self._request(
                method, url, json_body=json_body, cookie=self._auth_cookie
            )
            if status in _AUTH_STATUSES:
                raise XtendAuthError(
                    f"Xtend at {self._host} refused the auth cookie (HTTP {status})"
                )
        self._check_status(status)
        return body

    async def async_get_stats(self) -> dict[str, int | str]:
        """Fetch the status values for all ``STATS_FIELDS``.

        Returns the inner ``stats`` dict unchanged: integer values stay ``int``,
        string values (47e0, firmware version) stay ``str``. Scaling and
        sentinel handling belong to the sensor layer, not here.

        Raises ``XtendConnectionError`` on network errors and timeouts and
        ``XtendResponseError`` when the HTTP status is not 200.
        """
        body = await self._request_ok("GET", self.stats_url)
        return self._parse_stats(body)

    async def async_authenticate(self) -> None:
        """Log in with the service code and keep the auth cookie in memory.

        Request (captured 2026-10-14): ``POST /api/auth`` with body
        ``{"code": "15"}``. Response: ``{"token": <str>, "role": "SERVICE"}``.
        The cookie value is the token and the role joined: ``<token><role>``.

        Raises ``XtendAuthError`` on 401 or 403 or when the response has no
        token or role, ``XtendResponseError`` on other non-200 statuses or a
        body that is not a JSON object, and ``XtendConnectionError`` on
        network errors and timeouts.
        """
        self._auth_cookie = None
        status, body = await self._request(
            "POST", self._url(AUTH_PATH), json_body={"code": SERVICE_CODE}
        )
        if status in _AUTH_STATUSES:
            raise XtendAuthError(
                f"Xtend at {self._host} refused the service code (HTTP {status})"
            )
        self._check_status(status)
        payload = self._parse_object(body)
        token = payload.get("token")
        role = payload.get("role")
        if not isinstance(token, str) or not token or not isinstance(role, str):
            raise XtendAuthError(f"Xtend at {self._host} returned no token or role")
        self._auth_cookie = f"{token}{role}"

    async def async_get_params(self) -> dict[str, int]:
        """Fetch all installer parameters.

        Request (captured 2026-10-14): ``GET /api/params/values``, no cookie
        needed. Response: ``{"params": {"P000": <int>, ...}}``. The inner dict
        is returned unchanged.

        Raises ``XtendConnectionError`` on network errors and timeouts and
        ``XtendResponseError`` on a non-200 status or an unusable body.
        """
        body = await self._request_ok("GET", self._url(PARAMS_PATH))
        params = self._parse_object(body).get("params")
        if not isinstance(params, dict):
            raise XtendResponseError("Response has no 'params' object")
        return params

    async def async_set_params(self, params: dict[str, int]) -> None:
        """Write installer parameters, e.g. ``{"P046": 0}``.

        Request (captured 2026-10-14): ``POST /api/params/values`` with body
        ``{"params": {...}}`` and the auth cookie. The response body is not
        used. Raises ``XtendAuthError`` when the device refuses the login,
        plus the errors of ``async_get_params``.
        """
        await self._request_with_auth(
            "POST", self._url(PARAMS_PATH), json_body={"params": params}
        )

    async def async_reset_warning(self, code: int) -> None:
        """Reset the active notification, e.g. ``82`` for n082.

        Request (captured 2026-10-14): ``POST /api/reset/warning`` with body
        ``{"code": <int>}``, no auth. The response body is not used.
        """
        await self._request_ok(
            "POST", self._url(RESET_WARNING_PATH), json_body={"code": code}
        )

    @staticmethod
    def _parse_object(body: str) -> dict[str, Any]:
        """Parse a body that must be a JSON object; else ``XtendResponseError``."""
        try:
            payload = json.loads(body)
        except json.JSONDecodeError as err:
            raise XtendResponseError(f"Response is not valid JSON: {err}") from err
        if not isinstance(payload, dict):
            raise XtendResponseError(
                f"Expected a JSON object, got {type(payload).__name__}"
            )
        return payload

    @staticmethod
    def _parse_stats(body: str) -> dict[str, int | str]:
        """Parse the response body into the ``stats`` dict.

        Response shape (captured 2026-10-06): ``{"stats": {"<hex id>": <int | str>}}``.
        Anything else raises ``XtendResponseError``: a body that is not JSON, a
        top-level value that is not an object, or a missing or non-object
        ``stats`` key. The inner dict is returned unchanged; no scaling, no
        sentinel handling.
        """
        stats = XtendApi._parse_object(body).get("stats")
        if not isinstance(stats, dict):
            raise XtendResponseError("Response has no 'stats' object")
        return stats
