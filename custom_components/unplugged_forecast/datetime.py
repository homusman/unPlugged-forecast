"""Absolute custom charging start, shown in Home Assistant's local time zone."""
from datetime import datetime
from homeassistant.components.datetime import DateTimeEntity
from .planning_entity import PlanningEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([CustomChargeStart(entry.runtime_data, ev) for ev in entry.runtime_data.evs] +
                       [FinishChargingBy(entry.runtime_data, ev) for ev in entry.runtime_data.evs])


class CustomChargeStart(PlanningEntity, DateTimeEntity):
    _attr_icon = "mdi:calendar-clock"

    def __init__(self, coordinator, ev):
        super().__init__(coordinator, ev, "custom_charge_start", "Custom charging start")

    @property
    def native_value(self):
        value = self.settings.get("custom_start")
        return datetime.fromisoformat(value) if value else None

    async def async_set_value(self, value):
        await self.coordinator.async_set_plan(self.ev["id"], "custom_start", value.isoformat())


class FinishChargingBy(PlanningEntity, DateTimeEntity):
    _attr_icon = "mdi:car-clock"

    def __init__(self, coordinator, ev):
        super().__init__(coordinator, ev, "finish_by", "Finish charging by")

    @property
    def native_value(self):
        value = self.settings.get("finish_by") or self.plan.get("ready_by")
        return datetime.fromisoformat(value) if value else None

    async def async_set_value(self, value):
        await self.coordinator.async_set_plan(self.ev["id"], "finish_by", value.isoformat())
