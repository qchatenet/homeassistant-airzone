"""Tests for the config flow."""
from unittest import mock

from homeassistant.const import CONF_DEVICE_CLASS, CONF_DEVICE_ID, CONF_HOST, CONF_PORT
from pytest_homeassistant_custom_component.common import MockConfigEntry, patch

from custom_components.airzone_fork import config_flow
from custom_components.airzone_fork.const import (
    CONF_SPEED_PERCENTAGE,
    CONF_USE_RTU_FRAMER,
    DOMAIN,
)


async def test_flow_user_init(hass):
    """Test the initialization of the form in the first step of the config flow."""
    result = await hass.config_entries.flow.async_init(
        config_flow.DOMAIN, context={"source": "user"}
    )
    assert result["type"] == "form"
    assert result["step_id"] == "user"
    assert result["handler"] == DOMAIN
    assert result["errors"] == {}
    assert result["data_schema"] is config_flow.AIRZONE_SCHEMA


@patch("custom_components.airzone_fork.async_setup_entry", return_value=True)
@patch("airzone.airzone_factory")
async def test_flow_user_easyzone(m_factory, m_setup, hass):
    """An EasyZone entry is created and the RTU option reaches the factory."""
    m_factory.return_value.machine_state = [0x0102]
    user_input = {
        CONF_HOST: "192.168.1.50",
        CONF_PORT: 502,
        CONF_DEVICE_ID: 1,
        CONF_DEVICE_CLASS: "easyzone",
        CONF_SPEED_PERCENTAGE: False,
        CONF_USE_RTU_FRAMER: True,
    }
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}, data=user_input)
    assert result["type"] == "create_entry"
    assert result["data"] == user_input
    m_factory.assert_called_once_with(
        "192.168.1.50", 502, 1, "easyzone", use_rtu_framer=True)

    # the same system cannot be added twice
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}, data=user_input)
    assert result["type"] == "abort"
    assert result["reason"] == "already_configured"


@patch("airzone.airzone_factory", side_effect=OSError("no route"))
async def test_flow_user_connection_error(m_factory, hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}, data={
            CONF_HOST: "192.168.1.50", CONF_PORT: 502, CONF_DEVICE_ID: 1,
            CONF_DEVICE_CLASS: "easyzone", CONF_SPEED_PERCENTAGE: False,
            CONF_USE_RTU_FRAMER: False})
    assert result["type"] == "form"
    assert result["errors"] == {"base": "connection"}


@patch("custom_components.airzone_fork.climate.airzone_factory")
async def test_add_airzone(m_airzone_factory, hass):
    """Test config flow options."""
    m_instance = mock.MagicMock()
    m_airzone_factory.return_value = m_instance
    m_instance._machineId = 1
    m_instance.get_local_temperature.return_value = 23
    m_instance.get_signal_temperature_value.return_value = 25
    m_instance.get_speed.return_value = 0
    m_instance.unique_id.return_value = "aido_1"

    config_entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="airzone_aido",
        data={
            CONF_HOST: "192.168.1.10",
            CONF_PORT: "5020",
            CONF_DEVICE_ID: 1,
            CONF_DEVICE_CLASS: "aido",
            CONF_SPEED_PERCENTAGE: False,
        },
    )
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
