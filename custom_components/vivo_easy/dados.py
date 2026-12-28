"""Leitura das respostas da API: funções puras, sem Home Assistant."""

from __future__ import annotations

from datetime import date
import re
from typing import Any

GB = 1024**3
# Saldo único, e os dois em que ele pode vir dividido (o Lite usa só o LIMITED).
INTERNET_JUNTA = ("INTERNET", "GIGAS")
PRODUTOS_INTERNET = (*INTERNET_JUNTA, "LIMITED_INTERNET", "UNLIMITED_INTERNET")


def data_br(valor: Any) -> date | None:
    """Data em ISO ou dd/mm/aa(aa), com ou sem hora; None se não reconhecer.

    O servidor mistura os formatos: "27/01/27 20:00", "26/12/27", "27/01/2027".
    """
    texto = str(valor or "")
    if m := re.search(r"(\d{4})-(\d{2})-(\d{2})", texto):
        ano, mes, dia = m.groups()
    elif m := re.search(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4}|\d{2})\b", texto):
        dia, mes, ano = m.groups()
        ano = ano if len(ano) == 4 else f"20{ano}"
    else:
        return None
    try:
        return date(int(ano), int(mes), int(dia))
    except ValueError:
        return None


def consumo(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Mapa produto -> consumo do painel."""
    return data["painel"].get("consumption") or {}


def internet(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Produtos que somam a internet da linha: o saldo único ou as partes dele."""
    painel = consumo(data)
    if junta := next((p for k in INTERNET_JUNTA if (p := painel.get(k))), None):
        return [junta]
    return [p for k in PRODUTOS_INTERNET if (p := painel.get(k))]


def em_gb(volume: float | None, unidade: str | None) -> float | None:
    """Converte MB para GB; o resto passa direto."""
    if volume is None:
        return None
    return round(volume / 1024 if unidade == "MB" else volume, 3)


def internet_restante(data: dict[str, Any]) -> float | None:
    """GB que sobram."""
    produtos = internet(data)
    volumes = [em_gb(p.get("remainingVolume"), p.get("unit")) for p in produtos]
    volumes = [v for v in volumes if v is not None]
    if not volumes or any(p.get("unlimited") for p in produtos):
        return None
    return round(sum(volumes), 3)


def internet_total(data: dict[str, Any]) -> float | None:
    """GB da franquia: do painel ou, no Lite, do plano.

    ponytail: pacote extra comprado pode deixar o saldo acima da franquia do plano; aí
    o total vira o próprio saldo. Somar os pacotes do mês se isso incomodar.
    """
    produtos = internet(data)
    if not produtos:
        return None
    totais = [em_gb(p.get("totalVolume"), p.get("unit")) or 0 for p in produtos]
    total = sum(totais) or plano(data).get("internetAmount")
    return max(total, internet_restante(data) or 0) if total else None


def internet_usada(data: dict[str, Any]) -> float | None:
    """GB já usados."""
    total, resta = internet_total(data), internet_restante(data)
    return None if total is None or resta is None else round(max(total - resta, 0), 3)


def internet_usada_pct(data: dict[str, Any]) -> float | None:
    """Percentual usado da franquia."""
    total, usada = internet_total(data), internet_usada(data)
    return None if total is None or usada is None else round(usada / total * 100, 1)


def extrato_por_dia(data: dict[str, Any]) -> dict[str, float]:
    """GB por dia do mês (AAAA-MM-DD). O extrato anda atrasado: vai até ontem."""
    dias = (data["extrato"] or {}).get("consumptionDays") or {}
    return {
        dia.isoformat(): round((uso.get("totalDayDataBytes") or 0) / GB, 3)
        for texto, uso in sorted(dias.items())
        if (dia := data_br(texto))
    }


def extrato_do_mes(data: dict[str, Any]) -> float | None:
    """GB usados no mês do calendário (não é o ciclo do plano)."""
    extrato = data["extrato"]
    return (
        None if extrato is None else round((extrato.get("totalDataBytes") or 0) / GB, 3)
    )


def assinatura(data: dict[str, Any]) -> dict[str, Any]:
    """Assinatura atual."""
    return data["assinatura"] or {}


def plano(data: dict[str, Any]) -> dict[str, Any]:
    """Plano da assinatura."""
    return assinatura(data).get("plan") or {}


def renovacao(data: dict[str, Any]) -> date | None:
    """Dia em que os benefícios são liberados de novo."""
    return data_br(assinatura(data).get("nextChargeDate"))


def dias_para_renovacao(data: dict[str, Any], hoje: date) -> int | None:
    """Dias que faltam para a renovação."""
    dia = renovacao(data)
    return None if dia is None else max((dia - hoje).days, 0)


def internet_por_dia(data: dict[str, Any], hoje: date) -> float | None:
    """GB por dia que dá para gastar até a renovação."""
    resta, dias = internet_restante(data), dias_para_renovacao(data, hoje)
    return None if resta is None or dias is None else round(resta / max(dias, 1), 2)


def creditos(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Bônus e cashback da carteira.

    O crédito pré-pago vem na mesma lista, marcado com "0" na posição 14 do id
    (`Credit.isPrepaid`), e já está em `perfil.overbalance`.
    """
    lista = (data["painel"].get("wallet") or {}).get("credits") or []
    return [c for c in lista if str(c.get("id") or "")[14:15] != "0"]


def cupons(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Cupons que ainda dá para usar."""
    return [
        c
        for c in data["painel"].get("coupons") or []
        if not (c.get("expired") or c.get("revoked") or c.get("reclaimed"))
    ]


def avisos(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Cartões de aviso da tela inicial do app."""
    painel = data["painel"]
    return [
        *(painel.get("alertCards") or []),
        *(painel.get("generalAlertCards") or []),
    ]


def pacotes(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Pacotes de internet à venda, do mais barato ao mais caro."""
    ofertas = [
        o for o in (data["catalogo"] or {}).get("addons") or [] if o.get("price")
    ]
    return sorted(ofertas, key=lambda o: o["price"])
