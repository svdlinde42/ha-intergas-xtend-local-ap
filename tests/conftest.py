"""Shared pytest configuration for the Intergas Xtend tests.

Run the suite on Linux (WSL or CI). Home Assistant core imports Unix-only modules
such as fcntl and does not load on Windows.

The payload fixtures return the inner ``stats`` dict of a captured device response,
which is exactly what ``XtendApi.async_get_stats`` returns. Tests that need the raw
HTTP body read the fixture file directly.
"""

from __future__ import annotations

from collections.abc import Iterator
import json
from pathlib import Path
from unittest.mock import patch

import pytest

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

# Patch target for the installer parameter GET on every XtendApi instance.
GET_PARAMS = "custom_components.intergas_xtend.api.XtendApi.async_get_params"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load custom_components/ in every test."""


@pytest.fixture
def params_payload_sample() -> dict[str, int]:
    """Stand-in for the params GET result. NOT a capture from the device.

    The owner's capture (tests/fixtures/params_values.json) is not in the
    repository yet. Only P046 = 1 is known from the owner (2026-10-14); the
    other keys and values are made up so that tests can check the filtering.
    Replace this with the real fixture once it is stored.
    """
    return {"P000": 0, "P001": 3, "P045": 7, "P046": 1, "P047": 0, "P255": 12}


@pytest.fixture(autouse=True)
def auto_patch_get_params(
    request: pytest.FixtureRequest, params_payload_sample: dict[str, int]
) -> Iterator[None]:
    """Answer the coordinator's params GET without network traffic.

    Every set-up entry reads the installer parameters after its first status
    poll. Tests that care patch GET_PARAMS again inside the test; the inner
    patch wins. tests/test_api.py tests the real method and is left alone.
    """
    if request.module.__name__.endswith("test_api"):
        yield
        return
    with patch(GET_PARAMS, return_value=params_payload_sample):
        yield


def _load_stats(name: str) -> dict[str, int | str]:
    body = (FIXTURES_DIR / name).read_text(encoding="utf-8")
    return json.loads(body)["stats"]


@pytest.fixture
def stats_payload() -> dict[str, int | str]:
    """First capture (2026-10-06): boiler at 7917 W, 6206 and 6115 unavailable."""
    return _load_stats("stats_values.json")


@pytest.fixture
def stats_payload_standby() -> dict[str, int | str]:
    """Second capture: summary page showed Standby, DHW available 100 %."""
    return _load_stats("stats_values_standby.json")


@pytest.fixture
def stats_payload_n095() -> dict[str, int | str]:
    """Third capture: display showed n095, heat pump at 5000 W, DHW setpoint 65 °C."""
    return _load_stats("stats_values_n095.json")


@pytest.fixture
def stats_payload_statistics() -> dict[str, int | str]:
    """Owner's capture of the statistics page request (2026-10-07, 83 fields).

    It holds the energy totals and counters, but not every summary page field
    (for example 47e0 and 7e7a are missing).
    """
    return _load_stats("stats_values_statistics.json")
