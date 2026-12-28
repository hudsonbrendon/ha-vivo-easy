"""Guarda o histórico de uso e de gasto nas estatísticas de longo prazo."""

from __future__ import annotations

from datetime import date
from typing import Any

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    get_last_statistics,
)
from homeassistant.const import UnitOfInformation
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import InformationConverter

from . import dados
from .const import DOMAIN

TODOS = 10_000  # 27 anos de dias


async def async_importar(hass: HomeAssistant, final: str, data: dict[str, Any]) -> None:
    """Grava os dias novos ou corrigidos. `final` são os últimos dígitos da linha.

    ponytail: duas linhas com o mesmo final dividiriam a estatística (1 em 10 mil).
    """
    await _gravar(
        hass,
        f"{DOMAIN}:internet_{final}",
        f"Vivo Easy {final} internet",
        UnitOfInformation.GIGABYTES,
        InformationConverter.UNIT_CLASS,
        dados.uso_por_dia(data),
    )
    await _gravar(
        hass,
        f"{DOMAIN}:gasto_{final}",
        f"Vivo Easy {final} gasto",
        "BRL",
        None,
        dados.gasto_por_dia(data),
    )


async def _gravar(
    hass: HomeAssistant,
    statistic_id: str,
    nome: str,
    unidade: str,
    classe: str | None,
    por_dia: dict[str, float],
) -> None:
    lidos = {
        dt_util.start_of_local_day(date.fromisoformat(dia)).timestamp(): valor
        for dia, valor in por_dia.items()
    }
    tudo = await get_instance(hass).async_add_executor_job(
        get_last_statistics, hass, TODOS, statistic_id, False, {"state", "sum"}
    )
    gravados = {
        linha["start"]: (linha["state"] or 0.0, linha["sum"])
        for linha in tudo.get(statistic_id, [])
    }
    # Um dia corrigido muda a soma de todos os seguintes: refaz a conta inteira.
    valores = {inicio: valor for inicio, (valor, _) in gravados.items()} | lidos
    soma = 0.0
    certos = {}
    for inicio, valor in sorted(valores.items()):
        soma = round(soma + valor, 3)
        certos[inicio] = (valor, soma)
    if certos == gravados:
        return
    async_add_external_statistics(
        hass,
        StatisticMetaData(
            mean_type=StatisticMeanType.NONE,
            has_sum=True,
            name=nome,
            source=DOMAIN,
            statistic_id=statistic_id,
            unit_class=classe,
            unit_of_measurement=unidade,
        ),
        [
            StatisticData(
                start=dt_util.utc_from_timestamp(inicio), state=valor, sum=soma
            )
            for inicio, (valor, soma) in certos.items()
        ],
    )
