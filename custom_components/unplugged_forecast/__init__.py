"""unPlugged Forecast integration."""
from __future__ import annotations
from pathlib import Path
import hashlib
import asyncio
from homeassistant.components.frontend import add_extra_js_url, DOMAIN as FRONTEND_DOMAIN
from homeassistant.components.http import StaticPathConfig
from homeassistant.setup import async_when_setup
from .const import DOMAIN

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.const import Platform

from .coordinator import ForecastCoordinator

PLATFORMS = [Platform.SENSOR, Platform.SELECT, Platform.TIME, Platform.DATETIME, Platform.NUMBER, Platform.SWITCH, Platform.BUTTON]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    await async_register_card(hass)
    coordinator = ForecastCoordinator(hass, entry)
    entry.runtime_data = coordinator
    await coordinator.async_load_plans()
    await coordinator.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    result = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if result:
        await entry.runtime_data.async_stop()
    return result


async def async_register_card(hass):
    """Load the bundled card without requiring a separate dashboard resource entry."""
    if getattr(hass, "http", None) is None or hass.data.get(f"{DOMAIN}_card"):
        return
    lock = hass.data.setdefault(f"{DOMAIN}_card_lock", asyncio.Lock())
    async with lock:
        await _async_register_card_locked(hass)


async def _async_register_card_locked(hass):
    if hass.data.get(f"{DOMAIN}_card"):
        return
    directory = Path(__file__).parent / "www"
    def digest():
        result = hashlib.sha256()
        for file in sorted(directory.glob("*.js")):
            result.update(file.read_bytes())
        return result.hexdigest()[:12]
    version = await hass.async_add_executor_job(digest)
    url = f"/unplugged_forecast/{version}"
    await hass.http.async_register_static_paths([StaticPathConfig(url, str(directory), cache_headers=True)])
    async def register(hass, component):
        add_extra_js_url(hass, f"{url}/family-charge-card.js")
    async_when_setup(hass, FRONTEND_DOMAIN, register)
    hass.data[f"{DOMAIN}_card"] = True
