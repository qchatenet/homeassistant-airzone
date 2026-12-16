import logging
from typing import Any, Dict, Optional

from homeassistant import config_entries, core
from homeassistant.const import CONF_DEVICE_CLASS, CONF_DEVICE_ID, CONF_HOST, CONF_PORT
import homeassistant.helpers.config_validation as cv
import voluptuous as vol

from .const import (
    CONF_SPEED_PERCENTAGE,
    CONF_USE_RTU_FRAMER,
    DEFAULT_DEVICE_CLASS,
    DEFAULT_DEVICE_ID,
    DEFAULT_SPEED_AS_PER,
    DEFAULT_USE_RTU_FRAMER,
    DOMAIN,
    SYSTEM_TYPES,
)

_LOGGER = logging.getLogger(__name__)

AIRZONE_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): cv.string,
        vol.Required(CONF_PORT, default=7000): vol.Coerce(int),
        vol.Optional(CONF_DEVICE_ID, default=DEFAULT_DEVICE_ID): int,
        vol.Optional(CONF_DEVICE_CLASS, default=DEFAULT_DEVICE_CLASS): vol.In(SYSTEM_TYPES),
        vol.Optional(CONF_SPEED_PERCENTAGE, default=DEFAULT_SPEED_AS_PER): cv.boolean,
        vol.Optional(CONF_USE_RTU_FRAMER, default=DEFAULT_USE_RTU_FRAMER): cv.boolean,

    }
)

class AirzoneConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Github Custom config flow."""

    data: Optional[Dict[str, Any]]

    async def async_step_user(self, user_input: Optional[Dict[str, Any]] = None):
        """Invoked when a user initiates a flow via the user interface."""
        errors: Dict[str, str] = {}
        if user_input is not None:

            from airzone import airzone_factory
            port = user_input[CONF_PORT]
            host = user_input[CONF_HOST]
            machine_id = user_input[CONF_DEVICE_ID]
            system_class = user_input[CONF_DEVICE_CLASS]
            await self.async_set_unique_id(f"{system_class}_{host}_{port}_{machine_id}")
            self._abort_if_unique_id_configured()
            extra_args = {}
            if system_class == "aidoo":
                extra_args["speed_as_per"] = user_input[CONF_SPEED_PERCENTAGE]
            if system_class != "localapi":
                extra_args["use_rtu_framer"] = user_input[CONF_USE_RTU_FRAMER]
            try:
                m = await self.hass.async_add_executor_job(lambda: airzone_factory(host, port, machine_id, system_class, **extra_args))
                if not m.machine_state:
                    errors["base"] = "connection"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Cannot connect to the Airzone system")
                errors["base"] = "connection"
            if not errors:
                self.data = user_input

                return self.async_create_entry(
                    title=f"Airzone {system_class} {host}", data=self.data)

        return self.async_show_form(
            step_id="user", data_schema=AIRZONE_SCHEMA, errors=errors
        )
