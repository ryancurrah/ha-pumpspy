"""Test signing in."""

from homeassistant.data_entry_flow import FlowResultType

from custom_components.pumpspy.const import DOMAIN

from .conftest import EMAIL, A, B, mock_account, mock_readings

LOGIN = {"username": f" {EMAIL} ", "password": "pw"}


async def start(hass):
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})


async def test_sign_in(hass, aioclient_mock):
    result = await start(hass)
    for base in (A, B):
        aioclient_mock.post(f"{base}/oauth/token", status=503)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["errors"] == {"base": "cannot_connect"}

    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{A}/oauth/token", status=400, json={"error": "invalid_grant"})
    aioclient_mock.post(f"{B}/oauth/token", status=400, json={"error": "invalid_grant"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["errors"] == {"base": "invalid_auth"}

    aioclient_mock.clear_requests()
    for base in (A, B):
        mock_account(aioclient_mock, base)
        mock_readings(aioclient_mock, base)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"username": EMAIL, "password": "pw"}
    assert result["result"].unique_id == "7"


async def test_unexpected_answer(hass, aioclient_mock):
    aioclient_mock.post(f"{A}/oauth/token", json={"access_token": "t"})
    aioclient_mock.get(f"{A}/users/email/{EMAIL}", status=415, json={})
    result = await start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["errors"] == {"base": "unknown"}


async def test_no_devices(hass, aioclient_mock):
    aioclient_mock.post(f"{A}/oauth/token", json={"access_token": "t"})
    aioclient_mock.get(f"{A}/users/email/{EMAIL}", json=[{"uid": 7}])
    aioclient_mock.get(f"{A}/locations/uid/7", json=[])
    result = await start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["errors"] == {"base": "no_devices"}


async def test_already_configured(hass, entry, aioclient_mock):
    mock_account(aioclient_mock)
    result = await start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["reason"] == "already_configured"


async def test_new_password(hass, entry, aioclient_mock):
    mock_account(aioclient_mock)
    mock_readings(aioclient_mock)
    result = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"password": "new"}
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful"
    assert entry.data["password"] == "new"


async def test_change_sign_in(hass, entry, aioclient_mock):
    mock_account(aioclient_mock)
    mock_readings(aioclient_mock)
    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"username": EMAIL, "password": "new"}
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert entry.data == {"username": EMAIL, "password": "new"}


async def test_change_to_another_account(hass, entry, aioclient_mock):
    hass.config_entries.async_update_entry(entry, unique_id="8")
    mock_account(aioclient_mock)
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["reason"] == "unique_id_mismatch"
    assert entry.data["password"] == "pw"
