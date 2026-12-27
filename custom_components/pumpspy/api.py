"""Client for the PumpSpy cloud API.

The API only speaks plain HTTP: there is no TLS on either port.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any
from urllib.parse import quote

import aiohttp

# Both ports serve the same API. Either can stop answering while the other works.
BASE_URLS = ("http://www.pumpspy.com:8082", "http://www.pumpspy.com:8081")

# Client credentials built into PumpSpy's own phone app, the same for everyone.
CLIENT_AUTH = {"Authorization": "Basic SU9TOnNlY3JldA=="}

TIMEOUT = aiohttp.ClientTimeout(total=60, connect=10)
ROUNDS = 2
RETRY_DELAY = 2

BATTERY_BACKUP = "bbs"
PUMP_OUTLET = "pump_outlets"
RHT_OUTLET = "rht_outlets"

# Outlets of types 4 to 6 answer on different paths depending on the model, so
# each path is tried until one returns data.
CURRENT_PATHS = {
    2: (PUMP_OUTLET,),
    3: (BATTERY_BACKUP,),
    4: (RHT_OUTLET, PUMP_OUTLET),
    5: (RHT_OUTLET, PUMP_OUTLET),
    6: (RHT_OUTLET, PUMP_OUTLET),
}
UNKNOWN_TYPE_PATHS = (PUMP_OUTLET, RHT_OUTLET, BATTERY_BACKUP)
OUTLET_CYCLE_PATHS = ("pump_outlet_cycles", "rht_outlet_cycles")


class PumpSpyError(Exception):
    """PumpSpy returned something unusable."""


class PumpSpyConnectionError(PumpSpyError):
    """PumpSpy did not answer on either port."""


class PumpSpyAuthError(PumpSpyError):
    """PumpSpy rejected the email address or password."""


class _TokenRejected(PumpSpyError):
    """The access token has expired."""


class _NotFound(PumpSpyError):
    """The path does not exist for this device."""


@dataclass(frozen=True, slots=True)
class PumpSpyDevice:
    """A monitor on the account."""

    id: str
    type_id: int | None
    type_name: str


@dataclass(frozen=True, slots=True)
class Totals:
    """Pump activity over a period."""

    cycles: int = 0
    gallons: float = 0


@dataclass(frozen=True, slots=True)
class PumpSpyData:
    """Everything read from one monitor."""

    current: dict[str, Any]
    main_days: list[dict[str, Any]] = field(default_factory=list)
    backup_days: list[dict[str, Any]] = field(default_factory=list)
    has_backup: bool = False


def total_since(rows: list[dict[str, Any]], start: date, end: date) -> Totals:
    """Add up the daily rows between two dates, inclusive."""
    cycles = 0
    gallons = 0.0
    for row in rows:
        try:
            day = date(row["year_num"], row["month_num"], row["day_num"])
        except (KeyError, TypeError, ValueError):
            continue
        if start <= day <= end:
            cycles += row.get("total_count") or 0
            gallons += row.get("gallons") or 0
    return Totals(cycles, gallons)


def period_start(period: str, today: date) -> date:
    """Return the first day of the day, week (from Monday) or month."""
    if period == "week":
        return today - timedelta(days=today.weekday())
    if period == "month":
        return today.replace(day=1)
    return today


class PumpSpyClient:
    """Talk to PumpSpy for one account."""

    def __init__(
        self, session: aiohttp.ClientSession, username: str, password: str
    ) -> None:
        """Initialize the client."""
        self._session = session
        self._username = username
        self._password = password
        self._token: str | None = None
        self._login_lock = asyncio.Lock()
        self._base_urls = list(BASE_URLS)
        self._working_paths: dict[tuple[str, str], str] = {}
        self.account_id: str | None = None

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        """Send a request, moving to the other port when one fails."""
        error: Exception | None = None
        for attempt in range(ROUNDS):
            if attempt:
                await asyncio.sleep(RETRY_DELAY)
            for base in tuple(self._base_urls):
                try:
                    async with self._session.request(
                        method, f"{base}{path}", timeout=TIMEOUT, **kwargs
                    ) as resp:
                        if resp.status >= 500:
                            error = PumpSpyError(f"HTTP {resp.status}")
                            continue
                        try:
                            body = await resp.json(content_type=None)
                        except ValueError:
                            body = None
                        status = resp.status
                except (aiohttp.ClientError, TimeoutError) as err:
                    error = err
                    continue
                if self._base_urls[0] != base:
                    self._base_urls.remove(base)
                    self._base_urls.insert(0, base)
                return self._check(status, body)
        # Only the error type: aiohttp messages can include the URL, and one of
        # the URLs contains the account's email address.
        reason = str(error) if type(error) is PumpSpyError else type(error).__name__
        raise PumpSpyConnectionError(f"PumpSpy did not answer ({reason})")

    @staticmethod
    def _check(status: int, body: Any) -> Any:
        """Turn an HTTP status into data or a typed error."""
        if status == 200 and body is not None:
            return body
        code = body.get("error") if isinstance(body, dict) else None
        if code == "invalid_grant":
            raise PumpSpyAuthError("PumpSpy rejected the email address or password")
        if status == 401:
            raise _TokenRejected("PumpSpy rejected the access token")
        if status == 404:
            raise _NotFound("Not found")
        raise PumpSpyError(f"Unexpected response (HTTP {status})")

    async def _login(self, rejected: str | None) -> None:
        """Get a new token, unless another request already has."""
        async with self._login_lock:
            if self._token != rejected:
                return
            try:
                body = await self._request(
                    "POST",
                    "/oauth/token",
                    headers=CLIENT_AUTH,
                    data={
                        "grant_type": "password",
                        "username": self._username,
                        "password": self._password,
                    },
                )
            except _TokenRejected as err:
                raise PumpSpyAuthError(
                    "PumpSpy rejected the email address or password"
                ) from err
            token = body.get("access_token") if isinstance(body, dict) else None
            if not token:
                raise PumpSpyError("PumpSpy did not return an access token")
            self._token = token

    async def _get(self, path: str) -> list[dict[str, Any]]:
        """Read a list, signing in again once if the token has expired."""
        if self._token is None:
            await self._login(None)
        for last_try in (False, True):
            token = self._token
            try:
                body = await self._request(
                    "GET",
                    path,
                    headers={
                        "Authorization": f"Bearer {token}",
                        # PumpSpy answers HTTP 415 without this, even on a GET.
                        "Content-Type": "application/json",
                    },
                )
            except _TokenRejected:
                if last_try:
                    raise
                await self._login(token)
                continue
            if not isinstance(body, list):
                raise PumpSpyError("Unexpected response")
            return [row for row in body if isinstance(row, dict)]
        raise AssertionError  # pragma: no cover

    async def async_get_devices(self) -> list[PumpSpyDevice]:
        """Return every monitor at every location on the account."""
        users = await self._get(f"/users/email/{quote(self._username, safe='@')}")
        if not users or "uid" not in users[0]:
            raise PumpSpyError("PumpSpy returned no account")
        self.account_id = str(users[0]["uid"])
        devices: dict[str, PumpSpyDevice] = {}
        for location in await self._get(f"/locations/uid/{self.account_id}"):
            try:
                rows = await self._get(f"/devices/lid/{location['lid']}")
            except _NotFound:
                continue
            for row in rows:
                if row.get("deviceid") is None:
                    continue
                device_id = str(row["deviceid"])
                devices[device_id] = PumpSpyDevice(
                    device_id,
                    row.get("iddevice_types"),
                    row.get("device_types_name") or "PumpSpy",
                )
        return list(devices.values())

    async def _first_with_data(
        self, device: PumpSpyDevice, kind: str, paths: tuple[str, ...], suffix: str = ""
    ) -> tuple[str, list[dict[str, Any]]]:
        """Try each path for a device and remember the one that has data."""
        key = (device.id, kind)
        if key in self._working_paths:
            paths = (self._working_paths[key],)
        for path in paths:
            try:
                rows = await self._get(f"/{path}/deviceid/{device.id}{suffix}")
            except _NotFound:
                continue
            if rows:
                self._working_paths[key] = path
                return path, rows
        return paths[0], []

    async def async_get_data(self, device: PumpSpyDevice) -> PumpSpyData:
        """Read the current state and daily history of a monitor."""
        path, current = await self._first_with_data(
            device, "current", CURRENT_PATHS.get(device.type_id, UNKNOWN_TYPE_PATHS)
        )
        if not current:
            raise PumpSpyError("PumpSpy returned no readings for this device")
        if path == BATTERY_BACKUP:
            base = f"/bbs_cycles/deviceid/{device.id}/motor"
            return PumpSpyData(
                current[0],
                await self._get(f"{base}/ac/interval/day"),
                await self._get(f"{base}/dc/interval/day"),
                has_backup=True,
            )
        _, days = await self._first_with_data(
            device, "cycles", OUTLET_CYCLE_PATHS, "/interval/day"
        )
        return PumpSpyData(current[0], days)
