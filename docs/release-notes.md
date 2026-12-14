# unPlugged Forecast — custom charging date/time

Adds **Custom date/time** to each EV’s **Charge schedule** dropdown and a **Custom charging start** date/time control on the same device. Choose any calendar date and time; the value persists as an absolute timezone-aware instant and does not count down or shift at midnight.

Set the date/time and select Custom in either order. Without a chosen date the plan reports **Choose custom date/time** rather than inventing a session. Editing the date changes the active intention only in Custom mode. The existing **Ready by** time selects the next local deadline after the custom start; **Charging starts** does not override it.

Custom sessions retain existing rolling delay, partial-charge remaining-energy and completion behaviour. Completion stays Completed until explicitly replanned or switched to Auto. Existing modes and the household baseline safeguards are retained. No charging commands are sent.

Update through Marketplace/HACS and restart Core, then open the unPlugged device to find the new date/time control. Tests cover persistence, timezone offsets, midnight, explicit activation, delayed/partial/completed sessions and HA entity registration.
