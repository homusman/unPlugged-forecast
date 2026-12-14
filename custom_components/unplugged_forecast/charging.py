"""Family charging intentions and read-only forecasts for HAEO's EV model."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import math
from .planning import MODES, RELATIVE_MODES, window

CONTROL_MODES = ["Automatic", "Charge now", "Paused"]
UTC = timezone.utc


def aware_time(value):
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("Choose a date and time with a timezone")
    return parsed.astimezone(UTC).replace(microsecond=0)


def prepare_request(settings, changes, ev, now, localize):
    """Validate a complete edit before mutating a saved intention."""
    allowed = {"minimum_soc", "finish_by", "mode", "custom_start", "control_mode"}
    if not changes or set(changes) - allowed:
        raise ValueError("Unsupported charging request")
    result = deepcopy(settings)
    edits = dict(changes)
    if "minimum_soc" in edits:
        value = float(edits["minimum_soc"])
        if not math.isfinite(value) or not 0 <= value <= 100:
            raise ValueError("Required charge must be between 0 and 100 percent")
        edits["minimum_soc"] = value
    if "mode" in edits and edits["mode"] not in MODES:
        raise ValueError("Choose a valid rough charging schedule")
    if "control_mode" in edits and edits["control_mode"] not in CONTROL_MODES:
        raise ValueError("Choose Automatic, Charge now or Paused")
    for key in ("finish_by", "custom_start"):
        if key in edits:
            at = aware_time(edits[key])
            if key == "finish_by" and at <= now:
                raise ValueError("Finish charging by must be in the future")
            edits[key] = at.isoformat()
    if "mode" in edits and "finish_by" not in edits:
        result.pop("finish_by", None)
    result.update(edits)
    result["request_updated_at"] = now.astimezone(UTC).isoformat()
    mode = result.get("mode", "Off")
    start = None
    if mode == "Custom date/time" and result.get("custom_start"):
        start = aware_time(result["custom_start"])
    elif mode in RELATIVE_MODES:
        local = localize(now)
        start, _ = window(local.date() + timedelta(days=RELATIVE_MODES.index(mode)), result, ev, local.tzinfo)
    if "finish_by" in edits and start is not None and start >= aware_time(result["finish_by"]):
        raise ValueError("Finish time must be after the planned charging start; choose an earlier start")
    if "mode" in edits or ("custom_start" in edits and mode == "Custom date/time"):
        result.pop("plan", None)
    elif result.get("plan"):
        if "finish_by" in edits:
            result["plan"]["ready_by"] = edits["finish_by"]
        if "minimum_soc" in edits:
            result["plan"].pop("status", None)
    return result


def charging_forecasts(now, horizon_hours, plan, settings, ev, maximum_soc, soc=None):
    """Export requirements and an availability ceiling, never a dispatch command."""
    end = now + timedelta(hours=horizon_hours)
    start = datetime.fromisoformat(plan["start"]) if plan.get("start") else None
    deadline = datetime.fromisoformat(plan["ready_by"]) if plan.get("ready_by") else None
    target = float(settings.get("minimum_soc", plan.get("target_soc", maximum_soc)))
    active = settings.get("mode", "Off") not in ("Off", "Skip") and start is not None and deadline is not None
    completed = plan.get("status") == "Completed" and deadline is not None and now >= deadline
    control = settings.get("control_mode", "Automatic")
    if control == "Charge now" and soc is not None and soc < target:
        start = now
    points = sorted({now, end, *[at for at in (start, deadline) if at is not None and now < at < end]})
    reserve = float(ev.get("min_soc", 0)) if active and not completed else 0.0
    required, available, maximum = [], [], []
    for at in points:
        minimum = max(reserve, target) if active and not completed and at >= deadline else reserve
        power = float(ev["charge_power_kw"]) if active and not completed and at >= start and control != "Paused" else 0.0
        required.append({"time": at.isoformat(), "value": minimum})
        available.append({"time": at.isoformat(), "value": power})
        maximum.append({"time": at.isoformat(), "value": float(maximum_soc)})
    return {"required_soc": required, "charging_window": available, "maximum_soc": maximum}
