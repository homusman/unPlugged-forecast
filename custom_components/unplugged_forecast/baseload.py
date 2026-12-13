"""Reject physically inconsistent household/EV samples before learning zero load."""
import math

POWER_BALANCE_TOLERANCE_KW = 0.25

def non_ev_power(house_kw, ev_kw):
    """Return None when EV power cannot be a subset of total household power."""
    if not all(math.isfinite(v) for v in (house_kw, ev_kw)) or house_kw < 0:
        return None
    ev_kw = max(0.0, ev_kw)
    if ev_kw > house_kw + POWER_BALANCE_TOLERANCE_KW:
        return None
    return max(0.0, house_kw - ev_kw)
