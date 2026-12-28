"""Config flow: cadastro, erros, reautenticação e troca de senha."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_PASSWORD
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.vivo_easy.api import generate_hash
from custom_components.vivo_easy.const import (
    CONF_DEVICE_ID,
    CONF_MSISDN,
    CONF_PASSWORD_HASH,
    DOMAIN,
)

from .conftest import MSISDN, PASSWORD, Gateway, carregar


async def enviar(
    hass: HomeAssistant, numero: str = "+55 (31) 99999-9999", senha: str = PASSWORD
) -> Any:
    fluxo = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert fluxo["type"] is FlowResultType.FORM
    return await hass.config_entries.flow.async_configure(
        fluxo["flow_id"], {CONF_MSISDN: numero, CONF_PASSWORD: senha}
    )


async def test_cadastro(hass: HomeAssistant, gateway: Gateway) -> None:
    fluxo = await enviar(hass)
    await hass.async_block_till_done()
    assert fluxo["type"] is FlowResultType.CREATE_ENTRY
    assert fluxo["title"] == "Vivo Easy (final 9999)"
    assert fluxo["result"].unique_id == MSISDN
    # A senha em si não é guardada.
    assert set(fluxo["data"]) == {CONF_MSISDN, CONF_PASSWORD_HASH, CONF_DEVICE_ID}
    assert fluxo["data"][CONF_PASSWORD_HASH] == generate_hash(PASSWORD)

    gateway.chamadas.clear()
    repetido = await enviar(hass, "31999999999")
    assert repetido["reason"] == "already_configured"
    assert gateway.chamadas == []


@pytest.mark.parametrize(
    ("resposta", "erro"),
    [
        ((401, {"code": "INVALID_PASSWORD"}), "invalid_auth"),
        ((422, {"code": "CUSTOMER_IS_BLACKLISTED_LOGIN"}), "login_refused"),
        ((422, {"code": "AUDIENCE_BLOCKED"}), "moved_to_vivo_app"),
        ((422, {"code": "SYSTEM_MAINTENANCE"}), "maintenance"),
        ((502, {}), "cannot_connect"),
        ((403, {"message": "Application key is not allowed"}), "unknown"),
    ],
)
async def test_erros(
    hass: HomeAssistant, gateway: Gateway, resposta: tuple, erro: str
) -> None:
    gateway.login = resposta
    assert (await enviar(hass))["errors"] == {"base": erro}


async def test_envio_preso_nao_trava_o_proximo(
    hass: HomeAssistant, gateway: Gateway
) -> None:
    gateway.rede = False
    preso = await enviar(hass)  # formulário com erro que ninguém fechou
    assert preso["errors"] == {"base": "cannot_connect"}
    gateway.rede = True
    assert (await enviar(hass))["type"] is FlowResultType.CREATE_ENTRY


async def test_dados_invalidos_nao_chamam_o_servidor(
    hass: HomeAssistant, gateway: Gateway
) -> None:
    assert (await enviar(hass, "123"))["errors"] == {CONF_MSISDN: "invalid_number"}
    assert (await enviar(hass, senha="1234567"))["errors"] == {
        CONF_PASSWORD: "password_length"
    }
    assert gateway.chamadas == []


async def test_linha_que_nao_e_easy(hass: HomeAssistant, gateway: Gateway) -> None:
    del gateway.dados[f"clients/{MSISDN}/status/v2"]
    gateway.erros[f"clients/{MSISDN}/status/v2"] = (404, {"code": "CUSTOMER_NOT_FOUND"})
    assert (await enviar(hass))["errors"] == {"base": "not_easy_line"}
    # Nenhuma tentativa de senha foi gasta.
    assert len(gateway.chamadas) == 1


@pytest.mark.parametrize("origem", ["reauth", "reconfigure"])
async def test_senha_nova(
    hass: HomeAssistant, gateway: Gateway, entry: MockConfigEntry, origem: str
) -> None:
    await carregar(hass, entry)
    fluxo = await getattr(entry, f"start_{origem}_flow")(hass)
    assert fluxo["type"] is FlowResultType.FORM
    fluxo = await hass.config_entries.flow.async_configure(
        fluxo["flow_id"], {CONF_PASSWORD: "curta"}
    )
    assert fluxo["errors"] == {CONF_PASSWORD: "password_length"}
    fluxo = await hass.config_entries.flow.async_configure(
        fluxo["flow_id"], {CONF_PASSWORD: "nova12"}
    )
    await hass.async_block_till_done()
    assert fluxo["reason"] == f"{origem}_successful"
    assert entry.data[CONF_PASSWORD_HASH] == generate_hash("nova12")
    assert entry.data[CONF_DEVICE_ID] == "0123456789abcdef"
