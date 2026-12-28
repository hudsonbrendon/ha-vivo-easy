"""Contas do histórico e da previsão."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pytest

from custom_components.vivo_easy import dados

HOJE = date(2026, 12, 27)


def extrato(inicio: date, fim: date, gb: float) -> dict[str, Any]:
    dias = [inicio + timedelta(days=n) for n in range((fim - inicio).days + 1)]
    return {
        "totalDataBytes": gb * len(dias) * dados.GB,
        "consumptionDays": {
            f"{d:%d-%m-%Y}": {"totalDayDataBytes": gb * dados.GB} for d in dias
        },
    }


def conta(resta: float = 30, renova: str = "27/01/27", **meses: Any) -> dict[str, Any]:
    """`meses`: m10, m11 (fechados) e m12 (o atual)."""
    return {
        "painel": {
            "consumption": {
                "LIMITED_INTERNET": {"remainingVolume": resta, "unit": "GB"}
            }
        },
        "assinatura": {"nextChargeDate": renova},
        "extrato": meses.get("m12"),
        "historico": {f"2026-{m}": {"extrato": meses.get(f"m{m}")} for m in (10, 11)},
    }


OUTUBRO = extrato(date(2026, 10, 1), date(2026, 10, 31), 3)
NOVEMBRO = extrato(date(2026, 11, 1), date(2026, 11, 30), 3)
DEZEMBRO = extrato(date(2026, 12, 1), date(2026, 12, 26), 0.5)


@pytest.mark.parametrize(
    ("meses", "media"),
    [
        # 27 a 30/11 a 3 GB e 26 dias a 0,5.
        ({"m10": OUTUBRO, "m11": NOVEMBRO, "m12": DEZEMBRO}, 0.833),
        # Mês atual não lido: desconhecida, não a média de novembro.
        ({"m10": OUTUBRO, "m11": NOVEMBRO}, None),
        # Mês passado não lido: só dezembro, sem pular para outubro.
        ({"m10": OUTUBRO, "m12": DEZEMBRO}, 0.5),
        # Nada desde 06/12 é zero, não dado que falta.
        (
            {
                "m11": extrato(date(2026, 11, 1), date(2026, 11, 30), 1),
                "m12": extrato(date(2026, 12, 1), date(2026, 12, 5), 1),
            },
            0.333,
        ),
        # Mês atual lido e vazio é zero: 26 a 30/11 a 3 GB em 30 dias.
        ({"m11": NOVEMBRO, "m12": {"consumptionDays": {}}}, 0.5),
    ],
)
def test_media_por_dia(meses: dict[str, Any], media: float | None) -> None:
    assert dados.media_por_dia(conta(**meses), HOJE) == media


def test_media_por_mes_ignora_meses_antes_da_linha() -> None:
    vazio = {"totalDataBytes": 0, "consumptionDays": {}}
    data = conta(m10=vazio, m11=NOVEMBRO, m12=DEZEMBRO)
    assert dados.uso_por_mes(data) == {"2026-11": 90}
    assert dados.media_por_mes(data) == 90


@pytest.mark.parametrize(
    ("resta", "renova", "previsao", "falta", "acaba"),
    [
        (30, "27/01/27", 14.5, False, None),
        (10, "27/01/27", -5.5, True, date(2027, 1, 16)),
        (15.46, "27/01/27", 0.0, False, None),  # sem "-0.0"
        (0, "27/12/26", 0.0, True, HOJE),  # renova hoje e já acabou
        (1, "27/12/26", 1.0, False, None),
        (30, "", None, None, None),  # sem renovação marcada
    ],
)
def test_previsao(
    resta: float,
    renova: str,
    previsao: float | None,
    falta: bool | None,
    acaba: date | None,
) -> None:
    data = conta(resta, renova, m12=DEZEMBRO)
    assert str(dados.previsao_na_renovacao(data, HOJE)) == str(previsao)
    assert dados.vai_faltar(data, HOJE) is falta
    assert dados.acaba_em(data, HOJE) == acaba
