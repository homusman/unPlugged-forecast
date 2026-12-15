"""Exercise history recovery and preserve valid data on empty/error responses."""
import importlib
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

try:
    import homeassistant
except ImportError:
    homeassistant = None


@unittest.skipIf(homeassistant is None, "Home Assistant required for coordinator")
class HistoryRecoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        package = ModuleType("unplugged_history_test")
        package.__path__ = [str(Path(__file__).parents[1] / "custom_components/unplugged_forecast")]
        sys.modules[package.__name__] = package
        self.module = importlib.import_module(package.__name__ + ".coordinator")
        entry = SimpleNamespace(data={"house_load": "sensor.house", "ev_power": "sensor.ev",
                                      "history_days": 7, "evs": []}, options={})
        hass = SimpleNamespace(states=SimpleNamespace(get=lambda _: SimpleNamespace(
            attributes={"unit_of_measurement": "kW"})))
        self.c = self.module.ForecastCoordinator(hass, entry)
        self.c.async_publish = AsyncMock()

    async def test_empty_startup_retries_then_recovers(self):
        now = self.module.dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
        stats = {"sensor.house": [{"start": now, "mean": 2}],
                 "sensor.ev": [{"start": now, "mean": 0.5}]}
        query = AsyncMock(side_effect=[({}, {}), (stats, {})])
        with patch.object(self.module, "get_instance", return_value=SimpleNamespace(async_add_executor_job=query)):
            await self.c.async_refresh_history()
            self.assertEqual(self.c.history_diagnostics["status"], "retrying")
            self.assertEqual(self.c._history_count, 0)
            await self.c._retry_history()
            self.assertEqual(query.await_count, 1)
            self.c._history_retry_at = None  # Simulate the retry becoming due.
            await self.c._retry_history()
            self.assertEqual(self.c.history_diagnostics["status"], "ready")
            self.assertEqual(self.c._history_count, 1)
            self.assertIn(1.5, self.c._baseline)
            await self.c._retry_history()
            self.assertEqual(query.await_count, 2)

    async def test_empty_refresh_preserves_previous_model_and_explains_counts(self):
        self.c._baseline = [2] * 24
        self.c._history_count = 48
        self.c._sessions = [{"sentinel": True}]
        query = AsyncMock(return_value=({}, {}))
        with patch.object(self.module, "get_instance", return_value=SimpleNamespace(async_add_executor_job=query)):
            await self.c.async_refresh_history()
        self.assertEqual(self.c._baseline, [2] * 24)
        self.assertEqual(self.c._history_count, 48)
        self.assertEqual(self.c._sessions, [{"sentinel": True}])
        self.assertEqual(self.c.history_diagnostics["matched_hours_returned"], 0)
        self.assertIn("No overlapping", self.c.history_diagnostics["last_error"])

    async def test_retry_does_not_queue_behind_an_active_refresh(self):
        self.c.async_refresh_history = AsyncMock()
        async with self.c._lock:
            await self.c._retry_history()
        self.c.async_refresh_history.assert_not_awaited()

    async def test_inertia_learns_non_ev_load_and_ignores_ev_power(self):
        from datetime import timedelta
        states = {"sensor.house": 2, "sensor.ev": 0}
        self.c.hass.states.get = lambda entity: SimpleNamespace(
            state=str(states[entity]), attributes={"unit_of_measurement": "kW"})
        self.c.entry.data.update(horizon_hours=6, interval_minutes=30,
                                 live_correction_mode="inertia", live_decay_minutes=0)
        self.c._baseline = [1] * 24
        self.c._history_count = 578
        # Use the real publishing path rather than the history-test stub.
        publish = self.module.ForecastCoordinator.async_publish
        start = self.module.dt_util.utcnow()
        for minute in range(41):
            with patch.object(self.module.dt_util, "utcnow", return_value=start + timedelta(minutes=minute)):
                await publish(self.c)
        self.assertEqual(self.c.current_kw, 2)
        self.assertGreater(self.c.forecast[0]["value"], 1.65)
        self.assertEqual(self.c.forecast[-1]["value"], 1)
        self.assertTrue(self.c.correction_diagnostics["learning"])
        state_type = type(self.c._inertia)
        self.c._inertia = state_type()
        states["sensor.ev"] = 1  # Entire deviation is now measured EV demand.
        for minute in range(41, 81):
            with patch.object(self.module.dt_util, "utcnow", return_value=start + timedelta(minutes=minute)):
                await publish(self.c)
        self.assertEqual(self.c.correction_diagnostics["applied_correction_kw"], 0)


    def configure_charging_ev(self, power=0, soc=50, target=80):
        self.states = {"sensor.house": 1 + power, "sensor.ev": power,
                       "sensor.soc": soc, "number.limit": target}
        self.c.hass.states.get = lambda entity: SimpleNamespace(
            state=str(self.states[entity]), attributes={"unit_of_measurement": "kW"})
        self.c.entry.data.update(horizon_hours=24, interval_minutes=30, live_correction_mode="none",
                                evs=[{"id": "car", "name": "Tesla", "soc_sensor": "sensor.soc",
                                      "charge_limit_sensor": "number.limit", "min_soc": 20,
                                      "max_soc": 70, "capacity_kwh": 60, "charge_power_kw": 7,
                                      "start_hour": 18, "probability_gamma": 2}])
        self.c._baseline = [1] * 24
        self.c._history_count = 24
        self.now = self.module.dt_util.utcnow().replace(minute=0, second=0, microsecond=0)

    async def publish_charge(self, minutes=0):
        from datetime import timedelta
        with patch.object(self.module.dt_util, "utcnow", return_value=self.now + timedelta(minutes=minutes)):
            await self.module.ForecastCoordinator.async_publish(self.c)
        self.assertTrue(self.c.forecast, self.c.status)
        return self.c.ev_details[0]

    async def test_live_limit_and_evse_rate_changes_update_active_session(self):
        self.configure_charging_ev()
        info = await self.publish_charge()
        self.assertEqual(info["target_soc"], 80)
        self.assertEqual(info["energy_to_target_kwh"], 20)
        self.assertEqual(info["charge_power_kw"], 7)
        for minute, power in ((1, 6), (2, 3), (3, 2.95)):
            self.states.update({"sensor.ev": power, "sensor.house": 1 + power})
            with patch.object(self.module, "construct_forecast", wraps=self.module.construct_forecast) as build:
                info = await self.publish_charge(minute)
            session = build.call_args_list[0].kwargs["sessions"][0]
            self.assertEqual(session["power"], power)
            self.assertAlmostEqual((session["end"] - session["start"]).total_seconds() / 3600, 20 / power)
            self.assertEqual(info["charge_power_source"], "measured EVSE")
            self.assertEqual(info["energy_to_target_kwh"], 20)
            self.assertEqual(info["charge_power_kw"], power)
        self.states["number.limit"] = 90
        info = await self.publish_charge(4)
        self.assertEqual(info["target_soc"], 90)
        self.assertAlmostEqual(info["energy_to_target_kwh"], 26.67, places=2)
        self.states["sensor.soc"] = 90
        info = await self.publish_charge(5)
        self.assertEqual(info["energy_to_target_kwh"], 0)
        self.assertEqual(info["estimated_remaining_hours"], 0)
        self.assertNotIn("provisional", info["identification"])

    async def test_charge_limit_grace_fallback_and_recovery_preserve_household(self):
        self.configure_charging_ev(power=3)
        self.assertEqual((await self.publish_charge())["target_soc"], 80)
        self.states["number.limit"] = "unavailable"
        info = await self.publish_charge(5)
        self.assertEqual(info["target_soc"], 80)
        self.assertEqual(info["target_source"], "cached charge limit")
        info = await self.publish_charge(11)
        self.assertEqual(info["target_soc"], 70)
        self.assertEqual(info["target_source"], "configured fallback")
        self.states["number.limit"] = 60
        self.assertEqual((await self.publish_charge(12))["target_soc"], 60)
        self.assertNotIn("number.limit", self.c._input_health)

    async def test_charge_limit_changes_are_watched(self):
        self.configure_charging_ev()
        self.c.async_refresh_history = AsyncMock()
        with patch.object(self.module, "async_track_state_change_event", return_value=lambda: None) as watch, \
             patch.object(self.module, "async_track_time_interval", return_value=lambda: None), \
             patch.object(self.module, "async_track_time_change", return_value=lambda: None):
            await self.c.async_start()
        self.assertIn("number.limit", watch.call_args.args[1])
        await self.c.async_stop()

    async def test_charge_rate_changes_below_household_deadband_still_publish(self):
        self.configure_charging_ev(power=3)
        listener = SimpleNamespace(hass=True, async_write_ha_state=unittest.mock.Mock())
        self.c.listeners.append(listener)
        await self.publish_charge()
        self.states.update({"sensor.ev": 2.95, "sensor.house": 3.95})
        await self.publish_charge()
        self.assertEqual(listener.async_write_ha_state.call_count, 2)


    async def test_planned_session_replaces_probabilistic_forecasts_and_persists(self):
        self.configure_charging_ev()
        self.c.entry.entry_id = "test-entry"
        self.c.planning["car"] = {"mode": "Tomorrow night"}
        with patch.object(self.module, "candidate_weights", side_effect=AssertionError("probabilistic forecast used")), \
             patch.object(self.module, "construct_forecast", wraps=self.module.construct_forecast) as build:
            await self.publish_charge()
        sessions = build.call_args_list[0].kwargs["sessions"]
        self.assertEqual(len(sessions), 1)
        plan = self.c.charge_plans["car"]
        self.assertEqual(sessions[0]["start"].isoformat(), plan["start"])
        self.assertEqual(sessions[0]["power"], 7)
        self.assertEqual(self.c.ev_details[0]["charge_probability"], 1)
        from unittest.mock import Mock
        store = SimpleNamespace(async_load=AsyncMock(return_value=self.c.planning),
                                async_save=AsyncMock(), async_delay_save=Mock())
        with patch.object(self.module, "Store", return_value=store):
            await self.c.async_load_plans()
        self.assertEqual(self.c.planning["car"]["plan"]["start"], plan["start"])
        await self.c.async_stop()
        store.async_save.assert_awaited()

    async def test_skip_does_not_hide_actual_unplanned_charging(self):
        self.configure_charging_ev()
        self.c.planning["car"] = {"mode": "Skip"}
        await self.publish_charge()
        self.assertEqual(self.c.ev_details[0]["expected_energy_kwh"], 0)
        self.states.update({"sensor.ev": 3, "sensor.house": 4})
        with patch.object(self.module, "construct_forecast", wraps=self.module.construct_forecast) as build:
            await self.publish_charge(1)
        self.assertEqual(len(build.call_args_list[0].kwargs["sessions"]), 1)
        self.assertEqual(build.call_args_list[0].kwargs["sessions"][0]["power"], 3)

    async def test_time_changes_keep_the_original_manual_evening_date(self):
        self.configure_charging_ev()
        self.c.planning["car"] = {"mode": "Tomorrow night"}
        await self.publish_charge()
        original = self.c.planning["car"]["plan"]["start"]
        self.c.async_publish = AsyncMock()
        await self.c.async_set_plan("car", "start_time", "19:00:00")
        changed = self.c.planning["car"]["plan"]["start"]
        self.assertEqual(self.module.dt_util.as_local(self.module.datetime.fromisoformat(original)).date(),
                         self.module.dt_util.as_local(self.module.datetime.fromisoformat(changed)).date())
        self.assertEqual(self.module.dt_util.as_local(self.module.datetime.fromisoformat(changed)).hour, 19)

    async def test_reminders_are_opt_in_and_deduplicated(self):
        from datetime import timedelta
        self.configure_charging_ev()
        self.c.entry.entry_id = "test-entry"
        start = self.module.dt_util.as_local(self.now).replace(hour=18)
        end = start + timedelta(hours=13)
        self.c.planning["car"] = {"mode": "Tonight", "plan": {
            "start": start.isoformat(), "ready_by": end.isoformat(), "status": "Scheduled"}}
        ev = self.c.evs[0]
        with patch.object(self.module.persistent_notification, "async_create") as notify:
            self.c._update_charge_plan(ev, start - timedelta(hours=1), 50, 80, False, 0)
            notify.assert_not_called()
            self.c.planning["car"]["reminders"] = True
            self.c._update_charge_plan(ev, start - timedelta(hours=1), 50, 80, False, 0)
            self.c._update_charge_plan(ev, start - timedelta(minutes=30), 50, 80, False, 0)
            self.assertEqual(notify.call_count, 1)
            self.c._update_charge_plan(ev, end + timedelta(minutes=1), 50, 80, False, 0)
            self.c._update_charge_plan(ev, end + timedelta(minutes=2), 50, 80, False, 0)
            self.assertEqual(notify.call_count, 2)


    async def test_overdue_forecast_stays_outside_current_interval_and_keeps_energy(self):
        from datetime import timedelta
        self.configure_charging_ev()
        original = self.now - timedelta(hours=1)
        for interval in (15, 30, 60):
            self.c.entry.data["interval_minutes"] = interval
            self.c.planning["car"] = {"mode": "Tonight", "plan": {
                "start": original.isoformat(), "ready_by": (original + timedelta(hours=12)).isoformat(),
                "status": "Scheduled"}}
            for minute in (0, 5, 1440):
                with patch.object(self.module, "construct_forecast", wraps=self.module.construct_forecast) as build:
                    await self.publish_charge(minute)
                sessions = build.call_args_list[0].kwargs["sessions"]
                self.assertEqual(len(sessions), 1)
                now = self.now + timedelta(minutes=minute)
                self.assertEqual(sessions[0]["start"], now + timedelta(minutes=max(30, interval)))
                energy = sessions[0]["power"] * (sessions[0]["end"] - sessions[0]["start"]).total_seconds() / 3600
                self.assertAlmostEqual(energy, 20, places=5)
                self.assertEqual(self.c.forecast[0]["value"], 1)
                self.assertEqual(self.c.planning["car"]["plan"]["start"], original.isoformat())

    async def test_partial_session_forecasts_remaining_energy_then_resumes_measured_power(self):
        from datetime import timedelta
        self.configure_charging_ev(power=3, soc=35)
        self.c.planning["car"] = {"mode": "Tonight", "daily_kwh": 0}
        await self.publish_charge()
        self.assertEqual(self.c.ev_details[0]["energy_to_target_kwh"], 30)
        self.states.update({"sensor.soc": 65, "sensor.ev": 0, "sensor.house": 1})
        for minute in (180, 1440):
            with patch.object(self.module, "construct_forecast", wraps=self.module.construct_forecast) as build:
                await self.publish_charge(minute)
            session, = build.call_args_list[0].kwargs["sessions"]
            self.assertAlmostEqual(session["power"] * (session["end"] - session["start"]).total_seconds()/3600, 10, places=5)
            self.assertEqual(self.c.charge_plans["car"]["status"], "Paused")
            self.assertEqual(self.c.ev_details[0]["energy_to_target_kwh"], 10)
            self.assertEqual(self.c.forecast[0]["value"], 1)
        self.states.update({"sensor.ev": 3, "sensor.house": 4})
        with patch.object(self.module, "construct_forecast", wraps=self.module.construct_forecast) as build:
            await self.publish_charge(1441)
        session, = build.call_args_list[0].kwargs["sessions"]
        self.assertEqual(session["start"], self.now + timedelta(minutes=1441))
        self.assertEqual(session["power"], 3)
        self.assertEqual(self.c.charge_plans["car"]["status"], "Charging")

    async def test_midnight_refreshes_entity_states_even_without_a_forecast(self):
        from unittest.mock import Mock
        listener = SimpleNamespace(hass=True, async_write_ha_state=Mock())
        self.c.listeners.append(listener)
        self.c.async_publish = AsyncMock()
        await self.c._midnight()
        self.c.async_publish.assert_awaited_once()
        listener.async_write_ha_state.assert_called_once()


    async def test_manual_selection_anchors_date_before_any_sensor_read(self):
        self.configure_charging_ev()
        # No publish/read is needed to bind a relative choice to an actual date.
        self.c.async_publish = AsyncMock()
        with patch.object(self.module.dt_util, "utcnow", return_value=self.now):
            await self.c.async_set_plan("car", "mode", "In 2 nights")
        record = self.c.planning["car"]["plan"]
        from datetime import timedelta
        self.assertEqual(self.module.dt_util.as_local(self.module.datetime.fromisoformat(record["start"])).date(),
                         self.module.dt_util.as_local(self.now).date() + timedelta(days=2))
        self.assertEqual(record["status"], "Scheduled")

    async def test_completed_charge_and_lagging_evse_do_not_erase_household(self):
        self.configure_charging_ev(power=7)
        self.c.planning["car"] = {"mode": "Tonight"}
        self.c.entry.data.update(live_correction_mode="inertia")
        await self.publish_charge()
        self.states.update({"sensor.house": 1, "sensor.soc": 80})
        # EVSE still reports 7 kW while the house and SoC have already updated.
        await self.publish_charge(1)
        self.assertEqual(self.c.charge_plans["car"]["status"], "Completed")
        self.assertEqual(self.c.ev_details[0]["energy_to_target_kwh"], 0)
        self.assertTrue(all(point["value"] == 1 for point in self.c.forecast))
        self.assertFalse(self.c.power_balance["coherent"])
        self.assertFalse(self.c.correction_diagnostics["learning"])
        self.states["sensor.ev"] = 0
        await self.publish_charge(2)
        self.assertTrue(self.c.power_balance["coherent"])
        self.assertEqual(self.c.baseload_kw, 1)
        self.assertTrue(all(point["value"] == 1 for point in self.c.forecast))

    async def test_history_does_not_learn_clamped_zero_from_impossible_ev_power(self):
        from datetime import timedelta
        now = self.module.dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
        earlier = now - timedelta(days=1)
        stats = {"sensor.house": [{"start": earlier, "mean": 1}, {"start": now, "mean": 1}],
                 "sensor.ev": [{"start": earlier, "mean": 0}, {"start": now, "mean": 7}]}
        self.c._input = lambda *args: 0
        query = AsyncMock(return_value=(stats, {}))
        self.c.async_publish = AsyncMock()
        with patch.object(self.module, "get_instance", return_value=SimpleNamespace(async_add_executor_job=query)):
            await self.c.async_refresh_history()
        hour = self.module.dt_util.as_local(now).hour
        self.assertEqual(self.c._baseline[hour], 1)
        self.assertEqual(self.c._baseline_counts[hour], 1)
        self.assertEqual(self.c.history_diagnostics["excluded_inconsistent_power_hours"], 1)

    async def test_custom_date_is_prepared_without_enabling_and_edit_replaces_only_custom_plan(self):
        from datetime import timedelta
        self.configure_charging_ev()
        self.c.async_publish = AsyncMock()
        at = self.now + timedelta(days=4, hours=2, minutes=35)
        await self.c.async_set_plan("car", "custom_start", at.isoformat())
        self.assertEqual(self.c.planning["car"].get("mode", "Off"), "Off")
        self.assertNotIn("plan", self.c.planning["car"])
        await self.c.async_set_plan("car", "mode", "Custom date/time")
        record = self.c.planning["car"]["plan"]
        self.assertEqual(self.module.datetime.fromisoformat(record["start"]), at)
        original = record["start"]
        await self.c.async_set_plan("car", "start_time", "23:00:00")
        self.assertEqual(self.c.planning["car"]["plan"]["start"], original)
        await self.c.async_set_plan("car", "ready_time", "20:00:00")
        self.assertEqual(self.c.planning["car"]["plan"]["start"], original)
        changed = at + timedelta(days=1)
        await self.c.async_set_plan("car", "custom_start", changed.isoformat())
        self.assertEqual(self.module.datetime.fromisoformat(self.c.planning["car"]["plan"]["start"]), changed)
        await self.c.async_set_plan("car", "mode", "Tomorrow night")
        relative = self.c.planning["car"]["plan"]["start"]
        await self.c.async_set_plan("car", "custom_start", at.isoformat())
        self.assertEqual(self.c.planning["car"]["plan"]["start"], relative)

    async def test_custom_mode_without_date_waits_and_naive_edits_are_rejected_before_mutation(self):
        self.configure_charging_ev()
        self.c.async_publish = AsyncMock()
        await self.c.async_set_plan("car", "mode", "Custom date/time")
        self.assertNotIn("plan", self.c.planning["car"])
        with self.assertRaisesRegex(ValueError, "timezone"):
            await self.c.async_set_plan("car", "custom_start", "2026-12-20T18:00:00")
        self.assertNotIn("custom_start", self.c.planning["car"])

    async def test_family_request_rejects_stale_revision_without_mutation(self):
        self.c.entry.data["evs"]=[{"id":"car","start_hour":18,"max_soc":80}]
        self.c.planning={"car":{"mode":"Off","minimum_soc":50,"request_updated_at":"v2"}}
        with self.assertRaisesRegex(ValueError,"changed elsewhere"):
            await self.c.async_apply_request("car",{"expected_revision":"v1","minimum_soc":65})
        self.assertEqual(self.c.planning["car"]["minimum_soc"],50)
        self.c.async_publish.assert_not_awaited()
        self.c._persist_plans=lambda:None
        await self.c.async_apply_request("car",{"expected_revision":"v2","minimum_soc":65})
        self.assertEqual(self.c.planning["car"]["minimum_soc"],65)
        self.c.async_publish.assert_awaited_once()

    async def test_household_only_forecast_excludes_actual_ev_charge(self):
        self.configure_charging_ev(power=3)
        await self.publish_charge()
        self.assertAlmostEqual(self.c.forecast[0]["value"],4)
        self.assertAlmostEqual(self.c.household_forecast[0]["value"],1)
        self.assertTrue(all(point["value"]==1 for point in self.c.household_forecast))
