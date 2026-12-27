"""Leitura das respostas da API: funções puras, sem Home Assistant."""

from __future__ import annotations

from datetime import date
import re
from typing import Any

GB = 1024**3
# O total/usado da internet sai do primeiro destes que a linha tiver.
PRODUTOS_INTERNET = ("INTERNET", "GIGAS", "LIMITED_INTERNET", "UNLIMITED_INTERNET")


def data_br(valor: Any) -> date | None:
    """Data em ISO (com ou sem hora) ou dd/mm/aaaa; None se não reconhecer.

    O app só exibe o texto que vem do servidor, então o formato não está no código.
    """
    texto = str(valor or "")
    if m := re.search(r"(\d{4})-(\d{2})-(\d{2})", texto):
        ano, mes, dia = m.groups()
    elif m := re.search(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", texto):
        dia, mes, ano = m.groups()
    else:
        return None
    try:
        return date(int(ano), int(mes), int(dia))
    except ValueError:
        return None


def consumo(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Mapa produto -> consumo do painel."""
    return data["painel"].get("consumption") or {}


def internet(data: dict[str, Any]) -> dict[str, Any]:
    """Produto de internet principal: o primeiro com saldo, ou o primeiro que houver."""
    produtos = [p for k in PRODUTOS_INTERNET if (p := consumo(data).get(k))]
    com_saldo = [p for p in produtos if p.get("remainingVolume")]
    return next(iter(com_saldo or produtos), {})


def em_gb(volume: float | None, unidade: str | None) -> float | None:
    """Converte MB para GB; o resto passa direto."""
    if volume is None:
        return None
    return round(volume / 1024 if unidade == "MB" else volume, 3)


def internet_restante(data: dict[str, Any]) -> float | None:
    """GB que sobram."""
    produto = internet(data)
    if produto.get("unlimited"):
        return None
    return em_gb(produto.get("remainingVolume"), produto.get("unit"))


def internet_total(data: dict[str, Any]) -> float | None:
    """GB da franquia; o app não mostra este campo, então pode vir vazio."""
    produto = internet(data)
    return em_gb(produto.get("totalVolume"), produto.get("unit")) or None


def internet_usada(data: dict[str, Any]) -> float | None:
    """GB já usados."""
    total, resta = internet_total(data), internet_restante(data)
    return None if total is None or resta is None else round(max(total - resta, 0), 3)


def internet_usada_pct(data: dict[str, Any]) -> float | None:
    """Percentual usado da franquia."""
    total, usada = internet_total(data), internet_usada(data)
    return None if total is None or usada is None else round(usada / total * 100, 1)


def extrato_do_dia(data: dict[str, Any], dia: date) -> float | None:
    """GB usados no dia; dia sem uso não aparece no extrato."""
    extrato = data["extrato"]
    if extrato is None:
        return None
    dias = extrato.get("consumptionDays") or {}
    uso = dias.get(dia.strftime("%d-%m-%Y")) or {}
    return round((uso.get("totalDayDataBytes") or 0) / GB, 3)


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
