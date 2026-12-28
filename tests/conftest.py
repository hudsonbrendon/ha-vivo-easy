"""Gateway do Vivo Easy simulado na camada HTTP.

`fixtures/lite.json` tem a estrutura e os formatos de uma conta Lite real (27/12/2026),
com valores inventados. O que essa conta não tinha (bônus, cupom, apps) vem dos DTOs.
"""

from __future__ import annotations

import base64
from collections.abc import Generator
import json
import logging
from pathlib import Path
import re
from typing import Any

from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)

from custom_components.vivo_easy.api import BASE_URL, generate_hash
from custom_components.vivo_easy.const import (
    CONF_DEVICE_ID,
    CONF_MSISDN,
    CONF_PASSWORD_HASH,
    DOMAIN,
)

logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)

MSISDN = "31999999999"
PASSWORD = "abc123"
AGORA = "2026-12-27 15:00:00-03:00"
APARELHO = (
    "brand",
    "fingerPrint",
    "manufacturer",
    "model",
    "userAgent",
    "uuid",
    "wifiMacAddress",
)


class Gateway:
    """Responde como o servidor: exige o token da última resposta."""

    def __init__(self, mocker: AiohttpClientMocker) -> None:
        self.dados: dict[str, Any] = json.loads(
            (Path(__file__).parent / "fixtures/lite.json").read_text()
        )
        self.erros: dict[str, tuple[int, dict[str, Any]]] = {}
        self.login: tuple[int, dict[str, Any]] = (200, {"mustMigrateSoon": False})
        self.chamadas: list[tuple[str, str, Any, dict[str, str]]] = []
        self.desafio: dict[str, str] = {}
        self.rede = True
        self.lentos: set[str] = set()
        self.n = 0
        self.mocker = mocker
        for metodo in ("get", "post"):
            mocker.request(
                metodo, re.compile(re.escape(BASE_URL)), side_effect=self._responder
            )

    @property
    def token(self) -> str:
        return "Bearer " + base64.b64encode(f"uid:t{self.n}".encode()).decode()

    def caminhos(self) -> list[str]:
        return [c[1] for c in self.chamadas]

    async def _responder(
        self, method: str, url: Any, data: Any
    ) -> AiohttpClientMockResponse:
        caminho = str(url).removeprefix(f"{BASE_URL}/")
        headers = dict(self.mocker.mock_calls[-1][3] or {})
        self.chamadas.append((method, caminho, data, headers))
        if not self.rede or caminho in self.lentos:
            raise TimeoutError

        def resposta(status: int, corpo: Any, **extra: str) -> Any:
            return AiohttpClientMockResponse(
                method, url, status=status, json=corpo, headers=extra
            )

        if caminho in self.desafio and "x-hashcash" not in headers:
            return resposta(
                422,
                {"code": "HASHCASH_NOT_FOUND", "detail": self.desafio[caminho]},
            )
        if caminho.startswith("authenticate"):
            status, corpo = self.login
            if status >= 400:
                return resposta(status, corpo)
            if not {f"x-device-{h}" for h in APARELHO} <= headers.keys():
                return resposta(
                    401, None
                )  # como o servidor real: senha certa, 401 seco
        elif caminho in self.erros:
            return resposta(*self.erros[caminho])
        elif caminho != f"clients/{MSISDN}/status/v2" and (
            headers.get("authorization") != self.token
        ):
            return resposta(401, {"statusCode": 401, "message": "Credentials"})
        else:
            corpo = self.dados.get(caminho)
            if corpo is None:
                return resposta(404, {"message": "not found"})
        self.n += 1
        return resposta(200, corpo, **{"x-uid": "uid", "x-access-token": f"t{self.n}"})


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(
    recorder_mock: Any, enable_custom_integrations: None
) -> None:
    """Liga o recorder (antes do hass) e as integrações customizadas."""


@pytest.fixture
async def gateway(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, freezer: Any
) -> Gateway:
    await hass.config.async_set_time_zone("America/Sao_Paulo")
    hass.config.language = "pt-BR"
    freezer.move_to(AGORA)
    return Gateway(aioclient_mock)


@pytest.fixture
def entry(hass: HomeAssistant) -> Generator[MockConfigEntry]:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Vivo Easy (final 9999)",
        unique_id=MSISDN,
        data={
            CONF_MSISDN: MSISDN,
            CONF_PASSWORD_HASH: generate_hash(PASSWORD),
            CONF_DEVICE_ID: "0123456789abcdef",
        },
    )
    entry.add_to_hass(hass)
    return entry


async def carregar(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
