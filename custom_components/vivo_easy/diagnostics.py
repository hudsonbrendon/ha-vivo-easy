"""Diagnóstico do Vivo Easy: as respostas cruas, sem dados pessoais."""

from __future__ import annotations

import json
from typing import Any

from homeassistant.components.diagnostics import REDACTED, async_redact_data
from homeassistant.core import HomeAssistant

from .coordinator import VivoEasyConfigEntry

TO_REDACT = {
    "actionUrl",
    "avatar",
    "avatarUrl",
    "clientId",
    "code",
    "cpf",
    "creditCard",
    "creditCards",
    "currentPassword",
    "customerId",
    "deviceId",
    "deviceToken",
    "device_id",
    "email",
    "externalId",
    "installationId",
    "lastDigits",
    "legalEntity",
    "linkedNumber",
    "msisdn",
    "nickname",
    "password_hash",
    "paymentId",
    "retargetId",
    "sharing",
    "specialCode",
    "token",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: VivoEasyConfigEntry
) -> dict[str, Any]:
    """Respostas do último ciclo, com os dados pessoais trocados por REDACTED."""
    data = entry.runtime_data.data
    perfil = data["perfil"]
    texto = json.dumps(
        {
            "entry": async_redact_data(dict(entry.data), TO_REDACT),
            "data": {
                **async_redact_data(data, TO_REDACT),
                "perfil": async_redact_data(perfil, TO_REDACT | {"id", "name"}),
            },
        },
        ensure_ascii=False,
        default=str,
    )
    # O nome e o número também aparecem no meio de mensagens prontas.
    nome = str(perfil.get("name") or "")
    for pessoal in (nome, nome.split(" ")[0], entry.runtime_data.client.msisdn):
        if len(pessoal) > 2:
            texto = texto.replace(pessoal, REDACTED)
    return json.loads(texto)
