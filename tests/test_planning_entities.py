"""Planning controls and sensors are exposed by the actual HA platforms."""
import importlib
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
from datetime import time, datetime, timezone

try:
    import homeassistant
except ImportError:
    homeassistant = None


@unittest.skipIf(homeassistant is None, "Home Assistant required for planning platforms")
class PlanningEntityTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        package = ModuleType("unplugged_planning_entities_test")
        package.__path__ = [str(Path(__file__).parents[1] / "custom_components/unplugged_forecast")]
        sys.modules[package.__name__] = package
        self.package = package.__name__
        self.ev = {"id": "car", "name": "Tesla", "start_hour": 18, "max_soc": 80, "min_soc": 20, "charge_power_kw": 7}
        self.c = SimpleNamespace(entry=SimpleNamespace(entry_id="hub"), evs=[self.ev],
                                 planning={}, charge_plans={}, listeners=[], async_set_plan=AsyncMock())
        self.entry = SimpleNamespace(runtime_data=self.c)

    async def entities(self, platform):
        module = importlib.import_module(f"{self.package}.{platform}")
        added = []
        with patch("homeassistant.helpers.entity_platform.async_get_current_platform"):
            await module.async_setup_entry(None, self.entry, added.extend)
        return added

    async def test_every_control_is_on_the_existing_device_and_has_stable_id(self):
        controls = []
        for platform in ("select", "time", "datetime", "number", "switch", "button"):
            controls.extend(await self.entities(platform))
        self.assertEqual(len(controls), 10)
        ids = [entity.unique_id for entity in controls]
        self.assertEqual(len(set(ids)), 10)
        for entity in controls:
            self.assertEqual(entity.device_info["identifiers"], {("unplugged_forecast", "hub")})
            self.assertTrue(entity.unique_id.startswith("hub_car_"))
        select = next(e for e in await self.entities("select") if e.unique_id.endswith("_charge_schedule"))
        self.assertEqual(select.current_option, "Off")
        self.assertIn("Auto", select.options)
        await select.async_select_option("Tomorrow night")
        self.c.async_set_plan.assert_awaited_with("car", "mode", "Tomorrow night")

    async def test_time_driving_reminder_and_replan_controls_delegate_to_coordinator(self):
        start, ready = await self.entities("time")
        self.assertEqual(start.native_value, time(18))
        self.assertEqual(ready.native_value, time(7))
        await ready.async_set_value(time(8, 30))
        self.c.async_set_plan.assert_awaited_with("car", "ready_time", "08:30:00")
        number = next(e for e in await self.entities("number") if e.unique_id.endswith("_daily_kwh"))
        self.assertEqual(number.native_value, 8)
        await number.async_set_native_value(10)
        self.c.async_set_plan.assert_awaited_with("car", "daily_kwh", 10)
        switch, = await self.entities("switch")
        self.assertFalse(switch.is_on)
        await switch.async_turn_on()
        self.c.async_set_plan.assert_awaited_with("car", "reminders", True)
        button, = await self.entities("button")
        await button.async_press()
        self.c.async_set_plan.assert_awaited_with("car", "replan", None)

    async def test_sensors_publish_dates_energy_status_and_shortfall(self):
        # Existing sensors register immediately; provide their listener hook.
        self.c.add_listener = self.c.listeners.append
        sensors = await self.entities("sensor")
        plans = {entity.key: entity for entity in sensors if hasattr(entity, "ev") and entity.key in ("next_charge", "charge_energy", "charge_status", "driving_energy")}
        self.assertEqual(set(plans), {"next_charge", "charge_energy", "charge_status", "driving_energy"})
        self.c.charge_plans["car"] = {"status": "Scheduled", "start": "2026-11-28T07:00:00+00:00",
                                      "energy_kwh": 20, "daily_driving_kwh": 8, "can_finish": False}
        self.assertIsNotNone(plans["next_charge"].native_value.tzinfo)
        self.assertEqual(plans["charge_energy"].native_value, 20)
        self.assertEqual(plans["charge_status"].native_value, "Window too short")
        self.assertEqual(plans["driving_energy"].native_value, 8)


    async def test_selector_counts_down_and_sensor_exposes_delayed_start(self):
        select = next(e for e in await self.entities("select") if e.unique_id.endswith("_charge_schedule"))
        self.c.planning["car"] = {"mode": "In 2 nights", "plan": {"start": "2026-12-02T18:00:00+00:00"}}
        with patch("homeassistant.util.dt.utcnow", return_value=datetime(2026, 12, 1, tzinfo=timezone.utc)), \
             patch("homeassistant.util.dt.as_local", side_effect=lambda at: at):
            self.assertEqual(select.current_option, "Tomorrow night")
        self.c.add_listener = self.c.listeners.append
        sensors = await self.entities("sensor")
        sensor = next(entity for entity in sensors if entity.key == "next_charge")
        self.c.charge_plans["car"] = {"status": "Paused", "start": "2026-12-01T18:00:00+00:00",
                                      "forecast_start": "2026-12-02T21:30:00+00:00"}
        self.assertEqual(sensor.native_value.isoformat(), "2026-12-02T21:30:00+00:00")

    async def test_custom_datetime_control_is_explicit_and_sends_aware_value(self):
        control = next(e for e in await self.entities("datetime") if e.unique_id.endswith("_custom_charge_start"))
        self.assertIsNone(control.native_value)
        value = datetime(2026, 12, 20, 8, 45, tzinfo=timezone.utc)
        await control.async_set_value(value)
        self.c.async_set_plan.assert_awaited_with("car", "custom_start", value.isoformat())
        self.c.planning["car"] = {"mode": "Custom date/time", "custom_start": value.isoformat()}
        self.assertEqual(control.native_value, value)
        select = next(e for e in await self.entities("select") if e.unique_id.endswith("_charge_schedule"))
        self.assertIn("Custom date/time", select.options)
        self.assertEqual(select.current_option, "Custom date/time")

    async def test_family_inputs_delegate_and_request_service_uses_atomic_coordinator(self):
        minimum = next(e for e in await self.entities("number") if e.unique_id.endswith("_minimum_soc"))
        self.assertEqual(minimum.native_value,80)
        await minimum.async_set_native_value(65)
        self.c.async_set_plan.assert_awaited_with("car","minimum_soc",65)
        deadline = next(e for e in await self.entities("datetime") if e.unique_id.endswith("_finish_by"))
        at = datetime(2026,12,20,7,tzinfo=timezone.utc)
        await deadline.async_set_value(at)
        self.c.async_set_plan.assert_awaited_with("car","finish_by",at.isoformat())
        preference = next(e for e in await self.entities("select") if e.unique_id.endswith("_charging_preference"))
        self.assertEqual(preference.current_option,"Automatic")
        await preference.async_select_option("Paused")
        self.c.async_set_plan.assert_awaited_with("car","control_mode","Paused")
        self.c.async_apply_request=AsyncMock()
        schedule = next(e for e in await self.entities("select") if e.unique_id.endswith("_charge_schedule"))
        await schedule.async_set_charge_request(minimum_soc=65,finish_by=at.isoformat(),expected_revision="v1")
        self.c.async_apply_request.assert_awaited_once_with("car",{"minimum_soc":65,"finish_by":at.isoformat(),"expected_revision":"v1"})
        self.assertTrue(schedule.extra_state_attributes["charging_request"])
        self.assertEqual(schedule.extra_state_attributes["request_api_version"],1)

    async def test_bridge_sensors_expose_requirement_and_ceiling_separately(self):
        self.c.add_listener=self.c.listeners.append
        self.c.charging_data=lambda ev: {key:[{"time":"2026-12-15T00:00:00+00:00","value":value}] for key,value in (("required_soc",60),("maximum_soc",85),("charging_window",7))}
        sensors=await self.entities("sensor")
        bridge={e.key:e for e in sensors if hasattr(e,"ev") and e.key in ("required_soc","maximum_soc","charging_window")}
        self.assertEqual(bridge["required_soc"].native_value,60)
        self.assertEqual(bridge["maximum_soc"].native_value,85)
        self.assertEqual(bridge["charging_window"].native_value,7)
        self.assertEqual(bridge["charging_window"].extra_state_attributes["interpolation_mode"],"previous")
