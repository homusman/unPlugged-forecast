# unPlugged Forecast v0.2.15 — delay overdue and partial charging sessions

Unstarted sessions now keep a rolling future forecast start instead of forecasting charging immediately once their scheduled time passes. The delay is 30 minutes, or one forecast interval if longer. Until measured EVSE power is detected, the current forecast interval contains no planned charging from that delayed session.

Interrupted charging retains the same intention with its remaining energy calculated from current SoC and the charge target. A 30 kWh requirement reduced by 20 kWh of AC charging retains roughly 10 kWh, subject to the existing efficiency assumption and actual SoC reporting. The remaining session rolls forward while inactive and resumes immediately at measured power when charging restarts.

There is no automatic expiry for overdue demand. It stays pending until the charge target is reached or the operator cancels/replaces the intention.

Passing the original ready-by deadline no longer removes demand from the forecast. Status is Delayed or Paused; the original date and deadline remain diagnostic attributes. The effective forecast window extends so the remaining obligation is retained. Only reaching the target completes the plan; Off, Skip or an explicit new plan remain operator overrides.

Manual day selections now count down at local midnight: In 2 nights becomes Tomorrow night, then Tonight. This updates the displayed option without changing the saved calendar date. Next planned charge shows the current forecasted start, including delay; start and ready_by attributes retain the original intention. Auto, Off and Skip labels stay unchanged. After a manual session completes, the countdown label remains (normally Tonight) with status Completed and no new session. Auto stays Auto and selects another charging night after charging stops.

Update through HACS and restart Core. Existing overdue/partial intentions are picked up automatically; no configuration changes or manual replanning are required. Reminder deduplication is preserved. Rollback: reinstall v0.2.14 and restart Core.
