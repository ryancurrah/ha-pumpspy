"""Test fixtures. All ids and readings are made up."""

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.pumpspy.const import DOMAIN

EMAIL = "someone@example.com"
A = "http://www.pumpspy.com:8082"
B = "http://www.pumpspy.com:8081"
OK = {"state": 0, "message": "Normal."}


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    """Let Home Assistant load this integration."""


@pytest.fixture(autouse=True)
def _no_wait(monkeypatch):
    """Retry immediately."""
    monkeypatch.setattr("custom_components.pumpspy.api.RETRY_DELAY", 0)


@pytest.fixture
def entry(hass):
    """Return an account that is already set up."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="7",
        title=EMAIL,
        data={"username": EMAIL, "password": "pw"},
    )
    entry.add_to_hass(hass)
    return entry


def day(year, month, day, count, gallons):
    """Return one row of daily history."""
    return {
        "year_num": year,
        "month_num": month,
        "day_num": day,
        "total_count": count,
        "gallons": gallons,
    }


OUTLET = {
    "deviceid": 11,
    "user_nickname": "Basement",
    "firmware_rev": "5.61",
    "hardware_rev": "REV D",
    "last_rssi": -54.0,
    "last_rssi_time": 1663096683000,
    "lastcycletime": 1663080776000,
    "cycleduration": 6100,
    "connected": {"state": 1, "message": "Connected."},
    "high_water_alert": OK,
    "ac_power_loss": {"state": 1, "message": "Power is out."},
}
BACKUP = {
    **OUTLET,
    "deviceid": 22,
    "user_nickname": "Crawl space",
    "backup_lastcycletime": 0,
    "backup_cycleduration": 10000,
    "battery_charge_percentage": 100.0,
    "battery_voltage": 13531,
    "battery_charge_level": {"state": 1, "message": "Battery level is ok."},
    "backup_pump_failure": OK,
}
DAYS = [
    day(2026, 9, 16, 2, 12),
    day(2026, 9, 14, 3, 17),
    day(2026, 9, 13, 4, 24),
    day(2026, 8, 31, 50, 300),
    day(2025, 9, 16, 99, 999),
]


def mock_account(mock, base=A):
    """Serve an account with an outlet at one location and a backup at another."""
    mock.post(f"{base}/oauth/token", json={"access_token": "t"})
    mock.get(f"{base}/users/email/{EMAIL}", json=[{"uid": 7}])
    mock.get(f"{base}/locations/uid/7", json=[{"lid": 1}, {"lid": 2}])
    mock.get(
        f"{base}/devices/lid/1",
        json=[{"deviceid": 11, "iddevice_types": 4, "device_types_name": "Outlet"}],
    )
    mock.get(
        f"{base}/devices/lid/2",
        json=[{"deviceid": 22, "iddevice_types": 3, "device_types_name": "Backup"}],
    )


def mock_readings(mock, base=A):
    """Serve readings. The outlet only answers on its second path."""
    mock.get(f"{base}/rht_outlets/deviceid/11", status=404, json={"error": "Not Found"})
    mock.get(f"{base}/pump_outlets/deviceid/11", json=[OUTLET])
    mock.get(f"{base}/pump_outlet_cycles/deviceid/11/interval/day", json=DAYS)
    mock.get(f"{base}/bbs/deviceid/22", json=[BACKUP])
    mock.get(f"{base}/bbs_cycles/deviceid/22/motor/ac/interval/day", json=DAYS)
    mock.get(f"{base}/bbs_cycles/deviceid/22/motor/dc/interval/day", json=[])
