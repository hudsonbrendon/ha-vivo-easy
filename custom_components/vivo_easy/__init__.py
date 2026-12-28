"""Integração Vivo Easy para Home Assistant."""

from __future__ import annotations

from aiohttp import DummyCookieJar
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import VivoEasyApiClient
from .const import CONF_DEVICE_ID, CONF_MSISDN, CONF_PASSWORD_HASH, DOMAIN
from .coordinator import VivoEasyConfigEntry, VivoEasyCoordinator, moved_issue_id

PLATFORMS = [Platform.BINARY_SENSOR, Platform.CALENDAR, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: VivoEasyConfigEntry) -> bool:
    """Configura uma linha."""
    client = VivoEasyApiClient(
        entry.data[CONF_MSISDN],
        entry.data[CONF_PASSWORD_HASH],
        # O app não usa cookies.
        async_create_clientsession(hass, cookie_jar=DummyCookieJar()),
        entry.data[CONF_DEVICE_ID],
    )
    coordinator = VivoEasyCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: VivoEasyConfigEntry) -> bool:
    """Descarrega a linha."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: VivoEasyConfigEntry) -> None:
    """Apaga o aviso de Reparos da linha removida."""
    ir.async_delete_issue(hass, DOMAIN, moved_issue_id(entry))
