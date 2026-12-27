"""Coordinator do Vivo Easy: um ciclo de leituras, uma por vez."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    CODE_MOVED,
    VivoEasyApiAuthenticationError,
    VivoEasyApiClient,
    VivoEasyApiError,
)
from .const import CATALOG_INTERVAL, DOMAIN, LOGGER, SCAN_INTERVAL

type VivoEasyConfigEntry = ConfigEntry[VivoEasyCoordinator]


class VivoEasyCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """`data` guarda as respostas cruas; leitura complementar que falhou fica None."""

    config_entry: VivoEasyConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: VivoEasyConfigEntry, client: VivoEasyApiClient
    ) -> None:
        """Inicializa o coordinator."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.client = client
        self._catalog: Any = None
        self._catalog_at: datetime | None = None

    async def _async_update_data(self) -> dict[str, Any]:
        """Lê a conta; com a sessão expirada, entra de novo uma única vez."""
        try:
            if not self.client.logged_in:
                return await self._login_and_read()
            try:
                return await self._read()
            except VivoEasyApiAuthenticationError:
                return await self._login_and_read()
        except VivoEasyApiAuthenticationError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except VivoEasyApiError as err:
            if err.code == CODE_MOVED:
                self._warn_moved()
            raise UpdateFailed(str(err)) from err

    async def _login_and_read(self) -> dict[str, Any]:
        await self.client.async_login(auto=True)
        if self.client.must_migrate:
            self._warn_moved()
        else:
            ir.async_delete_issue(self.hass, DOMAIN, self._issue_id)
        return await self._read()

    @property
    def _issue_id(self) -> str:
        return f"app_vivo_{self.config_entry.entry_id}"

    def _warn_moved(self) -> None:
        """A Vivo está levando esta conta para o app Vivo (o login daqui vai parar)."""
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            self._issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="app_vivo",
        )

    async def _read(self) -> dict[str, Any]:
        get = self.client.async_get
        # Mesma ordem do app: o perfil diz se a linha é Lite ("npv") ou empresa.
        perfil = await get("clients")
        lite = bool((perfil.get("plan") or {}).get("npv"))
        data: dict[str, Any] = {
            "perfil": perfil,
            "painel": await get(f"clients/dashboard{'/v2' if lite else ''}"),
        }
        hoje = dt_util.now().date()
        empresa = "/b2b" if perfil.get("legalEntity") else ""
        caminhos = {
            "assinatura": f"primes/current/status/v3{empresa}",
            "linha": f"clients/{self.client.msisdn}/status/v2",
            # O app manda o mês sem zero à esquerda aqui.
            "extrato": f"extracts/internet/period/{hoje.year}-{hoje.month}",
            "compras": (
                f"purchase-history/{hoje.year}/{hoje.month}/{'v3' if lite else 'v2'}"
            ),
            "notificacoes": f"notifications/q?startingAt={hoje.isoformat()}",
            "indicacao": "mgm/client/v2",
        }
        if perfil.get("isSdk"):
            caminhos["pagamento"] = "sdk/payment-method"
        if not lite:
            # O app não oferece estes dois na linha Lite.
            caminhos["limite"] = "purchase-limit"
            caminhos["renovacoes"] = "renewals"
        for chave, caminho in caminhos.items():
            data[chave] = await self._optional(chave, caminho)

        agora = dt_util.utcnow()
        if self._catalog_at is None or agora - self._catalog_at > CATALOG_INTERVAL:
            self._catalog = await self._optional(
                "catalogo", f"catalogs/clients/addons/internet/v2{empresa}"
            )
            self._catalog_at = agora if self._catalog is not None else None
        data["catalogo"] = self._catalog
        return data

    async def _optional(self, chave: str, caminho: str) -> Any:
        try:
            return await self.client.async_get(caminho)
        except VivoEasyApiError as err:
            LOGGER.debug("Leitura '%s' indisponível: %s", chave, err)
            return None
