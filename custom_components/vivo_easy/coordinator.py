"""Coordinator do Vivo Easy: um ciclo de leituras, uma por vez."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryError,
    HomeAssistantError,
)
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
from sqlalchemy.exc import SQLAlchemyError

from .api import (
    CODE_MOVED,
    VivoEasyApiAuthenticationError,
    VivoEasyApiBlockedError,
    VivoEasyApiClient,
    VivoEasyApiCommunicationError,
    VivoEasyApiError,
)
from .const import CATALOG_INTERVAL, DOMAIN, LOGGER, MESES_ANTERIORES, SCAN_INTERVAL
from .estatisticas import async_importar

type VivoEasyConfigEntry = ConfigEntry[VivoEasyCoordinator]


def moved_issue_id(entry: VivoEasyConfigEntry) -> str:
    """Id do aviso "a Vivo quer levar sua linha para o app Vivo"."""
    return f"app_vivo_{entry.entry_id}"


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
        self._historico: dict[str, dict[str, Any]] = {}
        self._historico_at: datetime | None = None
        self._refused: str | None = None
        self._timeouts = 0

    async def _async_update_data(self) -> dict[str, Any]:
        """Lê a conta; com a sessão expirada, entra de novo uma única vez."""
        if self._refused:
            # Só a reautenticação (que recria o coordinator) tenta outra senha.
            raise ConfigEntryAuthFailed(self._refused)
        self._timeouts = 0
        try:
            if not self.client.logged_in:
                return await self._login_and_read()
            try:
                return await self._read()
            except VivoEasyApiAuthenticationError:
                return await self._login_and_read()
        except VivoEasyApiAuthenticationError as err:
            self._refused = str(err)
            raise ConfigEntryAuthFailed(str(err)) from err
        except VivoEasyApiBlockedError as err:
            if err.code == CODE_MOVED:
                self._warn_moved()
            raise ConfigEntryError(str(err)) from err
        except VivoEasyApiError as err:
            raise UpdateFailed(str(err)) from err

    async def _login_and_read(self) -> dict[str, Any]:
        await self.client.async_login(auto=True)
        if self.client.must_migrate:
            self._warn_moved()
        else:
            ir.async_delete_issue(self.hass, DOMAIN, moved_issue_id(self.config_entry))
        return await self._read()

    def _warn_moved(self) -> None:
        """A Vivo está levando esta conta para o app Vivo (o login daqui vai parar)."""
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            moved_issue_id(self.config_entry),
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="app_vivo",
        )

    async def _read(self) -> dict[str, Any]:
        # Mesma ordem do app: o perfil diz se a linha é Lite ("npv") ou empresa.
        perfil = await self._required("clients")
        lite = bool((perfil.get("plan") or {}).get("npv"))
        data: dict[str, Any] = {
            "perfil": perfil,
            "painel": await self._required(f"clients/dashboard{'/v2' if lite else ''}"),
        }
        hoje = dt_util.now().date()
        empresa = "/b2b" if perfil.get("legalEntity") else ""
        caminhos = {
            "assinatura": f"primes/current/status/{'v3' + empresa if lite else 'v2'}",
            "linha": f"clients/{self.client.msisdn}/status/v2",
            **self._caminhos_do_mes(hoje.year, hoje.month, lite=lite),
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
        if data["assinatura"] and not lite:
            # Na v2 estas marcas ficam dentro do plano.
            plano = data["assinatura"].get("plan") or {}
            data["assinatura"] |= {
                "hasRenewalError": plano.get("hasRenewalError"),
                "hasScheduledCancellation": plano.get("isScheduledCancellation"),
            }

        agora = dt_util.utcnow()
        if self._catalog_at is None or agora - self._catalog_at > CATALOG_INTERVAL:
            novo = await self._optional(
                "catalogo", f"catalogs/clients/addons/internet/v2{empresa}"
            )
            if novo is not None:
                self._catalog, self._catalog_at = novo, agora
        data["catalogo"] = self._catalog
        await self._read_historico(hoje, lite=lite)
        data["historico"] = self._historico
        try:
            await async_importar(self.hass, self.client.msisdn[-4:], data)
        except (HomeAssistantError, SQLAlchemyError) as err:
            # O histórico é um extra: banco fora do ar não derruba os sensores.
            LOGGER.warning("Não deu para guardar o histórico: %s", err)
        return data

    @staticmethod
    def _caminhos_do_mes(ano: int, mes: int, *, lite: bool) -> dict[str, str]:
        return {
            # O app manda o mês sem zero à esquerda aqui.
            "extrato": f"extracts/internet/period/{ano}-{mes}",
            "compras": f"purchase-history/{ano}/{mes}/{'v3' if lite else 'v2'}",
        }

    async def _read_historico(self, hoje: date, *, lite: bool) -> None:
        """Relê os meses fechados a cada 12 h e na virada do mês.

        O que falhar fica com a leitura anterior e não derruba o ciclo.
        """
        meses = {}
        for atras in range(MESES_ANTERIORES, 0, -1):
            ano, mes = divmod(hoje.year * 12 + hoje.month - 1 - atras, 12)
            meses[f"{ano}-{mes + 1:02}"] = self._caminhos_do_mes(
                ano, mes + 1, lite=lite
            )
        agora = dt_util.utcnow()
        vencido = (
            list(self._historico) != list(meses)
            or self._historico_at is None
            or agora - self._historico_at > CATALOG_INTERVAL
        )
        if vencido:
            self._historico_at = agora
        self._historico = {
            mes: self._historico.get(mes) or dict.fromkeys(caminhos)
            for mes, caminhos in meses.items()
        }
        ultimo = self._historico[max(meses)]
        try:
            for mes, caminhos in meses.items():
                lidos = self._historico[mes]
                for nome, caminho in caminhos.items():
                    # O mês passado entra na média diária: se faltou, insiste.
                    if vencido or (lidos is ultimo and lidos[nome] is None):
                        lidos[nome] = await self._optional(nome, caminho) or lidos[nome]
        except VivoEasyApiCommunicationError:
            self._historico_at = None

    async def _required(self, caminho: str) -> dict[str, Any]:
        resposta = await self.client.async_get(caminho)
        if not isinstance(resposta, dict):
            msg = "o Vivo Easy respondeu vazio"
            raise VivoEasyApiError(msg)
        return resposta

    async def _optional(self, chave: str, caminho: str) -> dict[str, Any] | None:
        # ponytail: 401 aqui não refaz o login (só `clients` faz, no próximo ciclo);
        # uma rota proibida para a linha faria um login a cada 30 min.
        try:
            resposta = await self.client.async_get(caminho)
        except VivoEasyApiError as err:
            LOGGER.debug("Leitura '%s' indisponível: %s", chave, err)
            if isinstance(err, VivoEasyApiCommunicationError):
                self._timeouts += 1
                if self._timeouts > 1:  # caiu a rede: não espera as outras
                    raise
            return None
        return resposta if isinstance(resposta, dict) else None
