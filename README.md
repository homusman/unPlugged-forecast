# unPlugged Forecast

**v0.2.2 experimental** — Home Assistant / HACS integration for **EV-cleaned historical household load + SoC-informed EV session prediction**, with a forecast suitable for [HAEO](https://github.com/hass-energy/haeo).

This is a **forecaster**, not an EV charger controller. It does not command chargers or batteries.

## Install

In HACS → Custom repositories, add `https://github.com/homusman/unPlugged-forecast` as **Integration**. Download, restart Home Assistant and add **unPlugged Forecast** from **Settings → Devices & services**.

The setup asks for:

- **Whole-house power**: live total demand, including all EV charging (W or kW).
- **EV charging power**: live *total* EV charging demand (W or kW).
- **Historical days**: N-day mean of hourly demand after subtracting EV power (default 7, range 1–30).
- **Forecast horizon**: default 48 hours.
- **Forecast resolution**: default 30 minutes (15/30/60 available).
- **Live correction decay**: default 30 minutes (0 disables). Deviations of the current non-EV load from the historical baseline are added to the near-term projection with an exponential decay, instead of persisting for 48 hours.
- **Sensor unavailable grace period**: default 10 minutes (0–120, 0 disables). The last valid house power, EV power, EV SoC and optional away reading is used during brief source outages. After expiry, existing missing-input handling applies. No reading ever extends its own grace period.

Then open the integration's **Configure** (Options) and choose **Add an EV** for each car. Each EV includes:

| EV setting | Purpose |
| --- | --- |
| Name | Distinguishes cars |
| Typical min SoC | Near/below this SoC, charging is highly likely |
| Typical max SoC | At/above this SoC, forecast no charging |
| Usable battery capacity (kWh) | Convert SoC deficit to energy |
| Actual EV SoC sensor | Read current vehicle SoC |
| Assumed charger power (kW) | Determine duration of a predicted future session |
| Assumed next charging hour | **Timing assumption**, defaults to 18:00 local |
| Probability curve exponent | Defaults to 2: more likely at low SoC |
| Optional away status | Binary sensor ON or device tracker `not_home`; modestly raises charge likelihood for away EVs |

**After adding an EV**, the integration reloads, retrieves history again and produces updated forecasts.

## Sensors

- **Load forecast** — e.g. `sensor.unplugged_forecast_load_forecast`; kW. The `forecast` attribute contains timestamped `{"time": "...", "value": 1.23}` points accepted by HAEO. The state is the live whole-house load.
- **Live non-EV baseload** — current whole-house power minus measured EV charger power.
- **Live EV charging load** — current combined EV charging power.
- **Forecast status** — history coverage, missing/stale input indicators and errors.

The forecast sensor includes an `input_health` attribute, keyed by source entity ID, reporting `stale`, `expired`, or `missing`, age in seconds, and grace duration. A stale reading is never represented as a fresh SoC history sample. Restarting the integration clears the cache; a missing reading at startup cannot be invented.

The forecast sensor also includes `ev_predictions` (per-EV current SoC, probability, AC energy to target, expected AC energy and assumed session start), as well as `matched_history_hours`.
## v0.2.2 — resilient live sensor inputs

This version adds a configurable grace period for temporary sensor outages, last-good-value hold with a firm expiry, and the `input_health` forecast attribute for troubleshooting. Default grace is 10 minutes. Once it expires, missing inputs follow the existing fallback behaviour. The forecast does not invent missing values after startup.

## v0.2.1 forecast stability fix

This release addresses unstable HAEO load input and repeated re-optimizations seen when measured household and EV charging loads were stable.

- Timestamps are aligned to fixed UTC 15/30/60-minute boundaries instead of resetting the series origin with each new HA event.
- Every `forecast` point describes **average demand over a complete period**, including the first period. We no longer put a live instantaneous reading into the first point and a historical/EV interval average into the second.
- The forecast declares `interpolation_mode: previous` so HAEO holds each interval's value instead of drawing linear ramps between interval means.
- In-progress EV charging is represented at measured EV power in the current period, even if the charge began midway through it; future periods use the finite session energy estimate.
- Sensor events are suppressed if the live household power and all interval predictions change by less than **0.1 kW** without a status/timestamp change. Larger changes, including charge start/stop, still trigger prompt updates. Fixed boundaries still roll as time progresses.
- The sensor's numeric **state remains the actual live whole-house demand** for display. HAEO consumes the `forecast` attribute as the optimized load input.

The first bucket is a future-demand estimate, not an accounting reconstruction of energy consumed before the current time. Keep the original household power sensor for examining instantaneous demand.

Tests: `python -m unittest discover -s tests -v`. Because these are pure-python timing tests, they don't require HA. Validate in an installed Home Assistant before unattended dispatch.

## v0.2 implemented (initial heuristics)

- **Session learning:** recorder raw EV charging-power transitions are grouped into sessions (up to at least 14 days of history). Candidate start slots use observed hour and weekday, weighted toward matching weekdays; the configured start hour remains a prior.
- **EV identification:** compare per-EV SoC increases during observed sessions. An ongoing charge is attributed to an EV with SoC increase >=0.5%; otherwise explicitly label the lowest-relative-SoC fallback **unconfirmed**.
- **Missed sessions:** past candidate starts are excluded after a 45-minute grace period and the expected-event probability is redistributed across future candidates (including later evenings). It **does not** multiply the full energy demand by every candidate.
- **Unexpected charging:** measured EV power always overrides the SoC probability for an active session, including when SoC is above the configured typical maximum. When energy to normal target is exhausted, use a provisional one-hour estimate rather than pretend charging stops instantly.
- **Away state:** optional binary sensor (`on`) or device tracker (`not_home`); raises probability by 25% if away. Without an ETA this does not predict the precise return time.
- **Diagnostics:** the forecast sensor now includes each EV's session candidates, identification method, SoC gains, away state and historical session count.
- **Short-term live household feedback:** unexpected non-EV power is blended into the future baseline as `live_residual * exp(-minutes_ahead / decay_minutes)`; EV charging is modelled separately from measured charging power and SoC.
- **Regression tests:** `python -m unittest discover -s tests -v` tests the pure learning helpers.

### Still planned

- Confident charger-to-vehicle identification (per-EV charging power / plugged-in sensors); active SoC rise is observational and may be delayed.
- Proper expected **daily EV driving energy / future SoC** estimation over multi-day horizons. v0.2 distributes the current-SoC-derived expected **next** charge over possible starts, not a complete recurrent driving/charging simulation.
- Better learned arrival-time and day-of-week probability models, calibrated from non-events as well as sessions; the current weights are a heuristic, **not statistically calibrated probabilities**.
- Live charger target SoC, per-EV charge efficiency and confirmed charging stop prediction.
- Sophisticated weekday/weekend baseload and short-term residual corrections.
- Better household load detection & forecast. Based on historic data, start to observe big ticket loads and their expected energy useage (if trends are observable), e.g. heat pump is well recogniseable, or dryer, etc. many loads wont be recogniseable though.

## Baseline and SoC forecast algorithm

```text
Historical baseline hour-of-day =
    mean over the last N days of max(0, whole-house power - EV charger power)

P(charge | SoC) =
    clamp((typical_max_soc - soc) / (typical_max_soc - typical_min_soc), 0, 1) ^ gamma

EV full AC demand in kWh =
    usable_capacity_kWh * max(0, max_soc - current_soc) / 100 / 0.90

Expected EV power profile =
    P(charge | SoC) × charger_power_kW,
    during one finite charging session beginning at assumed start hour.

Total forecast = cleaned baseline + sum of all predicted EV sessions
```

If charging power is already detected (>=0.25 kW), v0.2 replaces the future event probability with a **confirmed active session**, starting immediately and with duration estimated from remaining SoC and measured charge power.

**Important timing assumption:** A live SoC sensor cannot tell us *when the user will decide to plug in*. The initial heuristic uses a configured start hour as a **prior**. Once sufficient recorder history exists, candidate start times are also learned from charging sessions; future candidate weights sum to at most one expected event per EV. Explicit plug-in/ETA telemetry remains a future enhancement.

**Multiple EVs:** One combined EV charger-power sensor still cannot definitively identify a charging EV. v0.2 uses rising SoC in recent history where possible. If no EV shows a convincing rise yet, it falls back to the lowest relative SoC and explicitly marks identification as unconfirmed. Per-EV charger/plug signals remain preferable.

**History limitation:** Baseline history requires matching *hourly recorder statistics* for **both** the household power and EV charging power sensors. Missing EV statistics are **not** interpreted as zero, so the forecaster will instead temporarily fall back to current non-EV baseload for missing historical hours. You can check coverage in the Forecast status sensor. Set up both statistics-producing power sensors and retain enough recorder history.

The forecast is republished every 5 minutes, its historical baseline/session model is refreshed hourly, and live household load, EV charger power, EV SoC or away state changes trigger a forecast update after ~20 seconds (debounced). This can trigger HAEO to reoptimize.

## How live load is used

The **current** state of the Load forecast sensor is measured whole-house power, including actual EV charging. The series in its `forecast` attribute uses fixed, UTC-aligned period means of EV-free historical load plus predicted/active EV charging, including for the very first point.

**Live non-EV correction:** at each update, the integration computes
`residual = (current_house_power - current_ev_power) - historical_nonEV_baseline_now`.
This residual is added to the **future non-EV** load forecast with exponential decay (configurable 0–240 minutes, default 30). Thus a 2 kW unexpected oven or appliance load modifies the first few forecast periods without being assumed to run all night. Set the decay to **0** to use the pure historical average for future non-EV loads.

**Live EV charging:** whenever measured EV charging is detected, active power and current SoC replace the speculative EV session with a confirmed near-term forecast. When the session ends, the charging profile disappears. The *measured* charger power and *predicted* charger power are **never added together** for the same current session.

**Limitations:** The sensor state is measured consumption; all forecast points are future-period estimates. Forecast points are spaced by the configured interval; HAEO interpolates its own optimization periods. Short bursts and stale sensors can make this prediction inaccurate. The historical baseline excludes EV charging only where both power sensors have matching Recorder statistics.

## Feed it to HAEO

Configure HAEO's **Load** element with the **unPlugged Forecast → Load forecast** sensor, replacing the static 1 kW load or HAFO feed. Do **not** additionally include the raw whole-house load sensor or a separate EV charge-power load, because EV charging is already included in this forecast.

HAEO's load forecasts use time/value pairs in kW:
[HAEO forecasts and sensors](https://github.com/hass-energy/haeo/blob/main/docs/user-guide/forecasts-and-sensors.md).

## Commissioning checks

1. Confirm whole-house load is positive and EV charger power is positive when charging.
2. Verify `Live non-EV baseload` is not negative and compare the two source power sensors.
3. Check at least 24 matched hours of historical household **and** EV statistics; preferably N × 24.
4. Open the forecast sensor attributes: check `forecast`, `ev_predictions`, session timing and total expected AC energy.
5. Confirm HAEO replans after a known charging-power or EV SoC change.
6. Avoid using speculative EV forecasts alone to guarantee energy for an important trip. This is an expected-value model, not a hard reserve.

## Planned v0.3+

- Separate plug-in/charging-power sensors for every EV; distinguish unplanned charging from predicted future sessions.
- Calibrated charging-event and non-event probabilities with proper driving-energy replenishment over long horizons.
- Weekday/weekend cleaned baseload profiles; short-term residual correction.
- Probability/scenario selection, confidence bands, calibrated probability models and explicit home-battery reserve policy.
- Tests for missing data, daylight-saving transitions and HAEO interpolation.

**No control commands** are issued by unPlugged Forecast.


## Daily energy diagnostics

**Daily baseline energy** is a diagnostic sensor in kWh: the sum of the 24 learned
hourly non-EV baseline powers. It is unavailable until all 24 hours have history,
and excludes predicted EV charging and live correction. This is a typical 24-hour
profile, not a meter reading or a battery energy requirement.

The **Load forecast** attributes include `forecast_interval_minutes` and
`daily_forecast_energy`, keyed by local date. Each date reports `energy_kwh` and
`coverage_hours`, integrating the remaining combined load forecast (including EVs
and live correction). Today and the final date usually cover partial days. Daylight
saving changes use actual elapsed hours. The terminal boundary adds no extra energy.

The interval settings now use explicitly labeled string choices so the saved
numeric setting appears selected when reopening the form. Saving keeps the stored
interval numeric; forecasts and configured intervals are otherwise unchanged.



## History startup recovery

History loading retries after startup failures or empty matched statistics, first
after one minute, then with backoff to at most one retry per 15 minutes. Normal
successful refreshes remain hourly. Empty/error responses preserve an existing
learned profile and sessions. Retries stop when the integration unloads.

The Load forecast sensor's `history_diagnostics` attribute reports the latest
attempt/success, household and EV statistic-hour counts, overlapping hours returned,
last error and next retry. Zero matched hours requires hourly mean power statistics
for **both** configured power inputs at matching times; a visible Recorder history
trace alone does not establish that these statistics exist. Missing input entities
or units are reported explicitly. Forecast status includes the pending history
error while live-input forecasting remains available.


## Inertia-based live load correction

Open Configure → Forecast settings → **Live-load correction mode → Inertia**.
Existing installations retain their previous correction mode until changed;
legacy decay=0 remains Historical baseline only. New setups default to Inertia.
The legacy decay constant is ignored in Inertia mode and may remain zero.

Inertia learns the difference between measured household power **minus measured
EV charging power** and the learned baseline at the current local hour. A
fast smoother (one quarter of the selected learning time constant) feeds a slow
smoother. This rejects brief spikes without a hard on/off persistence threshold.
The integration accounts for elapsed time, not the number of sensor updates,
and never applies a new sample retroactively to the previous interval.

Defaults:

| Parameter | Default | Meaning |
| --- | --- | --- |
| Learning time constant | 20 minutes | Slow stage; fast stage is 5 minutes |
| Forecast adjustment window | 3 hours | Full learned offset for 2 hours, then a 1-hour taper to zero |
| Correction deadband | 0.1 kW | Subtract the first 100 W of smoothed deviation in either direction |
| Maximum correction | 3 kW | Bound the applied upward or downward adjustment |

With a sustained 1 kW baseline underestimate, default corrections are roughly
+0.42 kW after 20 minutes, +0.72 kW after 40 minutes and +0.83 kW after an hour.
A 1.5 kW, three-minute pulse produces less than 0.06 kW peak correction in the
regression scenario. These are examples, not guarantees for every load pattern.

The future correction is an interval mean, tapers out within its selected window,
and does not alter the rest of the historical daily shape. Predicted EV sessions
remain separate. Negative corrected household forecasts are clamped to zero.
The sensor's main state remains measured total household power.

Inertia publishes on significant forecast changes using the existing 100 W
notification threshold, with a one-minute learning timer. Learning pauses when
house/EV readings are served from the unavailable-input grace cache or the current
baseline hour is unknown. Gaps longer than five minutes reset the estimate.
Restart/reload starts a fresh learning period; the offset is not persisted.

The Load forecast sensor's `live_correction` attribute reports the mode, current
fresh residual, smoothed bias, applied correction, learning status and projection
window. It supplements the daily energy and input-health diagnostics.

This changes the forecast supplied to HAEO. HAEO's configured acceptance gate
still decides when a new schedule replaces the accepted plan; a forecast update
does not guarantee an immediate battery command change.

## Live EV charge limits and measured charging power

In Configure → Edit EV, select the optional **Charge limit entity (%)** from the Tesla integration (a sensor or number entity). Its 0–100% value overrides Typical maximum SoC for current/upcoming session energy and charging probability. It can be above or below the configured maximum. No commands are sent to the vehicle.

Remaining battery energy is `max(0, target SoC - current SoC) / 100 × usable capacity`. The forecast converts this to AC energy using the existing 90% charging efficiency assumption. Before charging starts it uses configured assumed charging power; once detected it uses measured total EVSE charging power, recalculating duration whenever that measurement changes. Source events are debounced for 20 seconds. Active rate and target changes bypass the household forecast's 100 W notification deadband.

A valid live limit already reached means no further predicted charging energy, rather than the one-hour provisional estimate used when the target is unknown. An unavailable/invalid limit uses the last valid reading for the configured input grace period, then falls back to Typical maximum SoC. Recovery is automatic, and the independent household forecast remains available.

EV diagnostics include `target_soc`, `target_source`, `charge_limit_entity`, `charge_power_kw`, `charge_power_source` and `estimated_remaining_hours`. The power input is the existing EV charging power entity; with multiple EVs it is still an aggregate measurement attributed using the existing session-identification logic.

Leave the optional entity empty to retain configured-target behavior. Clearing it in Edit EV removes the mapping. Reinstall v0.2.12 and restart Core to roll back.

## Persistent next-charge planning (v0.2.14)

Planning is **off by default**. After updating and restarting Core, open the
unPlugged Forecast device. Each configured EV now has:

| Entity | Purpose |
| --- | --- |
| Charge schedule | Off / Auto / Tonight / Tomorrow night / In 2–7 nights / Custom date/time / Skip |
| Charging starts | Local start time for relative schedules; defaults to the EV's configured start hour |
| Custom charging start | Absolute date and time used by Custom date/time mode |
| Ready by | Local deadline; defaults to 07:00 |
| Daily driving fallback | Default 8 kWh/day until enough SoC history exists |
| Charge reminders | Opt-in Home Assistant persistent notifications |
| Replan charge | Explicitly discard the retained intention and calculate a new one |
| Next planned charge | Resolved timestamp, independent of the relative selector label |
| Planned charge energy | Estimated AC energy needed at the future session |
| Charge plan status | Scheduled, Charging, Completed, Missed, Incomplete, or Window too short |
| Estimated daily driving energy | Learned estimate or configured fallback, with source metadata |

Start by setting the window and fallback, then select **Auto** or a specific night.
A relative choice is resolved to a concrete date once and persists across restart.
The displayed choice counts down at local midnight: In 2 nights → Tomorrow night
→ Tonight. The saved intention date does not change. Next planned charge shows
the current forecasted start, which can be later while a session is delayed or paused.
Press Replan charge or choose a mode again to resolve a new intention. Changing window times preserves the retained evening date.
Off preserves the existing probabilistic forecasting. Skip omits future EV
charging forecasts. Both still account for measured charging when it happens.

Auto uses negative SoC changes from up to 14 days of history, excluding charging
gains, to estimate daily battery consumption. It needs at least eight distinct
readings spanning three days; otherwise it uses the fallback. This includes
standby losses and may include SoC estimation noise; it is not a trip planner.
It chooses a night before the configured minimum SoC reserve is expected to be
used up. The selected date stays fixed; a near-term reserve risk can bring it
forward. It does not keep postponing the date as forecasts change.

A committed session has probability one and replaces that EV's probabilistic
session forecast. Its energy includes expected consumption before the session,
the current live charge target (or configured maximum), usable capacity and
the existing 90% charging-efficiency assumption. Its planned power is the
configured charging power, limited to the selected window. A shortfall is
reported rather than implying that a full charge fits an insufficient window.
Forecasts beyond the configured horizon only affect HAEO when they enter that
horizon.

Actual charging takes precedence: current SoC and measured EVSE power determine
remaining energy and duration, and an unplanned session consumes the existing
intention instead of adding a second future session. Auto chooses another night
after a completed charge stops. Manual completed plans stay completed. Unstarted sessions become Delayed and
interrupted sessions become Paused; neither clears the remaining obligation.
Until measured charging resumes, their forecast start rolls forward by 30 minutes
(or one forecast interval if longer), keeping charging outside the current interval.
Current SoC determines remaining energy, and the forecast window extends as needed
even beyond the original ready-by deadline. The original intention date/deadline
remain visible as attributes, with deadline_missed indicating lateness. No manual
replanning is needed to retain delayed or partial demand.

Enable Charge reminders for one Home Assistant notification two hours before
the scheduled start and another if the window is missed/incomplete. These are
not phone push notifications. You can use the exposed sensors in your own
mobile-notification automations. Notification deduplication and intentions
survive restart; this small private storage is separate from Recorder.

unPlugged forecasts and reminds only. It never sets Tesla charge limits,
commands an EVSE, or guarantees that an unplugged or separately restricted
vehicle will charge. You still need to plug in and allow charging. Turning
planning off restores the previous probabilistic model. For rollback, reinstall
v0.2.13 through HACS and restart Core.

Overdue demand has no automatic expiry. Reaching the target completes it; Off,
Skip, or a new intention cancels/replaces it. A completed manual intention keeps
its countdown label (normally Tonight) with status Completed and creates no new
session. Auto remains Auto and selects the next night after charging stops.

## Zero baseline diagnostics

Load forecast attributes now include `hourly_baseline_profile` (24 local hours, learned kW and contributing sample counts), `power_balance` (live household/EV consistency and fallback source), and the count of excluded inconsistent historical hours in `history_diagnostics`. Household power must include EV demand. Samples where EV power exceeds household by more than 250 W are not learned as zero. Live inconsistencies pause inertia learning and temporarily use a recent coherent non-EV load, otherwise the historical baseline or an explicitly uncertain household fallback. Genuine zero samples remain valid; no artificial load floor is added.


## Custom charging date and time

Each EV’s **Charge schedule** dropdown includes **Custom date/time**. Set the **Custom charging start** date/time control on the same device, then select this mode (either order works). The picker uses Home Assistant’s local display time and stores an absolute timezone-aware instant. Selecting Custom without a value shows **Choose custom date/time** and creates no assumed session.

**Ready by** defines the next occurrence of that local time after the custom start. The usual **Charging starts** time only applies to relative/Auto scheduling; it does not move a custom start. Editing the custom date while Custom is selected replaces that intention. Editing it while another mode is selected only prepares the value for later.

The custom intention survives restart and midnight, keeps its Custom dropdown label, and uses the existing overdue-delay and interrupted-charge remaining-energy rules. A completed custom session remains Completed until you choose/replan a new session or select Auto. This is forecast planning only; it never commands the EVSE.

## Family EV charging

A bundled family dashboard supports minimum charge, finish-by time and optional separately enabled HAEO charger control. Inputs can be connected later. See [setup, architecture and recovery](docs/family-charging.md).

