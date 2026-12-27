"""Test setup, readings and outages."""

import asyncio
from datetime import timedelta
import json

import aiohttp
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant.common import async_fire_time_changed
from pytest_homeassistant.test_util.aiohttp import (
    AiohttpClientMockResponse,
)

from custom_components.pumpspy import async_remove_config_entry_device
from custom_components.pumpspy.api import period_start, total_since
from custom_components.pumpspy.const import DOMAIN
from custom_components.pumpspy.diagnostics import async_get_config_entry_diagnostics

from .conftest import DAYS, EMAIL, A, B, mock_account, mock_readings

# A Wednesday.
NOW = "2026-09-16 16:00:00+00:00"


async def setup(hass, entry):
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def tick(hass, freezer, delta):
    freezer.tick(delta)
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


def test_totals():
    today = dt_util.parse_datetime(NOW).date()
    totals = {
        p: total_since([*DAYS, {"year_num": None}, {}], period_start(p, today), today)
        for p in ("day", "week", "month")
    }
    assert (totals["day"].cycles, totals["day"].gallons) == (2, 12)
    assert (totals["week"].cycles, totals["week"].gallons) == (5, 29)
    assert (totals["month"].cycles, totals["month"].gallons) == (9, 53)


async def test_readings(hass, entry, aioclient_mock, freezer):
    freezer.move_to(NOW)
    mock_account(aioclient_mock)
    mock_readings(aioclient_mock)
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED

    names = {
        d.name
        for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    }
    assert names == {"Basement", "Crawl space"}

    def state(entity_id):
        return hass.states.get(entity_id).state

    assert state("sensor.basement_main_pump_cycles_today") == "2"
    assert state("sensor.basement_main_pump_cycles_this_week") == "5"
    assert state("sensor.basement_main_pump_cycles_this_month") == "9"
    assert state("sensor.basement_main_pump_last_cycle_duration") == "6.1"
    assert state("binary_sensor.basement_high_water") == "off"
    assert state("binary_sensor.basement_power_loss") == "on"
    assert state("binary_sensor.basement_connected") == "on"
    assert hass.states.get("sensor.basement_battery") is None
    assert hass.states.get("sensor.basement_backup_pump_cycles_today") is None

    assert state("sensor.crawl_space_battery") == "100.0"
    assert state("sensor.crawl_space_battery_voltage") == "13.531"
    assert state("binary_sensor.crawl_space_battery_problem") == "off"
    assert state("sensor.crawl_space_backup_pump_last_cycle") == "unknown"
    assert state("sensor.crawl_space_backup_pump_cycles_today") == "0"

    dump = json.dumps(await async_get_config_entry_diagnostics(hass, entry))
    for private in (EMAIL, "Basement", "Crawl space", ": 11", ": 22"):
        assert private not in dump

    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_reads_send_a_content_type(hass, entry, aioclient_mock):
    """PumpSpy rejects reads without one, which the mock does not."""
    mock_account(aioclient_mock)
    mock_readings(aioclient_mock)
    await setup(hass, entry)
    reads = [c for c in aioclient_mock.mock_calls if c[0].upper() == "GET"]
    assert reads
    assert all(c[3]["Content-Type"] == "application/json" for c in reads)


async def test_other_port(hass, entry, aioclient_mock):
    # The mock ignores ports when matching, so fail the first port by hand.
    async def login(method, url, data):
        if url.port == 8082:
            raise aiohttp.ClientOSError("reset")
        return AiohttpClientMockResponse(method, url, json={"access_token": "t"})

    aioclient_mock.post(f"{B}/oauth/token", side_effect=login)
    mock_account(aioclient_mock, B)
    mock_readings(aioclient_mock, B)
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    # Only the first request is wasted on the port that is down.
    assert sum(str(c[1]).startswith(A) for c in aioclient_mock.mock_calls) == 1


async def test_outage(hass, entry, aioclient_mock, freezer):
    freezer.move_to(NOW)
    mock_account(aioclient_mock)
    mock_readings(aioclient_mock)
    await setup(hass, entry)
    aioclient_mock.clear_requests()
    for base in (A, B):
        for path in (
            "pump_outlets/deviceid/11",
            "bbs/deviceid/22",
        ):
            aioclient_mock.get(f"{base}/{path}", exc=aiohttp.ServerDisconnectedError())

    entity = "sensor.basement_main_pump_cycles_today"
    await tick(hass, freezer, timedelta(minutes=60))
    assert hass.states.get(entity).state == "2"
    await tick(hass, freezer, timedelta(minutes=35))
    assert hass.states.get(entity).state == "unavailable"

    aioclient_mock.clear_requests()
    mock_readings(aioclient_mock)
    await tick(hass, freezer, timedelta(minutes=6))
    assert hass.states.get(entity).state == "2"


async def test_silent_monitor_is_added_later(hass, entry, aioclient_mock, freezer):
    freezer.move_to(NOW)
    mock_account(aioclient_mock)
    aioclient_mock.get(f"{A}/bbs/deviceid/22", status=500)
    aioclient_mock.get(f"{B}/bbs/deviceid/22", status=500)
    mock_readings(aioclient_mock)
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get("sensor.basement_main_pump_cycles_today")
    assert hass.states.get("sensor.crawl_space_battery") is None

    aioclient_mock.clear_requests()
    mock_readings(aioclient_mock)
    await tick(hass, freezer, timedelta(minutes=6))
    assert hass.states.get("sensor.crawl_space_battery").state == "100.0"


async def test_expired_token(hass, entry, aioclient_mock, freezer):
    freezer.move_to(NOW)
    mock_account(aioclient_mock)
    mock_readings(aioclient_mock)
    await setup(hass, entry)
    client = entry.runtime_data[0].client
    client._token = "old"
    logins = []

    async def answer(method, url, data):
        if client._token == "old":
            return AiohttpClientMockResponse(
                method, url, status=401, json={"error": "invalid_token"}
            )
        return AiohttpClientMockResponse(method, url, json=[{"ok": 1}])

    async def login(method, url, data):
        logins.append(1)
        return AiohttpClientMockResponse(method, url, json={"access_token": "new"})

    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{A}/x", side_effect=answer)
    aioclient_mock.post(f"{A}/oauth/token", side_effect=login)
    assert await asyncio.gather(*(client._get("/x") for _ in range(4)))
    assert len(logins) == 1


@pytest.mark.parametrize(
    ("status", "body", "state", "reauth"),
    [
        (400, {"error": "invalid_grant"}, ConfigEntryState.SETUP_ERROR, 1),
        (503, {}, ConfigEntryState.SETUP_RETRY, 0),
    ],
)
async def test_login_problems(
    hass, entry, aioclient_mock, status, body, state, reauth, caplog
):
    for base in (A, B):
        aioclient_mock.post(f"{base}/oauth/token", status=status, json=body)
    await setup(hass, entry)
    assert entry.state is state
    assert len(hass.config_entries.flow.async_progress()) == reauth
    assert "pw" not in caplog.text.replace("pwd", "")


async def test_only_old_monitors_can_be_deleted(hass, entry, aioclient_mock):
    mock_account(aioclient_mock)
    mock_readings(aioclient_mock)
    registry = dr.async_get(hass)
    old = registry.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, "99")}
    )
    await setup(hass, entry)
    current = next(
        d
        for d in dr.async_entries_for_config_entry(registry, entry.entry_id)
        if (DOMAIN, "11") in d.identifiers
    )
    assert await async_remove_config_entry_device(hass, entry, old)
    assert not await async_remove_config_entry_device(hass, entry, current)
