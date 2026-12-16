"""Home Assistant climate entities for Airzone EasyZone (Modbus)."""
import logging

from airzone.easyzone import HEAT_MODES, FanSpeed
from homeassistant.components.climate import (
    ClimateEntity,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.helpers.device_registry import DeviceInfo

from .const import (
    EASYZONE_DEFAULT_HEAT_MODE,
    EASYZONE_HVAC_TO_MODE,
    EASYZONE_MACHINE_HVAC_MODES,
    EASYZONE_MACHINE_SUPPORT_FLAGS,
    EASYZONE_MODE_TO_HVAC,
    EASYZONE_ZONE_MODE_TO_HVAC,
    EASYZONE_ZONE_SUPPORT_FLAGS,
    DOMAIN,
    ZONE_FAN_MODES,
    ZONE_FAN_MODES_R,
)

_LOGGER = logging.getLogger(__name__)


def _machine_device_info(machine) -> DeviceInfo:
    return DeviceInfo(
        identifiers={(DOMAIN, machine.unique_id)},
        manufacturer="Airzone",
        model="EasyZone",
        name=f"Airzone EasyZone {machine._machineId}",
    )


def _refresh(entity, refresh) -> None:
    """Run a Modbus refresh and track availability (log once per outage)."""
    try:
        refresh()
    except Exception as err:  # noqa: BLE001 - pymodbus/OSError/EasyZoneError
        if entity._attr_available:
            _LOGGER.warning("%s unavailable: %s", entity.name, err)
        entity._attr_available = False
        return
    if not entity._attr_available:
        _LOGGER.info("%s is back online", entity.name)
    entity._attr_available = True


# Recent Home Assistant versions read native_* temperatures and flag the
# entities that still override the old properties. Older versions only know
# the old names: provide them as aliases there and nowhere else.
NATIVE_TEMPERATURES = hasattr(ClimateEntity, "native_temperature_unit")


class _TemperatureCompat:
    """Old temperature properties, only on Home Assistant without native_*."""

    if not NATIVE_TEMPERATURES:
        @property
        def temperature_unit(self):
            return self.native_temperature_unit

        @property
        def current_temperature(self):
            return self.native_current_temperature

        @property
        def target_temperature(self):
            return self.native_target_temperature


class EasyZoneZone(_TemperatureCompat, ClimateEntity):
    """Representation of an EasyZone zone."""

    _attr_target_temperature_step = 0.5

    def __init__(self, airzone_zone):
        self._airzone_zone = airzone_zone
        zone_name = airzone_zone.name
        self._name = (f"Airzone {zone_name}" if zone_name
                      else f"Airzone Zone {airzone_zone._zone_id}")
        self._state_attrs = {}
        self._attr_min_temp = airzone_zone.min_temp
        self._attr_max_temp = airzone_zone.max_temp
        # One device per zone so each can be put in its own area. No
        # via_device: entities are added concurrently, the control unit
        # device may not exist yet, and recent Home Assistant versions
        # reject a via_device that does not exist.
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, airzone_zone.unique_id)},
            manufacturer="Airzone",
            model="EasyZone zone",
            name=self._name,
        )
        _LOGGER.info("Airzone EasyZone configure zone %s", self._name)

    @property
    def name(self):
        return self._name

    @property
    def unique_id(self):
        return self._airzone_zone.unique_id

    @property
    def supported_features(self):
        return EASYZONE_ZONE_SUPPORT_FLAGS

    @property
    def native_temperature_unit(self):
        return UnitOfTemperature.CELSIUS

    @property
    def extra_state_attributes(self):
        return self._state_attrs

    # -- modes
    def _active_mode(self) -> HVACMode:
        """Mode of the zone, ignoring on/off. Falls back to the machine."""
        zone = self._airzone_zone
        mode = EASYZONE_ZONE_MODE_TO_HVAC.get(zone.zone_mode.name)
        if mode is None:
            mode = EASYZONE_MODE_TO_HVAC.get(
                zone._machine.operation_mode.name, HVACMode.HEAT)
        return mode

    @property
    def hvac_mode(self) -> HVACMode:
        if not self._airzone_zone.is_on:
            return HVACMode.OFF
        return self._active_mode()

    @property
    def hvac_modes(self) -> list[HVACMode]:
        # The heat/cool mode is system wide: a zone is either off or follows it.
        modes = [HVACMode.OFF]
        active = self._active_mode()
        if active != HVACMode.OFF:
            modes.append(active)
        return modes

    def set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode == HVACMode.OFF:
            self._airzone_zone.turn_off()
            return
        self._airzone_zone.turn_on()
        if hvac_mode != self._active_mode():
            _LOGGER.warning(
                "%s: the mode is system wide, change it on the machine entity",
                self._name)

    def turn_on(self):
        self._airzone_zone.turn_on()

    def turn_off(self):
        self._airzone_zone.turn_off()

    @property
    def hvac_action(self) -> HVACAction | None:
        mode = self.hvac_mode
        zone = self._airzone_zone
        if mode == HVACMode.OFF:
            return HVACAction.OFF
        if mode == HVACMode.FAN_ONLY:
            return HVACAction.FAN
        demand = zone.is_radiant_demand or zone.is_air_demand
        if mode == HVACMode.HEAT:
            return HVACAction.HEATING if demand else HVACAction.IDLE
        if mode == HVACMode.COOL:
            return HVACAction.COOLING if demand else HVACAction.IDLE
        if mode == HVACMode.DRY:
            return HVACAction.DRYING if demand else HVACAction.IDLE
        return HVACAction.IDLE

    # -- temperatures and humidity
    @property
    def native_current_temperature(self):
        return self._airzone_zone.current_temperature

    @property
    def native_target_temperature(self):
        return self._airzone_zone.signal_temperature_value

    @property
    def current_humidity(self):
        return self._airzone_zone.humidity

    def set_temperature(self, **kwargs):
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None:
            return
        self._airzone_zone.set_signal_temperature_value(float(temperature))

    # -- refresh
    def update(self):
        zone = self._airzone_zone
        _refresh(self, zone.retrieve_zone_state)
        if not self._attr_available:
            return
        self._attr_min_temp = zone.min_temp
        self._attr_max_temp = zone.max_temp
        self._state_attrs = {
            'is_on': zone.is_on,
            'zone_mode': zone.zone_mode.name,
            'radiant_demand': zone.is_radiant_demand,
            'air_demand': zone.is_air_demand,
            'remote_probe_temperature': zone.remote_probe_temperature,
            'local_temperature': zone.local_temperature,
            'schedule_disabled': zone.is_schedule_disabled,
            'sleep_mode': zone.sleep_mode.name,
        }
        _LOGGER.debug(str(zone))


class EasyZoneMachine(_TemperatureCompat, ClimateEntity):
    """Representation of the EasyZone control unit (system mode)."""

    def __init__(self, airzone_machine):
        self._name = "Airzone Machine " + str(airzone_machine._machineId)
        self._airzone_machine = airzone_machine
        self._attr_device_info = _machine_device_info(airzone_machine)
        _LOGGER.info("Airzone EasyZone configure machine %s", self._name)

    @property
    def name(self):
        return self._name

    @property
    def unique_id(self):
        return self._airzone_machine.unique_id

    @property
    def supported_features(self):
        return EASYZONE_MACHINE_SUPPORT_FLAGS

    @property
    def native_temperature_unit(self):
        return UnitOfTemperature.CELSIUS

    @property
    def hvac_mode(self) -> HVACMode:
        return EASYZONE_MODE_TO_HVAC.get(
            self._airzone_machine.operation_mode.name, HVACMode.OFF)

    @property
    def hvac_modes(self) -> list[HVACMode]:
        return EASYZONE_MACHINE_HVAC_MODES

    def set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        machine = self._airzone_machine
        if hvac_mode == HVACMode.HEAT:
            # keep the current heating variant, otherwise use the default one
            if machine.operation_mode not in HEAT_MODES:
                machine.operation_mode = EASYZONE_DEFAULT_HEAT_MODE
            return
        name = EASYZONE_HVAC_TO_MODE.get(hvac_mode)
        if name:
            machine.operation_mode = name

    # -- fan (system wide)
    @property
    def fan_mode(self):
        return ZONE_FAN_MODES_R[self._airzone_machine.fan_speed.name]

    @property
    def fan_modes(self):
        return list(ZONE_FAN_MODES.keys())

    def set_fan_mode(self, fan_mode: str) -> None:
        machine = self._airzone_machine
        speed = FanSpeed[ZONE_FAN_MODES[fan_mode]]
        if hasattr(machine, "set_fan_speed"):
            machine.set_fan_speed(speed)
        else:
            # python-airzone installed before set_fan_speed existed (Home
            # Assistant does not reinstall a URL requirement): same write.
            machine.update_register_bits(0, 9, 10, int(speed))
            machine.update()

    @property
    def extra_state_attributes(self):
        machine = self._airzone_machine
        state = machine.machine_state or [0]
        return {
            'operation_mode': machine.operation_mode.name,
            'raw_register_0': hex(state[0]),
            'clock': machine.clock if machine.machine_state else None,
        }

    def update(self):
        _refresh(self, self._airzone_machine.update)
        _LOGGER.debug(str(self._airzone_machine))
