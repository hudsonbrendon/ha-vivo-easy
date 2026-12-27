"""Contrato com o app: login, sessão, hashcash e formatos."""

from __future__ import annotations

from datetime import date
import hashlib

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import pytest

from custom_components.vivo_easy.api import (
    VivoEasyApiAuthenticationError,
    VivoEasyApiBlockedError,
    VivoEasyApiClient,
    VivoEasyApiCommunicationError,
    VivoEasyApiError,
    generate_hash,
    normalize_msisdn,
    solve_hashcash,
)
from custom_components.vivo_easy.dados import data_br

from .conftest import MSISDN, PASSWORD, Gateway


@pytest.fixture
def client(hass: HomeAssistant, gateway: Gateway) -> VivoEasyApiClient:
    return VivoEasyApiClient(
        MSISDN,
        generate_hash(PASSWORD),
        async_get_clientsession(hass),
        "0123456789abcdef",
    )


async def test_login_como_o_app(gateway: Gateway, client: VivoEasyApiClient) -> None:
    await client.async_login()
    _, caminho, corpo, headers = gateway.chamadas[0]
    assert caminho == "authenticate?isAutoLogin=false"
    assert corpo == {
        "msisdn": MSISDN,
        "password": generate_hash(PASSWORD),
        "deviceId": hashlib.sha1(b"0123456789abcdef").hexdigest().upper(),
        "deviceToken": "NO_VALUE",
    }
    assert "authorization" not in headers
    assert headers["x-app-version"] == "4.3.12"

    # O gateway simulado só responde ao token da última resposta.
    await client.async_get("clients")
    await client.async_get("clients/dashboard/v2")
    # base64("uid:t2")
    assert gateway.chamadas[-1][3]["authorization"] == "Bearer dWlkOnQy"


async def test_hashcash_no_corpo_do_erro(
    gateway: Gateway, client: VivoEasyApiClient
) -> None:
    await client.async_login()
    gateway.desafio["mgm/client/v2"] = "2:desafio"
    assert (await client.async_get("mgm/client/v2"))["code"] == "FULANO123"
    resposta = gateway.chamadas[-1][3]["x-hashcash"]
    assert resposta.startswith("2:desafio:")
    assert hashlib.sha256(resposta.encode()).hexdigest().startswith("00")


@pytest.mark.parametrize(
    ("resposta", "erro", "code"),
    [
        (
            (403, {"code": "INVALID_PASSWORD"}),
            VivoEasyApiAuthenticationError,
            "INVALID_PASSWORD",
        ),
        ((401, {"message": "x"}), VivoEasyApiAuthenticationError, None),
        ((403, {"message": "key"}), VivoEasyApiBlockedError, None),
        ((400, {"message": "?"}), VivoEasyApiAuthenticationError, None),
        ((429, {}), VivoEasyApiError, None),
        ((422, {"code": "GENERIC_ERRORS"}), VivoEasyApiError, "GENERIC_ERRORS"),
        (
            (401, {"code": "SYSTEM_MAINTENANCE"}),
            VivoEasyApiCommunicationError,
            "SYSTEM_MAINTENANCE",
        ),
        (
            (422, {"code": "AUDIENCE_BLOCKED"}),
            VivoEasyApiBlockedError,
            "AUDIENCE_BLOCKED",
        ),
        ((500, {}), VivoEasyApiError, None),
    ],
)
async def test_erros_de_login(
    gateway: Gateway,
    client: VivoEasyApiClient,
    resposta: tuple,
    erro: type[VivoEasyApiError],
    code: str | None,
) -> None:
    gateway.login = resposta
    with pytest.raises(VivoEasyApiError) as exc:
        await client.async_login()
    assert type(exc.value) is erro
    assert exc.value.code == code


def test_formatos() -> None:
    assert normalize_msisdn("+55 (31) 99999-9999") == MSISDN
    assert normalize_msisdn("55999999999") == "55999999999"  # DDD 55
    assert normalize_msisdn("3199999999") is None
    # Valor de referência: hashlib do OpenSSL com os parâmetros do app.
    assert len(generate_hash("abc123")) == 128
    with pytest.raises(VivoEasyApiError):
        solve_hashcash("9:difícil")
    with pytest.raises(VivoEasyApiError):
        solve_hashcash("sem número")
    esperado = date(2027, 1, 5)
    for texto in ("05/01/2027", "2027-01-05", "2027-01-05T03:00:00.000Z"):
        assert data_br(texto) == esperado
    for texto in (None, "", "em breve", "31/02/2027"):
        assert data_br(texto) is None
