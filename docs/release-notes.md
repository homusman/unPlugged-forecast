# Family EV charging

- Bundled **Family EV Charging** dashboard card, with visual editor, mobile layout, ready-by date/time, minimum required SoC, rough day/Auto/custom scheduling and confirmed atomic saves.
- Configurable inputs can be connected later. Planning works before a charger API is available; no physical charger writes occur in unPlugged.
- New minimum, deadline and preference GUI entities, plus separate required/maximum SoC and availability forecast sensors for HAEO's native EV element.
- Household-only forecast avoids double counting EV energy when using a native EV topology element.
- Preserves existing schedules and combined forecast. Exact future deadlines remain active after the minimum is reached, and can reopen if SoC falls before departure.

See [the complete setup and recovery guide](https://github.com/homusman/unPlugged-forecast/blob/main/docs/family-charging.md). Optional physical control is separately enabled in HAEO Dispatch v0.2.17; the optional EV maximum field is in HAEO Homusman v0.7.9. No production configuration is changed automatically.
