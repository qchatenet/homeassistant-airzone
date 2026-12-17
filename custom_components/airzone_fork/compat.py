"""Compatibility helpers across Home Assistant versions."""
from homeassistant.components.climate import ClimateEntity

# Recent Home Assistant versions read native_* temperatures and flag the
# entities that still override the old properties. Older versions only know
# the old names: provide them as aliases there and nowhere else.
NATIVE_TEMPERATURES = hasattr(ClimateEntity, "native_temperature_unit")


class TemperatureCompat:
    """Old temperature properties, only on Home Assistant without native_*."""

    if not NATIVE_TEMPERATURES:
        # Defaults of the native_* properties, as recent versions define
        # them, for the entities that do not override them (machines).
        @property
        def native_temperature_unit(self):
            return self._attr_temperature_unit

        @property
        def native_current_temperature(self):
            return self._attr_current_temperature

        @property
        def native_target_temperature(self):
            return self._attr_target_temperature

        @property
        def temperature_unit(self):
            return self.native_temperature_unit

        @property
        def current_temperature(self):
            return self.native_current_temperature

        @property
        def target_temperature(self):
            return self.native_target_temperature
