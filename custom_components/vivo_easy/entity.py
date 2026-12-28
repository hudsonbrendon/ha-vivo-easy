"""Entidade base do Vivo Easy."""

from __future__ import annotations

from homeassistant.const import MATCH_ALL
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import VivoEasyCoordinator


class VivoEasyEntity(CoordinatorEntity[VivoEasyCoordinator]):
    """Dispositivo da linha; o número fica só nos identificadores internos."""

    _attr_has_entity_name = True
    # Compras, avisos e notificações têm dado pessoal: não vão para o histórico.
    _unrecorded_attributes = frozenset({MATCH_ALL})

    def __init__(self, coordinator: VivoEasyCoordinator, key: str) -> None:
        """`key` forma o unique_id."""
        super().__init__(coordinator)
        msisdn = coordinator.client.msisdn
        lite = (coordinator.data["perfil"].get("plan") or {}).get("npv")
        self._attr_unique_id = f"{msisdn}_{key}"
        self._attr_device_info = DeviceInfo(
            entry_type=DeviceEntryType.SERVICE,
            identifiers={(DOMAIN, msisdn)},
            manufacturer="Vivo",
            model="Vivo Easy Lite" if lite else "Vivo Easy",
            name="Vivo Easy",
        )
