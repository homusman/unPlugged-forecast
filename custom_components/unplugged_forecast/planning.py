"""Persistent EV charging intentions; pure calculations in local calendar time."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone, time
import math

RELATIVE_MODES = ["Tonight", "Tomorrow night", *[f"In {day} nights" for day in range(2, 8)]]
MODES = ["Off", "Auto", *RELATIVE_MODES, "Custom date/time", "Skip"]
UTC = timezone.utc


def driving_energy(rows, capacity):
    """Estimate daily discharge energy from at least three days of SoC history."""
    rows = sorted({at: value for at, value in rows if 0 <= value <= 100}.items())
    if len(rows) < 8:
        return None
    days = (rows[-1][0] - rows[0][0]).total_seconds() / 86400
    if days < 3:
        return None
    loss = sum(max(0.0, before - after) for (_, before), (_, after) in zip(rows, rows[1:]))
    return min(float(capacity), loss * capacity / 100 / days)


def window(day, settings, ev, tz):
    """Resolve an evening date and local times to a UTC charging window."""
    start_time = settings.get("start_time", f"{int(ev['start_hour']):02}:00:00")
    ready_time = settings.get("ready_time", "07:00:00")
    start = datetime.combine(day, datetime.strptime(start_time, "%H:%M:%S").time(), tzinfo=tz)
    end = datetime.combine(day, datetime.strptime(ready_time, "%H:%M:%S").time(), tzinfo=tz)
    if end <= start:
        end += timedelta(days=1)
    return start.astimezone(UTC), end.astimezone(UTC)


def custom_window(value, settings, tz):
    """Keep an absolute custom start and apply the next local ready-by time."""
    start = datetime.fromisoformat(value)
    if start.tzinfo is None or start.utcoffset() is None:
        raise ValueError("Custom charging start must include a timezone")
    local = start.astimezone(tz)
    end = datetime.combine(local.date(), time.fromisoformat(settings.get("ready_time", "07:00:00")), tzinfo=tz)
    if end.astimezone(UTC) <= start.astimezone(UTC):
        repeated = end.replace(fold=1)
        if repeated.astimezone(UTC) > start.astimezone(UTC):
            end = repeated
        else:
            end += timedelta(days=1)
    return start.astimezone(UTC), end.astimezone(UTC)


def update_plan(settings, ev, now, soc, target, active, measured_power, rows, localize, delay_minutes=30):
    """Update a JSON-compatible intention in place and return its forecast diagnostics."""
    mode = settings.get("mode", "Off")
    local = localize(now)
    learned = driving_energy(rows, float(ev["capacity_kwh"]))
    daily = learned if learned is not None else float(settings.get("daily_kwh", 8))
    result = {"mode": mode, "daily_driving_kwh": round(daily, 3),
              "driving_source": "SoC history" if learned is not None else "configured fallback",
              "start": None, "ready_by": None, "energy_kwh": 0.0}
    if mode in ("Off", "Skip"):
        return {**result, "status": "Off" if mode == "Off" else "Skipped"}
    if soc is None:
        return {**result, "status": "Awaiting SoC"}
    capacity = float(ev["capacity_kwh"])
    record = settings.get("plan")
    requested_finish = datetime.fromisoformat(settings["finish_by"]) if settings.get("finish_by") else None
    if record and requested_finish:
        record["ready_by"] = requested_finish.isoformat()
        if record.get("status") == "Completed" and now < requested_finish and soc < target - 0.1:
            record["status"] = "Scheduled"
    if record and (active or record.get("observed") or now >= datetime.fromisoformat(record["start"])) and soc >= target - 0.1:
        record["status"] = "Completed"
    if record and record.get("status") == "Completed" and mode == "Auto" and not active and not (requested_finish and now < requested_finish):
        settings["last_completed"] = record["start"]
        if requested_finish and now >= requested_finish:
            settings.pop("finish_by", None)
            requested_finish = None
        settings.pop("plan", None)
        record = None
    if record is None:
        if mode == "Custom date/time" and not settings.get("custom_start"):
            return {**result, "status": "Choose custom date/time"}
        if mode == "Auto":
            reserve = min(float(ev["min_soc"]), max(0.0, target - 1))
            usable = max(0, (soc - reserve) * capacity / 100)
            if target <= 0 or (daily <= 0 and usable > 0):
                return {**result, "status": "No charging needed"}
            days = max(0, min(30, math.floor(usable / daily) - 1)) if daily > 0 else 0
            if soc >= target - 0.1 and days == 0:
                days = 1
        elif mode != "Custom date/time":
            days = RELATIVE_MODES.index(mode)
        if mode == "Custom date/time":
            start, end = custom_window(settings["custom_start"], settings, local.tzinfo)
        else:
            start, end = window(local.date() + timedelta(days=days), settings, ev, local.tzinfo)
        if requested_finish:
            if mode == "Auto" and start >= requested_finish and now < requested_finish:
                start = now
            end = requested_finish
        record = {"start": start.isoformat(), "ready_by": end.isoformat(), "status": "Scheduled"}
        settings["plan"] = record
    start, end = datetime.fromisoformat(record["start"]), datetime.fromisoformat(record["ready_by"])
    if mode == "Auto" and not active and not record.get("observed") and start > now:
        reserve = min(float(ev["min_soc"]), max(0.0, target - 1))
        if (soc - reserve) * capacity / 100 < daily and localize(start).date() > local.date():
            start, end = window(local.date(), settings, ev, local.tzinfo)
            end = requested_finish or end
            record.update(start=start.isoformat(), ready_by=end.isoformat(), status="Scheduled",
                          reason="Brought forward because current SoC risks the driving reserve")
            record.pop("notified", None)
    if active and not record.get("observed"):
        record["original_start"] = record["start"]
        start = now
        ready = datetime.combine(local.date(), time.fromisoformat(settings.get("ready_time", "07:00:00")), tzinfo=local.tzinfo)
        if ready <= local:
            ready += timedelta(days=1)
        end = requested_finish or ready.astimezone(UTC)
        record.update(start=start.isoformat(), ready_by=end.isoformat(), observed=True)
    if active:
        record["observed"] = True
    if record.get("status") == "Completed" and active and soc < target - 0.1:
        record["status"] = "Charging"
    if record.get("status") != "Completed":
        if active:
            record["status"] = "Charging"
        elif now >= start:
            record["status"] = "Paused" if record.get("observed") else "Delayed"
        else:
            record["status"] = "Scheduled"
    projected_soc = max(0.0, soc - daily * max(0, (start - now).total_seconds()) / 86400 / capacity * 100)
    power = measured_power if active else float(ev["charge_power_kw"])
    energy = max(0, target - (soc if active else projected_soc)) / 100 * capacity / 0.9
    if record["status"] == "Completed":
        energy = 0.0
    forecast_start = max(start, now)
    if record["status"] in ("Delayed", "Paused"):
        forecast_start = now + timedelta(minutes=delay_minutes)
    forecast_end = end + max(timedelta(0), forecast_start - start)
    if record["status"] in ("Delayed", "Paused") and power > 0:
        forecast_end = max(forecast_end, forecast_start + timedelta(hours=energy / power))
    available = max(0, (end - max(start, now)).total_seconds()) / 3600
    result.update(forecast_start=forecast_start.isoformat(), forecast_ready_by=forecast_end.isoformat(),
                  deadline_missed=now >= end and energy > 0,
                  delay_minutes=delay_minutes if record["status"] in ("Delayed", "Paused") else 0,
                  status=record["status"], start=record["start"], ready_by=record["ready_by"],
                  energy_kwh=round(energy, 3), projected_soc=round(projected_soc, 2), target_soc=target,
                  power_kw=power, can_finish=power * available + 0.01 >= energy,
                  expected_end=(forecast_start + timedelta(hours=energy / power)).isoformat() if power > 0 else None,
                  unserved_energy_kwh=round(max(0, energy - power * available), 3))
    return result


def displayed_mode(settings, now, localize):
    """Count a manual choice down without changing its persisted calendar date."""
    mode = settings.get("mode", "Off")
    record = settings.get("plan")
    if mode in ("Off", "Auto", "Skip", "Custom date/time") or not record:
        return mode
    days = (localize(datetime.fromisoformat(record["start"])).date() - localize(now).date()).days
    return RELATIVE_MODES[max(0, min(len(RELATIVE_MODES) - 1, days))]
