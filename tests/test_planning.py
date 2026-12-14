"""Charging intentions remain stable across clock changes and restarts."""
from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
import unittest
from zoneinfo import ZoneInfo

spec = importlib.util.spec_from_file_location("planning_test", Path(__file__).parents[1] / "custom_components/unplugged_forecast/planning.py")
planning = importlib.util.module_from_spec(spec)
spec.loader.exec_module(planning)
TZ = ZoneInfo("Australia/Sydney")
UTC = timezone.utc


class PlanningTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 11, 27, 10, tzinfo=TZ).astimezone(UTC)
        self.ev = {"id": "car", "start_hour": 18, "min_soc": 20, "capacity_kwh": 60, "charge_power_kw": 7}
        self.settings = {}

    def update(self, now=None, soc=50, target=80, active=False, power=3, rows=()):
        return planning.update_plan(self.settings, self.ev, now or self.now, soc, target,
                                    active, power, rows, lambda at: at.astimezone(TZ))

    def test_default_off_and_skip_do_not_create_intentions(self):
        self.assertEqual(self.update()["status"], "Off")
        self.settings["mode"] = "Skip"
        self.assertEqual(self.update()["status"], "Skipped")
        self.assertNotIn("plan", self.settings)

    def test_manual_date_is_concrete_and_survives_restart_and_midnight(self):
        self.settings["mode"] = "Tomorrow night"
        first = self.update()
        self.assertEqual(datetime.fromisoformat(first["start"]).astimezone(TZ).day, 28)
        self.settings = json.loads(json.dumps(self.settings))
        later = self.update(self.now + timedelta(hours=15))
        self.assertEqual(first["start"], later["start"])
        self.assertEqual(first["ready_by"], later["ready_by"])

    def test_each_manual_option_offsets_the_calendar_date(self):
        for offset, mode in enumerate(planning.RELATIVE_MODES):
            self.settings = {"mode": mode}
            result = self.update()
            day = datetime.fromisoformat(result["start"]).astimezone(TZ).date()
            self.assertEqual(day, self.now.astimezone(TZ).date() + timedelta(days=offset))

    def test_projected_driving_increases_energy_before_future_session(self):
        self.settings = {"mode": "Tomorrow night", "daily_kwh": 8}
        result = self.update()
        self.assertGreater(result["energy_kwh"], 20)
        self.assertLess(result["projected_soc"], 50)
        self.assertEqual(result["driving_source"], "configured fallback")

    def test_auto_date_is_retained_when_soc_improves(self):
        self.settings = {"mode": "Auto"}
        first = self.update(soc=70)
        later = self.update(self.now + timedelta(hours=1), soc=75)
        self.assertEqual(first["start"], later["start"])
        self.assertGreater(datetime.fromisoformat(first["start"]), self.now + timedelta(days=1))

    def test_auto_can_bring_forward_a_reserve_risk(self):
        self.settings = {"mode": "Auto"}
        first = self.update(soc=70)
        later = self.update(self.now + timedelta(hours=1), soc=22)
        self.assertLess(later["start"], first["start"])
        self.assertIn("reserve", self.settings["plan"]["reason"])

    def test_active_session_uses_current_soc_and_measured_power(self):
        self.settings = {"mode": "Tonight"}
        first = self.update(active=True, power=6)
        second = self.update(active=True, power=3)
        self.assertEqual(first["energy_kwh"], 20)
        self.assertEqual(second["energy_kwh"], 20)
        self.assertEqual(second["power_kw"], 3)
        self.assertEqual(second["status"], "Charging")

    def test_manual_completion_and_auto_next_plan(self):
        self.settings = {"mode": "Tonight"}
        self.update(active=True)
        completed = self.update(active=False, soc=80)
        self.assertEqual(completed["status"], "Completed")
        self.assertEqual(completed["energy_kwh"], 0)
        self.settings["mode"] = "Auto"
        next_plan = self.update(soc=80)
        self.assertEqual(next_plan["status"], "Scheduled")
        self.assertGreater(next_plan["start"], completed["start"])

    def test_overdue_intentions_keep_remaining_demand_without_moving_saved_date(self):
        for active, expected in ((False, "Delayed"), (True, "Paused")):
            self.settings = {"mode": "Tonight"}
            first = self.update(active=active)
            late = self.update(self.now + timedelta(days=1))
            self.assertEqual(late["status"], expected)
            self.assertEqual(late["start"], first["start"])
            self.assertTrue(late["deadline_missed"])
            self.assertGreater(late["energy_kwh"], 0)
            self.assertGreater(late["forecast_start"], (self.now + timedelta(days=1)).isoformat())

    def test_window_shortfall_and_missing_soc(self):
        self.settings = {"mode": "Tonight", "start_time": "23:00:00", "ready_time": "23:30:00"}
        result = self.update()
        self.assertFalse(result["can_finish"])
        self.assertGreater(result["unserved_energy_kwh"], 0)
        self.assertEqual(self.update(soc=None)["status"], "Awaiting SoC")
        self.assertIn("plan", self.settings)

    def test_driving_rate_excludes_charge_gains_and_deduplicates_samples(self):
        rows = [(self.now + timedelta(hours=i*12), value)
                for i, value in enumerate((80, 70, 60, 50, 80, 70, 60, 50, 40))]
        expected = 70 * 0.6 / 4
        self.assertAlmostEqual(planning.driving_energy(rows + rows, 60), expected)
        self.assertIsNone(planning.driving_energy(rows[:3], 60))
        self.settings = {"mode": "Auto"}
        self.assertEqual(self.update(rows=rows)["driving_source"], "SoC history")

    def test_dst_and_overnight_windows_use_elapsed_utc_hours(self):
        day = datetime(2026, 10, 3).date()
        start, end = planning.window(day, {"start_time": "18:00:00", "ready_time": "07:00:00"}, self.ev, TZ)
        self.assertEqual((end-start).total_seconds()/3600, 12)
        self.assertEqual(end.astimezone(TZ).hour, 7)

    def test_zero_driving_and_zero_charge_target(self):
        self.settings = {"mode": "Auto", "daily_kwh": 0}
        self.assertEqual(self.update()["status"], "No charging needed")
        self.settings = {"mode": "Auto"}
        self.assertEqual(self.update(target=0)["status"], "No charging needed")


    def test_unplanned_charge_consumes_the_planned_session_and_moves_its_start(self):
        self.settings = {"mode": "Auto"}
        original = self.update(soc=70)
        active = self.update(soc=70, active=True)
        self.assertLess(active["start"], original["start"])
        self.assertEqual(active["start"], self.now.isoformat())
        complete = self.update(soc=80, active=True)
        self.assertEqual(complete["status"], "Completed")
        self.assertEqual(complete["energy_kwh"], 0)
        same = self.update(soc=80, active=True)
        self.assertEqual(same["start"], complete["start"])
        self.assertEqual(same["status"], "Completed")


    def test_delayed_start_rolls_forward_and_survives_restart(self):
        self.settings = {"mode": "Tonight"}
        first = self.update(self.now + timedelta(hours=9))
        expected = self.now + timedelta(hours=9, minutes=30)
        self.assertEqual(first["status"], "Delayed")
        self.assertEqual(first["forecast_start"], expected.isoformat())
        saved_start = self.settings["plan"]["start"]
        self.settings = json.loads(json.dumps(self.settings))
        later = self.update(self.now + timedelta(hours=9, minutes=20))
        self.assertEqual(later["forecast_start"], (expected + timedelta(minutes=20)).isoformat())
        self.assertEqual(self.settings["plan"]["start"], saved_start)

    def test_partial_charge_keeps_only_the_soc_based_remaining_energy(self):
        self.settings = {"mode": "Tonight", "daily_kwh": 0}
        start = self.now + timedelta(hours=9)
        first = self.update(start, soc=35, active=True, power=7)
        self.assertEqual(first["energy_kwh"], 30)
        paused = self.update(start + timedelta(hours=3), soc=65)
        self.assertEqual(paused["energy_kwh"], 10)
        self.assertEqual(paused["status"], "Paused")
        late = self.update(start + timedelta(days=1), soc=65)
        self.assertEqual(late["energy_kwh"], 10)
        self.assertEqual(late["status"], "Paused")
        self.assertTrue(late["deadline_missed"])
        resumed = self.update(start + timedelta(days=1, hours=1), soc=65, active=True, power=3)
        self.assertEqual(resumed["energy_kwh"], 10)
        self.assertEqual(resumed["status"], "Charging")
        self.assertEqual(resumed["forecast_start"], (start + timedelta(days=1, hours=1)).isoformat())

    def test_manual_option_counts_down_at_local_midnight_without_mutating_date(self):
        self.settings = {"mode": "In 2 nights"}
        self.update()
        saved = json.dumps(self.settings, sort_keys=True)
        self.assertEqual(planning.displayed_mode(self.settings, self.now, lambda at: at.astimezone(TZ)), "In 2 nights")
        next_midnight = datetime(2026, 11, 28, tzinfo=TZ).astimezone(UTC)
        self.assertEqual(planning.displayed_mode(self.settings, next_midnight, lambda at: at.astimezone(TZ)), "Tomorrow night")
        self.assertEqual(planning.displayed_mode(self.settings, next_midnight + timedelta(days=1), lambda at: at.astimezone(TZ)), "Tonight")
        self.assertEqual(json.dumps(self.settings, sort_keys=True), saved)
        for mode in ("Auto", "Off", "Skip"):
            self.settings["mode"] = mode
            self.assertEqual(planning.displayed_mode(self.settings, next_midnight, lambda at: at.astimezone(TZ)), mode)


    def test_delayed_short_window_keeps_the_entire_remaining_obligation(self):
        self.settings = {"mode": "Tonight", "start_time": "18:00:00", "ready_time": "18:30:00"}
        result = self.update(self.now + timedelta(hours=9))
        self.assertEqual(result["status"], "Delayed")
        hours = (datetime.fromisoformat(result["forecast_ready_by"]) - datetime.fromisoformat(result["forecast_start"])).total_seconds()/3600
        self.assertGreaterEqual(hours * result["power_kw"] + 1e-6, result["energy_kwh"])
        self.assertFalse(result["can_finish"])


class CustomScheduleTests(unittest.TestCase):
    setUp = PlanningTests.setUp
    update = PlanningTests.update
    def test_custom_waits_for_explicit_date_and_keeps_mode_label(self):
        self.settings = {"mode": "Custom date/time"}
        self.assertEqual(self.update()["status"], "Choose custom date/time")
        self.assertNotIn("plan", self.settings)
        self.assertEqual(planning.displayed_mode(self.settings, self.now, lambda at: at.astimezone(TZ)), "Custom date/time")

    def test_arbitrary_local_start_persists_across_midnight_and_restart(self):
        start = datetime(2026, 12, 15, 14, 35, tzinfo=TZ)
        self.settings = {"mode": "Custom date/time", "custom_start": start.isoformat(), "ready_time": "18:00:00"}
        first = self.update()
        self.assertEqual(datetime.fromisoformat(first["start"]), start)
        self.assertEqual(datetime.fromisoformat(first["ready_by"]).astimezone(TZ).hour, 18)
        self.settings = json.loads(json.dumps(self.settings))
        later = self.update(self.now + timedelta(days=1))
        self.assertEqual(later["start"], first["start"])
        self.assertEqual(planning.displayed_mode(self.settings, self.now + timedelta(days=1), lambda at: at.astimezone(TZ)), "Custom date/time")

    def test_custom_delayed_partial_and_completion_use_existing_semantics(self):
        self.settings = {"mode": "Custom date/time", "custom_start": self.now.isoformat()}
        delayed = self.update(self.now + timedelta(minutes=1))
        self.assertEqual(delayed["status"], "Delayed")
        self.assertEqual(datetime.fromisoformat(delayed["forecast_start"]), self.now + timedelta(minutes=31))
        active = self.update(self.now + timedelta(hours=1), soc=50, active=True)
        self.assertEqual(active["status"], "Charging")
        paused = self.update(self.now + timedelta(hours=2), soc=70)
        self.assertEqual(paused["status"], "Paused")
        self.assertAlmostEqual(paused["energy_kwh"], 60 * 0.1 / 0.9, places=2)
        complete = self.update(self.now + timedelta(hours=3), soc=80)
        self.assertEqual(complete["status"], "Completed")
        self.assertEqual(complete["energy_kwh"], 0)

    def test_timezone_offset_and_naive_input(self):
        start = datetime(2027, 4, 4, 2, 30, tzinfo=TZ, fold=1)
        self.settings = {"mode": "Custom date/time", "custom_start": start.isoformat()}
        result = self.update()
        self.assertEqual(datetime.fromisoformat(result["start"]), start.astimezone(UTC))
        self.settings = {"mode": "Custom date/time", "custom_start": "2027-04-04T02:30:00"}
        with self.assertRaisesRegex(ValueError, "timezone"):
            self.update()

    def test_ready_time_during_repeated_dst_hour_is_still_after_start(self):
        start = datetime(2027, 4, 4, 2, 30, tzinfo=TZ, fold=1)
        actual, deadline = planning.custom_window(start.isoformat(), {"ready_time": "02:45:00"}, TZ)
        self.assertEqual(actual, start.astimezone(UTC))
        self.assertEqual(deadline - actual, timedelta(minutes=15))
