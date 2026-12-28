"""Integração carregada contra o gateway simulado."""

from __future__ import annotations

from datetime import date, timedelta
import json
from pathlib import Path
from unittest.mock import patch

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import get_last_statistics
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)
from sqlalchemy.exc import OperationalError

from custom_components.vivo_easy.const import DOMAIN
from custom_components.vivo_easy.diagnostics import async_get_config_entry_diagnostics

from .conftest import MSISDN, Gateway, carregar

COMPONENTE = Path(__file__).parent.parent / "custom_components" / DOMAIN


async def test_linha_lite(
    hass: HomeAssistant, gateway: Gateway, entry: MockConfigEntry
) -> None:
    await carregar(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert gateway.caminhos()[0] == "authenticate?isAutoLogin=true"
    # Lite não tem estes dois no app.
    assert not {"renewals", "purchase-limit"} & set(gateway.caminhos())

    esperado = {
        "sensor.vivo_easy_internet_restante": "30.0",
        "sensor.vivo_easy_internet_total": "45.0",
        "sensor.vivo_easy_internet_usada": "15.0",
        "sensor.vivo_easy_percentual_de_internet_usada": "33.3",
        "sensor.vivo_easy_internet_por_dia_ate_a_renovacao": "0.97",
        "sensor.vivo_easy_internet_usada_no_ultimo_dia": "2.0",
        "sensor.vivo_easy_internet_usada_no_mes": "3.0",
        # Outubro 50 e novembro 40; os 30 dias até 26/12 somam 30 GB.
        "sensor.vivo_easy_media_de_internet_por_mes": "45.0",
        "sensor.vivo_easy_media_de_internet_por_dia": "1.0",
        "sensor.vivo_easy_previsao_de_internet_na_renovacao": "-1.0",
        "sensor.vivo_easy_voz_e_sms": "Incluso",
        "sensor.vivo_easy_whatsapp": "Incluso",
        "sensor.vivo_easy_plano": "Lite 45 GB",
        "sensor.vivo_easy_preco_do_plano": "50.0",
        "sensor.vivo_easy_renovacao_dos_beneficios": "2027-01-27",
        "sensor.vivo_easy_dias_para_a_renovacao": "31",
        "sensor.vivo_easy_assinatura_valida_ate": "2027-12-26",
        "sensor.vivo_easy_gasto_no_mes": "50.0",
        "sensor.vivo_easy_carteira": "7.5",
        "sensor.vivo_easy_credito_pre_pago": "5.0",
        "sensor.vivo_easy_cupons": "1",
        "sensor.vivo_easy_pacote_extra_mais_barato": "10.0",
        "sensor.vivo_easy_avisos": "1",
        "sensor.vivo_easy_notificacoes": "2",
        "sensor.vivo_easy_indique_e_ganhe": "FULANO123",
        "sensor.vivo_easy_titular": "FULANO DE TAL",
        "binary_sensor.vivo_easy_internet_vai_faltar": "on",
        "binary_sensor.vivo_easy_linha_ativa": "on",
        "binary_sensor.vivo_easy_problema_na_renovacao": "off",
        "binary_sensor.vivo_easy_aguardando_renovacao": "off",
        "binary_sensor.vivo_easy_cancelamento_agendado": "off",
        "calendar.vivo_easy_vencimentos": "off",
    }
    assert {s.entity_id: s.state for s in hass.states.async_all()} == esperado

    plano = hass.states.get("sensor.vivo_easy_plano").attributes
    assert plano["pagamento"] == "cartão de crédito"
    assert plano["renovacao"] == "Renova em 27/01"
    extrato = hass.states.get("sensor.vivo_easy_internet_usada_no_ultimo_dia")
    assert extrato.attributes["dia"] == "2026-12-26"
    restante = hass.states.get("sensor.vivo_easy_internet_restante")
    assert restante.attributes["saldos"][0]["validade"] == "Válidos até 27/01/2027"
    media = hass.states.get("sensor.vivo_easy_media_de_internet_por_mes")
    assert media.attributes["por_mes"] == {"2026-10": 50.0, "2026-11": 40.0}
    vai_faltar = hass.states.get("binary_sensor.vivo_easy_internet_vai_faltar")
    assert vai_faltar.attributes["acaba_em"] == date(2027, 1, 26)
    pacotes = hass.states.get("sensor.vivo_easy_pacote_extra_mais_barato")
    assert pacotes.attributes["pacotes"][0]["unidade"] == "GB"
    assert [p["preco"] for p in pacotes.attributes["pacotes"]] == [10.0, 25.0]

    eventos = await hass.services.async_call(
        "calendar",
        "get_events",
        {
            "entity_id": "calendar.vivo_easy_vencimentos",
            "start_date_time": "2027-01-01 00:00:00",
            "end_date_time": "2027-02-01 00:00:00",
        },
        blocking=True,
        return_response=True,
    )
    assert [
        (e["start"], e["summary"])
        for e in eventos["calendar.vivo_easy_vencimentos"]["events"]
    ] == [
        ("2027-01-15", "Vence bônus: Cashback"),
        ("2027-01-20", "Vence cupom: 10% off"),
        ("2027-01-27", "Vivo Easy: renovação dos benefícios"),
    ]

    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_linha_easy_classica(
    hass: HomeAssistant, gateway: Gateway, entry: MockConfigEntry
) -> None:
    dados = gateway.dados
    dados["clients"]["plan"]["npv"] = dados["clients"]["isSdk"] = False
    painel = dados["clients/dashboard"] = dados.pop("clients/dashboard/v2")
    painel["consumption"] = {
        "LIMITED_INTERNET": {"remainingVolume": 1.5, "unit": "GB"},
        "UNLIMITED_INTERNET": {"remainingVolume": 2048, "unit": "MB"},
        "TIKTOK": {"title": "TikTok", "daily": 12, "unit": "DAY"},
        "NATIONAL_VOICE": {"daily": 0},
        "SVA": {"title": "Apps Exclusivos", "cash": 9.9},
    }
    dados["primes/current/status/v2"] = {
        "plan": {"title": "Easy Prime", "hasRenewalError": True},
        "subscriptionExpirationDate": "27/02/2027",
    }
    del dados["primes/current/status/v3"]
    dados["renewals"] = {
        "items": [
            {"active": True, "description": "INTERNET"},
            {"active": False, "description": "TIKTOK"},
        ]
    }
    dados["purchase-limit"] = {"chosenLimit": 100.0, "availableLimit": 40.0}
    await carregar(hass, entry)

    def estado(nome: str) -> str:
        return hass.states.get(f"sensor.vivo_easy_{nome}").state

    assert estado("internet_restante") == "3.5"
    assert estado("gigas_que_expiram") == "1.5"
    assert estado("gigas_que_nao_expiram") == "2.0"
    assert estado("tiktok") == "12"
    assert estado("voz_e_sms") == "0"
    assert estado("plano") == "Easy Prime"
    problema = hass.states.get("binary_sensor.vivo_easy_problema_na_renovacao")
    assert problema.state == "on"
    assert estado("apps_exclusivos") == "9.9"
    assert estado("renovacoes_automaticas") == "1"
    assert estado("limite_de_compras_disponivel") == "40.0"
    # O histórico v3 é só do Lite; o v2 não respondeu: desconhecido, não zero.
    assert estado("gasto_no_mes") == "unknown"
    assert hass.states.get("sensor.vivo_easy_internet_total") is None


async def test_historico(
    hass: HomeAssistant, gateway: Gateway, entry: MockConfigEntry
) -> None:
    async def ler(qual: str) -> list[tuple[str, float, float]]:
        await async_wait_recording_done(hass)
        achado = await get_instance(hass).async_add_executor_job(
            get_last_statistics,
            hass,
            99,
            f"{DOMAIN}:{qual}_9999",
            False,
            {"state", "sum"},
        )
        return [
            (
                f"{dt_util.as_local(dt_util.utc_from_timestamp(p['start'])):%d/%m %H}",
                p["state"],
                p["sum"],
            )
            for p in reversed(achado.get(f"{DOMAIN}:{qual}_9999", []))
        ]

    await carregar(hass, entry)
    assert await ler("internet") == [
        ("30/10 00", 30, 30),
        ("31/10 00", 20, 50),
        ("01/11 00", 13, 63),
        ("30/11 00", 27, 90),
        ("25/12 00", 1, 91),
        ("26/12 00", 2, 93),
    ]
    # O bônus da carteira não é dinheiro gasto e a compra reembolsada não conta.
    gasto = [("09/10 00", 70, 70), ("10/10 00", 0, 70), ("27/12 00", 50, 120)]
    assert await ler("gasto") == gasto

    # Agosto e um dia corrigido chegam depois; outubro falha e fica o que já estava.
    dados = gateway.dados
    dia = dados["extracts/internet/period/2026-10"]["consumptionDays"]["30-10-2026"]
    dados["extracts/internet/period/2026-8"] = {"consumptionDays": {"05-08-2026": dia}}
    dados["extracts/internet/period/2026-12"]["consumptionDays"]["25-12-2026"] = dia
    gateway.erros["extracts/internet/period/2026-10"] = (500, {})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert await ler("internet") == [
        ("05/08 00", 30, 30),
        ("30/10 00", 30, 60),
        ("31/10 00", 20, 80),
        ("01/11 00", 13, 93),
        ("30/11 00", 27, 120),
        ("25/12 00", 30, 150),
        ("26/12 00", 2, 152),
    ]
    assert await ler("gasto") == gasto

    # Banco fora do ar não derruba os sensores.
    with patch(
        "custom_components.vivo_easy.estatisticas.get_last_statistics",
        side_effect=OperationalError("", None, Exception()),
    ):
        await hass.config_entries.async_reload(entry.entry_id)
    assert entry.state is ConfigEntryState.LOADED


async def test_atualizacao(
    hass: HomeAssistant, gateway: Gateway, entry: MockConfigEntry, freezer
) -> None:
    await carregar(hass, entry)

    async def passar(minutos: int) -> None:
        gateway.chamadas.clear()
        freezer.tick(timedelta(minutes=minutos))
        async_fire_time_changed(hass)
        await hass.async_block_till_done(wait_background_tasks=True)

    # Sessão expirada: um login silencioso e segue. Pacote novo vira sensor.
    gateway.n += 100
    gateway.dados["clients/dashboard/v2"]["consumption"]["TIKTOK"] = {
        "title": "TikTok",
        "remainingVolume": 3,
        "unit": "DAY",
    }
    await passar(31)
    logins = [c for c in gateway.caminhos() if c.startswith("authenticate")]
    assert logins == ["authenticate?isAutoLogin=true"]
    assert hass.states.get("sensor.vivo_easy_tiktok").state == "3"
    # O catálogo só é lido a cada 12 h.
    assert not [c for c in gateway.caminhos() if c.startswith("catalogs")]

    # Uma leitura que falha fica desconhecida; o binário não pisca para "ok".
    gateway.erros["primes/current/status/v3"] = (504, {})
    await passar(31)
    assert hass.states.get("sensor.vivo_easy_plano").state == "Vivo Easy Lite"
    problema = "binary_sensor.vivo_easy_problema_na_renovacao"
    assert hass.states.get(problema).state == "unknown"
    gateway.erros.clear()

    gateway.rede = False
    await passar(31)
    assert hass.states.get("sensor.vivo_easy_plano").state == "unavailable"

    # Erro passageiro no login não é senha errada: tenta de novo sozinho.
    gateway.rede = True
    gateway.n += 100
    gateway.login = (422, {"code": "GENERIC_ERRORS"})
    await passar(31)
    assert not hass.config_entries.flow.async_progress()
    gateway.login = (200, {"mustMigrateSoon": True})
    await passar(31)
    assert hass.states.get("sensor.vivo_easy_plano").state == "Lite 45 GB"
    aviso = (DOMAIN, f"app_vivo_{entry.entry_id}")
    assert ir.async_get(hass).async_get_issue(*aviso)

    # Senha trocada: pede a nova e não insiste com a velha.
    gateway.n += 100
    gateway.login = (401, {"code": "INVALID_PASSWORD", "text": "Senha inválida"})
    await passar(31)
    assert len(gateway.chamadas) == 2
    fluxos = hass.config_entries.flow.async_progress()
    assert [f["context"]["source"] for f in fluxos] == [SOURCE_REAUTH]
    await passar(120)
    await entry.runtime_data.async_refresh()
    assert gateway.chamadas == []

    await hass.config_entries.async_remove(entry.entry_id)
    assert not ir.async_get(hass).async_get_issue(*aviso)


async def test_quando_le_o_historico(
    hass: HomeAssistant, gateway: Gateway, entry: MockConfigEntry, freezer
) -> None:
    def lidos() -> list[str]:
        meses = [c for c in gateway.caminhos() if c.startswith("extracts")]
        gateway.chamadas.clear()
        return [c.rsplit("/", 1)[1] for c in meses]

    async def passar(**tempo: int) -> list[str]:
        freezer.tick(timedelta(**tempo))
        async_fire_time_changed(hass)
        await hass.async_block_till_done(wait_background_tasks=True)
        return lidos()

    fechados = [f"2026-{mes}" for mes in range(7, 12)]
    novembro = "extracts/internet/period/2026-11"
    gateway.erros[novembro] = (504, {})
    # Meses antigos sem resposta não impedem a linha de carregar.
    gateway.lentos = {f"extracts/internet/period/2026-{mes}" for mes in (7, 8)}
    await carregar(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert lidos() == ["2026-12", "2026-7", "2026-8"]

    gateway.lentos = set()
    assert await passar(minutes=31) == ["2026-12", *fechados]
    # O mês passado faltou: só ele é tentado de novo, até responder.
    assert await passar(minutes=31) == ["2026-12", "2026-11"]
    gateway.erros.clear()
    assert await passar(minutes=31) == ["2026-12", "2026-11"]
    assert await passar(minutes=31) == ["2026-12"]
    assert await passar(hours=13) == ["2026-12", *fechados]

    # Na virada, o mês que fechou passa para o histórico na mesma hora.
    freezer.move_to("2027-01-01 00:00:10-03:00")
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert lidos() == ["2027-1", *fechados[1:], "2026-12"]


async def test_falhas_ao_iniciar(
    hass: HomeAssistant, gateway: Gateway, entry: MockConfigEntry
) -> None:
    gateway.rede = False
    await carregar(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY

    gateway.rede = True
    gateway.login = (422, {"code": "AUDIENCE_BLOCKED", "text": "Tudo no app Vivo"})
    await hass.config_entries.async_reload(entry.entry_id)
    # Definitivo: não fica tentando.
    assert entry.state is ConfigEntryState.SETUP_ERROR
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert MSISDN not in json.dumps(diag)
    aviso = f"app_vivo_{entry.entry_id}"
    assert ir.async_get(hass).async_get_issue(DOMAIN, aviso)
    assert not hass.config_entries.flow.async_progress()

    gateway.login = (200, {"mustMigrateSoon": False})
    await hass.config_entries.async_reload(entry.entry_id)
    assert entry.state is ConfigEntryState.LOADED
    assert not ir.async_get(hass).async_get_issue(DOMAIN, aviso)


async def test_diagnostico_sem_dados_pessoais(
    hass: HomeAssistant, gateway: Gateway, entry: MockConfigEntry
) -> None:
    await carregar(hass, entry)
    diag = await async_get_config_entry_diagnostics(hass, entry)
    texto = json.dumps(diag, ensure_ascii=False)
    for pessoal in (
        MSISDN,
        "12345678909",
        "fulano@example.com",
        "111222333",
        "444555666",
        "FULANO123",
        "SEGREDO10",
        "4321",
        "20261234567890",
        entry.data["password_hash"],
        entry.data["device_id"],
    ):
        assert pessoal not in texto
    assert "fulano" not in texto.lower()
    assert "99999-9999" not in texto
    painel = diag["data"]["painel"]
    assert painel["consumption"]["LIMITED_INTERNET"]["remainingVolume"] == 30.0
    assert diag["data"]["assinatura"]["plan"]["title"] == "Lite 45 GB"


async def test_traducoes_e_icones(
    hass: HomeAssistant, gateway: Gateway, entry: MockConfigEntry
) -> None:
    def ler(nome: str) -> dict:
        return json.loads((COMPONENTE / nome).read_text())

    def chaves(obj: object, prefixo: str = "") -> set[str]:
        if not isinstance(obj, dict):
            return {prefixo}
        return {c for k, v in obj.items() for c in chaves(v, f"{prefixo}.{k}")}

    pt = ler("translations/pt-BR.json")
    assert ler("strings.json") == ler("translations/en.json")
    assert chaves(pt) == chaves(ler("strings.json"))

    await carregar(hass, entry)
    icones = ler("icons.json")["entity"]
    for registro in er.async_entries_for_config_entry(
        er.async_get(hass), entry.entry_id
    ):
        if chave := registro.translation_key:
            assert chave in pt["entity"][registro.domain]
            assert chave in icones[registro.domain] or registro.original_device_class
