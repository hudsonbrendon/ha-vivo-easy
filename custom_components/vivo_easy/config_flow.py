"""Config flow do Vivo Easy: número da linha e senha do app."""

from __future__ import annotations

from collections.abc import Mapping
import secrets
from typing import Any

from homeassistant.config_entries import SOURCE_REAUTH, ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_PASSWORD
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
import voluptuous as vol

from .api import (
    CODE_MAINTENANCE,
    CODE_MOVED,
    CODE_NOT_EASY,
    VivoEasyApiAuthenticationError,
    VivoEasyApiClient,
    VivoEasyApiCommunicationError,
    VivoEasyApiError,
    generate_hash,
    normalize_msisdn,
)
from .const import CONF_DEVICE_ID, CONF_MSISDN, CONF_PASSWORD_HASH, DOMAIN

PASSWORD_LENGTH = 6  # a tela de login do app só aceita 6 caracteres

NUMBER = TextSelector(TextSelectorConfig(type=TextSelectorType.TEL))
PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))

ERRORS = {
    CODE_MAINTENANCE: "maintenance",
    CODE_MOVED: "moved_to_vivo_app",
    CODE_NOT_EASY: "not_easy_line",
    "INVALID_PASSWORD": "invalid_auth",
}


class VivoEasyConfigFlow(ConfigFlow, domain=DOMAIN):
    """Fluxo de configuração, reautenticação e troca de senha."""

    VERSION = 1

    def __init__(self) -> None:
        """Guarda o texto do servidor para mostrar no erro."""
        self._detail = ""

    async def _login(self, data: dict[str, Any], password: str) -> dict[str, str]:
        """Testa número e senha; devolve os erros e põe o hash da senha em `data`."""
        if len(password) != PASSWORD_LENGTH:
            return {CONF_PASSWORD: "password_length"}
        data[CONF_PASSWORD_HASH] = generate_hash(password)
        client = VivoEasyApiClient(
            data[CONF_MSISDN],
            data[CONF_PASSWORD_HASH],
            async_get_clientsession(self.hass),
            data[CONF_DEVICE_ID],
        )
        try:
            try:
                # Como no app: confere se a linha é Easy antes de gastar uma senha.
                await client.async_get(f"clients/{client.msisdn}/status/v2")
            except VivoEasyApiError as err:
                if err.code in ERRORS:
                    raise
            await client.async_login()
        except VivoEasyApiError as err:
            self._detail = str(err)
            if error := ERRORS.get(err.code or ""):
                return {"base": error}
            if isinstance(err, VivoEasyApiCommunicationError) or err.status >= 500:
                return {"base": "cannot_connect"}
            if isinstance(err, VivoEasyApiAuthenticationError):
                return {"base": "login_refused"}
            return {"base": "unknown"}
        return {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pede número e senha."""
        errors: dict[str, str] = {}
        if user_input is not None:
            msisdn = normalize_msisdn(user_input[CONF_MSISDN])
            if msisdn is None:
                errors[CONF_MSISDN] = "invalid_number"
            else:
                # Um envio que ficou preso (conexão caiu) não pode travar o próximo.
                await self.async_set_unique_id(msisdn, raise_on_progress=False)
                self._abort_if_unique_id_configured()
                data = {
                    CONF_MSISDN: msisdn,
                    CONF_DEVICE_ID: secrets.token_hex(8),
                }
                if not (errors := await self._login(data, user_input[CONF_PASSWORD])):
                    return self.async_create_entry(
                        title=f"Vivo Easy (final {msisdn[-4:]})", data=data
                    )
        schema = vol.Schema(
            {vol.Required(CONF_MSISDN): NUMBER, vol.Required(CONF_PASSWORD): PASSWORD}
        )
        number = {CONF_MSISDN: user_input[CONF_MSISDN]} if user_input else {}
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, number),
            errors=errors,
            description_placeholders={"error": self._detail},
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """A Vivo recusou a sessão: pede a senha atual."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Senha nova depois de uma recusa."""
        return await self._new_password("reauth_confirm", user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Senha trocada no app."""
        return await self._new_password("reconfigure", user_input)

    async def _new_password(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        entry = (
            self._get_reauth_entry()
            if self.source == SOURCE_REAUTH
            else self._get_reconfigure_entry()
        )
        errors: dict[str, str] = {}
        data = dict(entry.data)
        if user_input is not None and not (
            errors := await self._login(data, user_input[CONF_PASSWORD])
        ):
            return self.async_update_reload_and_abort(entry, data=data)
        return self.async_show_form(
            step_id=step_id,
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): PASSWORD}),
            errors=errors,
            description_placeholders={"error": self._detail, "line": entry.title},
        )
