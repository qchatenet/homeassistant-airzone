"""Tests for the EasyZone climate entities (real library, fake Modbus bus)."""
from unittest.mock import patch

from airzone.easyzone import EasyZoneMachine as Machine
from homeassistant.components.climate import (
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import (
    CONF_DEVICE_CLASS,
    CONF_DEVICE_ID,
    CONF_HOST,
    CONF_PORT,
    STATE_UNAVAILABLE,
)
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.airzone_fork.const import CONF_USE_RTU_FRAMER, DOMAIN
from custom_components.airzone_fork.easyzone import EasyZoneMachine, EasyZoneZone

ZONES = (1, 3)


class FakeGateway:
    """Register map shaped like a real EasyZone installation."""

    def __init__(self):
        self.fail = False
        self.registers = {0: 0x0102, 9: sum(1 << (z - 1) for z in ZONES)}
        for zone in ZONES:
            base = zone * 256
            self.registers.update({
                base: (1 << 2) | (5 << 8),   # on, heating
                base + 1: 150, base + 2: 300, base + 3: 205,
                base + 8: 193, base + 9: 1 << 7, base + 10: 199, base + 31: 45,
                base + 14: int.from_bytes(b"Sa", "big"),
                base + 15: int.from_bytes(b"lo", "big"),
                base + 16: int.from_bytes(b"n\x00", "big"),
            })

    def read_input_registers(self, machineid, address, count):
        if self.fail:
            return None
        return [self.registers.get(address + i, 0) for i in range(count)]

    def write_single_register(self, machineid, address, value):
        self.registers[address] = value

    def __str__(self):
        return "fake:502"


@pytest.fixture
def gateway():
    return FakeGateway()


@pytest.fixture
def machine(gateway):
    return Machine(gateway, 1)


def test_zone_entity(machine, gateway):
    zone = EasyZoneZone(machine.get_zone(1))
    zone.update()
    assert zone.name == "Airzone Salon"
    assert zone.available
    assert zone.hvac_mode == HVACMode.HEAT
    assert zone.hvac_modes == [HVACMode.OFF, HVACMode.HEAT]
    assert zone.hvac_action == HVACAction.HEATING
    assert zone.current_temperature == 19.3
    assert zone.target_temperature == 20.5
    assert zone.current_humidity == 45
    assert zone.min_temp == 15.0 and zone.max_temp == 30.0

    zone.set_temperature(temperature=21.5)
    assert gateway.registers[256 + 3] == 215
    zone.set_hvac_mode(HVACMode.OFF)
    assert zone.hvac_mode == HVACMode.OFF
    assert gateway.registers[256] & 0x4 == 0
    assert not zone.supported_features & ClimateEntityFeature.FAN_MODE


def test_zone_unavailable_then_back(machine, gateway):
    zone = EasyZoneZone(machine.get_zone(3))
    gateway.fail = True
    zone.update()
    assert not zone.available
    gateway.fail = False
    zone.update()
    assert zone.available


def test_machine_entity(machine, gateway):
    entity = EasyZoneMachine(machine)
    entity.update()
    assert entity.hvac_mode == HVACMode.HEAT
    entity.set_hvac_mode(HVACMode.COOL)
    assert gateway.registers[0] == 0x0001
    entity.set_hvac_mode(HVACMode.HEAT)          # back to the default variant
    assert gateway.registers[0] == 0x0102
    assert entity.supported_features & ClimateEntityFeature.FAN_MODE
    assert entity.fan_mode == "auto"
    entity.set_fan_mode("medium")
    assert gateway.registers[0] == 0x0102 | (2 << 9)
    assert entity.fan_mode == "medium"
    assert entity.hvac_mode == HVACMode.HEAT     # mode bits untouched
    entity.set_fan_mode("auto")
    assert gateway.registers[0] == 0x0102
    entity.set_hvac_mode(HVACMode.OFF)
    assert entity.hvac_mode == HVACMode.OFF
    assert entity.current_temperature is None
    assert entity.target_temperature is None
    gateway.fail = True
    entity.update()
    assert not entity.available


async def test_setup_entry(hass, gateway):
    """Load the integration from a config entry, as the UI would."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_HOST: "192.168.1.50",
            CONF_PORT: 502,
            CONF_DEVICE_ID: 1,
            CONF_DEVICE_CLASS: "easyzone",
            CONF_USE_RTU_FRAMER: False,
        },
    )
    entry.add_to_hass(hass)
    with patch(
        "custom_components.airzone_fork.climate.airzone_factory",
        return_value=Machine(gateway, 1),
    ) as factory:
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    factory.assert_called_once_with(
        "192.168.1.50", 502, 1, "easyzone", use_rtu_framer=False)

    entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    assert len(entities) == 1 + len(ZONES)
    for entity in entities:
        assert hass.states.get(entity.entity_id) is not None, entity.entity_id
    assert hass.states.get("climate.airzone_machine_1").state == HVACMode.HEAT
    state = hass.states.get("climate.airzone_salon")
    assert state is not None and state.state == HVACMode.HEAT
    assert state.attributes["current_temperature"] == 19.3
    assert state.state != STATE_UNAVAILABLE

    await hass.services.async_call(
        "climate", "set_temperature",
        {"entity_id": "climate.airzone_salon", "temperature": 22},
        blocking=True)
    assert gateway.registers[256 + 3] == 220
    assert hass.states.get("climate.airzone_salon").attributes["temperature"] == 22


def test_zone_device_has_no_via_device(machine):
    """Recent Home Assistant versions reject a via_device that does not exist."""
    for zone in machine.zones:
        assert "via_device" not in EasyZoneZone(zone).device_info


def test_machine_fan_with_older_library(machine, gateway, monkeypatch):
    """The write also works with a python-airzone without set_fan_speed."""
    monkeypatch.delattr(Machine, "set_fan_speed")
    entity = EasyZoneMachine(machine)
    entity.set_fan_mode("high")
    assert gateway.registers[0] == 0x0102 | (3 << 9)
    assert entity.fan_mode == "high"


DEPRECATED = ("temperature_unit", "current_temperature", "target_temperature")


def test_temperatures_on_this_home_assistant(machine):
    zone = EasyZoneZone(machine.get_zone(1))
    zone.update()
    assert zone.temperature_unit == "°C"
    assert zone.current_temperature == zone.native_current_temperature == 19.3
    assert zone.target_temperature == zone.native_target_temperature == 20.5


PLATFORMS = {
    "easyzone": ("EasyZoneZone", "EasyZoneMachine"),
    "innobus": ("InnobusZone", "InnobusMachine"),
    "aidoo": ("Aidoo",),
    "localapi": ("LocalAPIZone", "LocalAPIMachine", "LocalAPIOneZone"),
}


@pytest.mark.parametrize("native", [False, True])
def test_temperature_properties_by_version(monkeypatch, native):
    """Every climate class implements native_*; the old names are only
    overridden on a Home Assistant that lacks native_*."""
    import importlib

    from homeassistant.components.climate import ClimateEntity

    import custom_components.airzone_fork.compat as compat

    modules = [importlib.import_module(f"custom_components.airzone_fork.{name}")
               for name in PLATFORMS]
    if native:
        monkeypatch.setattr(
            ClimateEntity, "native_temperature_unit",
            property(lambda s: None), raising=False)
    try:
        importlib.reload(compat)
        assert compat.NATIVE_TEMPERATURES is native
        for module in modules:
            module = importlib.reload(module)
            for class_name in PLATFORMS[module.__name__.rsplit(".", 1)[1]]:
                cls = getattr(module, class_name)
                own = cls.__mro__[:cls.__mro__.index(ClimateEntity)]
                defined = set().union(*(vars(klass) for klass in own))
                assert "native_temperature_unit" in defined, class_name
                overridden = set(DEPRECATED) & defined
                assert overridden == (set() if native else set(DEPRECATED)), \
                    class_name
    finally:
        monkeypatch.undo()
        importlib.reload(compat)
        for module in modules:
            importlib.reload(module)
