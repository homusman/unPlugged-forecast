# Family EV charging

A simple shared page lets a driver say **at least 60% by 7 am**, keep a rough charging day for advance preparation, and see whether the car is plugged in and charging. The minimum is a requirement, not a stop percentage: HAEO may charge higher when useful, up to the car's charge limit. No car charge-limit setting is automatically raised.

## Install the page

Update unPlugged Forecast and restart Home Assistant. Reload the frontend. On a new dashboard page, add **Family EV Charging** from the card picker. The integration loads the bundled card automatically; no extra resource installation is required. Choose the car's **Charge schedule** entity in the visual editor. Other card inputs are optional overrides and can be connected later.

```yaml
type: custom:unplugged-charge-card
schedule_entity: select.unplugged_forecast_tesla_charge_schedule
```

Use your actual entity ID. Choose a finish date/time, required percentage and rough charging day, then **Save charging plan**. Times use Home Assistant's configured time zone, even when the phone is elsewhere. Updates are confirmed by Home Assistant; simultaneous edits by another family member require reloading the latest plan. Rough options include Tonight, Tomorrow night, later nights, Auto, Custom date/time and Skip. Auto keeps the existing driving-estimate planning logic; it does not independently optimise tariffs.

## New GUI entities

Each configured EV exposes **Required charge**, **Finish charging by**, and **Charging preference** (Automatic / Charge now / Paused), alongside the existing schedule, custom start and diagnostics. The atomic `unplugged_forecast.set_charge_request` action targets the Charge schedule select; ordinary entities remain usable in native dashboards and automations.

Read-only HAEO bridge sensors are **Required SoC forecast**, **Maximum SoC forecast**, and **Charging availability forecast**. The maximum follows the configured car charge-limit input, falling back to the EV's configured maximum. The old combined Load forecast remains available. **Household forecast without EV** excludes EV charging sessions to prevent double counting when the car is modelled separately.

## Connect to HAEO

This workflow uses HAEO's native **EV** element. It does not place a second economic optimiser inside unPlugged. With HAEO Homusman v0.7.9 or newer:

| HAEO input | Entity / value |
| --- | --- |
| Household Load forecast | Household forecast without EV |
| EV current SoC | Actual vehicle SoC |
| EV minimum charge level | Required SoC forecast |
| EV maximum charge level | Maximum SoC forecast |
| EV maximum charge rate | Charging availability forecast |
| EV plugged in | Actual plugged-in binary sensor |
| EV maximum discharge rate | 0 (no vehicle-to-grid) |
| EV capacity and charging efficiency | Actual vehicle/charger values |

Map the EV to the same house/grid topology as the stationary batteries. The minimum increases at the deadline, while the rough start controls future charging availability. The actual plug sensor constrains the present. Future availability is an assumption: HAEO can prepare home energy before the driver plugs in, but cannot make an unplugged car charge. Optional trip-calendar modelling remains available in HAEO.

HAEO's SoC constraints use the existing model's penalty handling. A plan can be physically impossible; inspect shortfall/status rather than assuming the minimum is guaranteed. Existing stationary-battery acceptance settings can also delay a revised EV plan; the controller reports when the new request has not yet been evaluated.

## Connect controls later

Update HAEO Dispatch to v0.2.17 or newer. Add an **EV charging** instance through Add integration → HAEO Dispatch Controller. This is independent of the existing stationary-battery controller. Save incomplete bindings now and edit them later using Configure. New EV controllers are **off** by default.

Required before enabling:

- unPlugged **Charge schedule** select, HAEO's **EV charge power** output (positive charging by default), plugged-in binary sensor and actual SoC sensor.
- Charger limit number in A, W or kW; configure phases, voltage, minimum current and maximum physical power/current.
- Either a charging start/stop switch, or separate start and stop buttons plus a charging-state binary sensor.

Optional inputs are the car's maximum charge percentage and measured EVSE power. If no maximum input is connected, the configured fallback ceiling (default 80%) applies. Bind the same car limit in unPlugged and Dispatch. The controller never invents a missing sensor or arbitrary service call; it calls only the configured number, switch or buttons. Binding a charger already used by another EV controller is rejected.

Check the mappings and signs, then explicitly enable **EV charging enabled**, also available on the card. Saving a plan alone never enables actuation. Editing bindings disables an enabled EV controller; check and re-enable it afterward. Enabled intent survives a normal restart; a new installation remains off.

Automatic follows fresh HAEO EV power, rounded down to supported limits. Limits must be confirmed before charging starts. Stale/invalid inputs cause a best-effort stop and a visible reason. **Charge now** requests the configured maximum until the minimum is reached, then returns to HAEO's decision; **Pause** requests a stop while preserving the plan. The optional **deadline protection** setting may override HAEO with bounded maximum charging when the minimum is at risk, including an overdue request. It is a simple best-effort safeguard, not tariff optimisation, and can be disabled. The controller stops at the car ceiling even if the requested minimum is higher.

## Recovery and limitations

To stop charging, select **Pause**, then disable **EV charging enabled**. Verify measured charging power/status. If Home Assistant or the vehicle API is unavailable, stop through the vehicle/charger app or its independent physical control. Software cannot guarantee a stop when the actuator is unreachable.

Planning and controller settings are stored locally by Home Assistant. No credentials are exported or embedded in the card. Tests use simulated entities and an isolated browser; installation and physical charger validation remain operator steps. A ready-by time is not a guarantee when the car is unplugged, stale, offline, already capped below the minimum, or insufficient charging time remains.
