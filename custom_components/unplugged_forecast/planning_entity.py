"""Shared device linkage and lifecycle for per-EV planning entities."""
from homeassistant.helpers.entity import Entity
from .const import DOMAIN


class PlanningEntity(Entity):
    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, coordinator, ev, key, label):
        self.coordinator = coordinator
        self.ev = ev
        self._attr_unique_id = f"{coordinator.entry.entry_id}_{ev['id']}_{key}"
        self._attr_name = f"{ev['name']} {label}"

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.coordinator.add_listener(self)
        self.async_on_remove(lambda: self.coordinator.listeners.remove(self))

    @property
    def device_info(self):
        return {"identifiers": {(DOMAIN, self.coordinator.entry.entry_id)}}

    @property
    def settings(self):
        return self.coordinator.planning.get(self.ev["id"], {})

    @property
    def plan(self):
        return self.coordinator.charge_plans.get(self.ev["id"], {})

    @property
    def extra_state_attributes(self):
        return {
            **self.plan, "request_api_version": 1, "ev_id": self.ev["id"], "ev_name": self.ev["name"],
            "minimum_soc": float(self.settings.get("minimum_soc", self.ev.get("max_soc", 80))),
            "finish_by": self.settings.get("finish_by") or self.plan.get("ready_by"),
            "control_mode": self.settings.get("control_mode", "Automatic"),
            "request_updated_at": self.settings.get("request_updated_at"), "custom_start": self.settings.get("custom_start"),
            "soc_entity": self.ev.get("soc_sensor"), "charge_limit_entity": self.ev.get("charge_limit_sensor"),
            "configured_power_kw": self.ev.get("charge_power_kw"), "capacity_kwh": self.ev.get("capacity_kwh"),
        }
