"""Choose a persistent charging intention for each EV."""
from homeassistant.components.select import SelectEntity
from homeassistant.util import dt as dt_util
from homeassistant.helpers import entity_platform
from homeassistant.exceptions import ServiceValidationError
import voluptuous as vol
from .charging import CONTROL_MODES
from .planning import MODES, displayed_mode
from .planning_entity import PlanningEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([ChargeSchedule(entry.runtime_data, ev) for ev in entry.runtime_data.evs] +
                       [ChargingPreference(entry.runtime_data, ev) for ev in entry.runtime_data.evs])
    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service("set_charge_request", {
        vol.Optional("minimum_soc"): vol.All(vol.Coerce(float), vol.Range(min=0, max=100)),
        vol.Optional("expected_revision"): str,
        vol.Optional("finish_by"): str, vol.Optional("mode"): vol.In(MODES),
        vol.Optional("custom_start"): str, vol.Optional("control_mode"): vol.In(CONTROL_MODES),
    }, "async_set_charge_request")


class ChargeSchedule(PlanningEntity, SelectEntity):
    _attr_options = MODES
    _attr_icon = "mdi:calendar-clock"

    def __init__(self, coordinator, ev):
        super().__init__(coordinator, ev, "charge_schedule", "Charge schedule")

    @property
    def current_option(self):
        return displayed_mode(self.settings, dt_util.utcnow(), dt_util.as_local)

    @property
    def extra_state_attributes(self):
        return {**super().extra_state_attributes, "charging_request": True}

    async def async_select_option(self, option):
        await self.coordinator.async_set_plan(self.ev["id"], "mode", option)

    async def async_set_charge_request(self, **changes):
        try:
            await self.coordinator.async_apply_request(self.ev["id"], changes)
        except ValueError as exc:
            raise ServiceValidationError(str(exc)) from exc


class ChargingPreference(PlanningEntity, SelectEntity):
    _attr_options = CONTROL_MODES
    _attr_icon = "mdi:ev-station"

    def __init__(self, coordinator, ev):
        super().__init__(coordinator, ev, "charging_preference", "Charging preference")

    @property
    def current_option(self):
        return self.settings.get("control_mode", "Automatic")

    async def async_select_option(self, option):
        await self.coordinator.async_set_plan(self.ev["id"], "control_mode", option)
