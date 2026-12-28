"""Sensores binários do Vivo Easy."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import VivoEasyConfigEntry, VivoEasyCoordinator
from .dados import acaba_em, assinatura, data_br, vai_faltar
from .entity import VivoEasyEntity

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class VivoEasyBinaryDescription(BinarySensorEntityDescription):
    """Como ler um sensor binário."""

    valor: Callable[[dict[str, Any]], bool | None]
    atributos: Callable[[dict[str, Any]], dict[str, Any]] | None = None


def _status(data: dict[str, Any]) -> str | None:
    return (data["linha"] or {}).get("status") or data["perfil"].get("status")


def _linha_ativa(data: dict[str, Any]) -> bool | None:
    # Os demais são ativação pendente, cancelamento ou bloqueio. MIGRATED e UNKNOW
    # (sic) o próprio app trata como desconhecido.
    status = _status(data)
    if status in (None, "MIGRATED", "UNKNOW"):
        return None
    return status in {"ACTIVE", "ADHERED"}


def _problema(data: dict[str, Any]) -> bool | None:
    if data["perfil"].get("isRenewalError"):
        return True
    if data["assinatura"] is None:
        return None
    return bool(data["assinatura"].get("hasRenewalError"))


def _cancelamento(data: dict[str, Any]) -> dict[str, Any]:
    agendado = assinatura(data).get("scheduledCancellationData") or {}
    return {
        "data": data_br(agendado.get("scheduleDate")),
        "depois_vira": {"LINE": "linha cancelada", "PRE": "pré-pago"}.get(
            agendado.get("nextStage")
        ),
    }


SENSORES = (
    VivoEasyBinaryDescription(
        key="internet_vai_faltar",
        device_class=BinarySensorDeviceClass.PROBLEM,
        valor=lambda d: vai_faltar(d, dt_util.now().date()),
        atributos=lambda d: {"acaba_em": acaba_em(d, dt_util.now().date())},
    ),
    VivoEasyBinaryDescription(
        key="linha_ativa",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        valor=_linha_ativa,
        atributos=lambda d: {"status": _status(d)},
    ),
    VivoEasyBinaryDescription(
        key="problema_na_renovacao",
        device_class=BinarySensorDeviceClass.PROBLEM,
        valor=_problema,
    ),
    VivoEasyBinaryDescription(
        key="aguardando_renovacao",
        valor=lambda d: bool(d["perfil"].get("isAwaitingRenewal")),
    ),
    VivoEasyBinaryDescription(
        key="cancelamento_agendado",
        entity_category=EntityCategory.DIAGNOSTIC,
        valor=lambda d: (
            None
            if d["assinatura"] is None
            else bool(d["assinatura"].get("hasScheduledCancellation"))
        ),
        atributos=_cancelamento,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: VivoEasyConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Cria os sensores binários."""
    async_add_entities(VivoEasyBinarySensor(entry.runtime_data, d) for d in SENSORES)


class VivoEasyBinarySensor(VivoEasyEntity, BinarySensorEntity):
    """Sensor binário lido do coordinator."""

    entity_description: VivoEasyBinaryDescription

    def __init__(
        self, coordinator: VivoEasyCoordinator, description: VivoEasyBinaryDescription
    ) -> None:
        """Inicializa."""
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._attr_translation_key = description.key

    @property
    def is_on(self) -> bool | None:
        """Estado."""
        return self.entity_description.valor(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Atributos."""
        atributos = self.entity_description.atributos
        return atributos(self.coordinator.data) if atributos else None
