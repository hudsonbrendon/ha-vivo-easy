"""Calendário de vencimentos: renovação, assinatura, bônus e cupons."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import VivoEasyConfigEntry
from .dados import assinatura, creditos, cupons, data_br, plano, renovacao
from .entity import VivoEasyEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: VivoEasyConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Cria o calendário."""
    async_add_entities([VivoEasyCalendar(entry.runtime_data, "vencimentos")])


class VivoEasyCalendar(VivoEasyEntity, CalendarEntity):
    """Um evento de dia inteiro por vencimento."""

    _attr_translation_key = "vencimentos"

    def _eventos(self) -> list[CalendarEvent]:
        data = self.coordinator.data
        dados = assinatura(data)
        cancelamento = (
            dados.get("scheduledCancellationData") or {}
            if dados.get("hasScheduledCancellation")
            else {}
        )
        itens: list[tuple[date | None, str]] = [
            (renovacao(data), "Vivo Easy: renovação dos benefícios"),
            (
                data_br(dados.get("subscriptionExpirationDate")),
                f"Vivo Easy: fim da assinatura {plano(data).get('title') or ''}",
            ),
            (data_br(cancelamento.get("scheduleDate")), "Vivo Easy: cancelamento"),
            *(
                (
                    data_br(c.get("expirationDate")),
                    f"Vence bônus: {c.get('name') or ''}",
                )
                for c in creditos(data)
            ),
            *(
                (data_br(c.get("expiredOn")), f"Vence cupom: {c.get('name') or ''}")
                for c in cupons(data)
            ),
        ]
        return sorted(
            (
                CalendarEvent(dia, dia + timedelta(days=1), titulo.strip())
                for dia, titulo in itens
                if dia
            ),
            key=lambda e: e.start,
        )

    @property
    def event(self) -> CalendarEvent | None:
        """Vencimento de hoje ou o próximo."""
        hoje = dt_util.now().date()
        return next((e for e in self._eventos() if e.end > hoje), None)

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        """Vencimentos no intervalo."""
        return [
            e
            for e in self._eventos()
            if e.end_datetime_local > start_date and e.start_datetime_local < end_date
        ]
