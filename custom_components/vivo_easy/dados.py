"""Leitura das respostas da API: funções puras, sem Home Assistant."""

from __future__ import annotations

from datetime import date, timedelta
from itertools import dropwhile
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


def gasto(preco: dict[str, Any]) -> float | None:
    """O que saiu do bolso: o total sem o que o bônus da carteira pagou."""
    total = preco.get("total")
    return None if total is None else round(total - (preco.get("bonus") or 0), 2)


def _meses(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Os meses lidos, do mais antigo ao atual (`data` é o mês atual)."""
    return [*data["historico"].values(), data]


def uso_por_dia(data: dict[str, Any]) -> dict[str, float]:
    """GB por dia em todos os meses lidos."""
    return {d: gb for mes in _meses(data) for d, gb in extrato_por_dia(mes).items()}


def gasto_por_dia(data: dict[str, Any]) -> dict[str, float]:
    """Reais por dia de compra. Reembolsada conta zero, para corrigir o que já saiu."""
    dias: dict[str, float] = {}
    for mes in _meses(data):
        for compra in (mes["compras"] or {}).get("purchases") or []:
            if (dia := data_br(compra.get("date"))) is None:
                continue
            valor = 0 if compra.get("isRefunded") else gasto(compra.get("price") or {})
            dias[dia.isoformat()] = round(
                dias.get(dia.isoformat(), 0) + (valor or 0), 2
            )
    return dias


def uso_por_mes(data: dict[str, Any]) -> dict[str, float]:
    """GB de cada mês fechado (AAAA-MM), desde o primeiro em que a linha foi usada."""
    meses = [(chave, extrato_do_mes(mes)) for chave, mes in data["historico"].items()]
    lidos = [(chave, gb) for chave, gb in meses if gb is not None]
    return dict(dropwhile(lambda mes: not mes[1], lidos))


def media_por_mes(data: dict[str, Any]) -> float | None:
    """Média de GB dos meses fechados."""
    meses = uso_por_mes(data).values()
    return round(sum(meses) / len(meses), 2) if meses else None


def media_por_dia(data: dict[str, Any], hoje: date) -> float | None:
    """Média de GB por dia nos últimos 30 dias do extrato.

    A Vivo omite o dia sem uso (conta zero), mas o de ontem pode só não ter chegado.
    Mês que não foi lido interrompe a janela: sem ele não dá para saber se foi zero.
    """
    if data["extrato"] is None:
        return None
    uso: dict[date, float] = {}
    for mes in reversed(_meses(data)):
        if mes["extrato"] is None:
            break
        uso |= {date.fromisoformat(d): gb for d, gb in extrato_por_dia(mes).items()}
    if not uso:
        return None
    fim = max(*uso, hoje - timedelta(days=2))
    inicio = max(min(uso), fim - timedelta(days=29))
    soma = sum(gb for dia, gb in uso.items() if dia >= inicio)
    return round(soma / ((fim - inicio).days + 1), 3)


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


def previsao_na_renovacao(data: dict[str, Any], hoje: date) -> float | None:
    """GB que sobram no dia da renovação nesse ritmo; negativo é o que vai faltar."""
    resta, dias = internet_restante(data), dias_para_renovacao(data, hoje)
    ritmo = media_por_dia(data, hoje)
    if resta is None or dias is None or ritmo is None:
        return None
    return round(resta - ritmo * dias, 1) or 0.0  # sem "-0.0"


def vai_faltar(data: dict[str, Any], hoje: date) -> bool | None:
    """A internet não dura até a renovação, ou já acabou."""
    previsao = previsao_na_renovacao(data, hoje)
    return None if previsao is None else previsao < 0 or not internet_restante(data)


def acaba_em(data: dict[str, Any], hoje: date) -> date | None:
    """Dia em que a internet acaba, se for antes da renovação."""
    if not vai_faltar(data, hoje):
        return None
    ritmo = media_por_dia(data, hoje)
    return hoje + timedelta(
        days=int((internet_restante(data) or 0) / ritmo) if ritmo else 0
    )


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
