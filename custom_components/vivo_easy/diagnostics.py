"""Diagnóstico do Vivo Easy: as respostas cruas, sem dados pessoais."""

from __future__ import annotations

import re
from typing import Any

from homeassistant.components.diagnostics import REDACTED, async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_MSISDN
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
    "offboardingActionUrl",
    "parameters",
    "password_hash",
    "paymentId",
    "retargetId",
    "sharing",
    "specialCode",
    "token",
}


def _padrao_pessoal(perfil: dict[str, Any], msisdn: str) -> re.Pattern[str]:
    """Nome, número, CPF e e-mail como aparecem no meio de mensagens prontas."""
    numeros = [msisdn, "".join(c for c in str(perfil.get("cpf") or "") if c.isdigit())]
    partes = [r"\D{0,2}".join(n) for n in numeros if n]
    partes.append(r"(?<=Protocolo: )\d+")
    if email := perfil.get("email"):
        partes.append(re.escape(str(email)))
    nomes = f"{perfil.get('name') or ''} {perfil.get('nickname') or ''}".split()
    partes += [
        rf"\b{re.escape(n)}\b"
        for n in nomes
        if len(n) > 2 and n.lower() not in ("das", "dos")
    ]
    return re.compile("|".join(partes), re.IGNORECASE)


def _limpar(valor: Any, padrao: re.Pattern[str]) -> Any:
    if isinstance(valor, dict):
        return {k: _limpar(v, padrao) for k, v in valor.items()}
    if isinstance(valor, list):
        return [_limpar(v, padrao) for v in valor]
    if isinstance(valor, str) or (isinstance(valor, int) and valor > 10**9):
        texto = str(valor)
        limpo = padrao.sub(REDACTED, texto)
        return valor if limpo == texto else limpo
    return valor


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: VivoEasyConfigEntry
) -> dict[str, Any]:
    """Respostas do último ciclo, com os dados pessoais trocados por REDACTED."""
    coordinator = getattr(entry, "runtime_data", None)  # vazio se o setup falhou
    data = coordinator.data if coordinator else None
    diagnostico: dict[str, Any] = {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "data": None,
    }
    if data:
        perfil = data["perfil"]
        limpo = {
            **async_redact_data(data, TO_REDACT),
            "perfil": async_redact_data(perfil, TO_REDACT | {"id", "name"}),
        }
        padrao = _padrao_pessoal(perfil, entry.data[CONF_MSISDN])
        diagnostico["data"] = _limpar(limpo, padrao)
    return diagnostico
