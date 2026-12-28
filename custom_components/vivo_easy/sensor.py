"""Sensores do Vivo Easy."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfInformation,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import dados
from .coordinator import VivoEasyConfigEntry, VivoEasyCoordinator
from .entity import VivoEasyEntity

PARALLEL_UPDATES = 0

type Dados = dict[str, Any]

PAGAMENTOS = {
    "PIX": "Pix",
    "AUTOMATIC_PIX": "Pix automático",
    "CREDIT_CARD": "cartão de crédito",
    "CREDIT_CARD_WITHOUT_CPF": "cartão de crédito",
    "DEBIT_CARD": "cartão de débito",
}


@dataclass(frozen=True, kw_only=True)
class VivoEasySensorDescription(SensorEntityDescription):
    """Como ler um sensor; `existe` diz se a linha tem esse dado."""

    valor: Callable[[Dados], Any]
    atributos: Callable[[Dados], dict[str, Any]] | None = None
    existe: Callable[[Dados], bool] = lambda _: True
    titulo: str | None = None  # nome pronto, quando não há tradução


def _gb(key: str, valor: Callable[[Dados], Any], **extra: Any) -> Any:
    return VivoEasySensorDescription(
        key=key,
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.GIGABYTES,
        valor=valor,
        **{
            "state_class": SensorStateClass.MEASUREMENT,
            "suggested_display_precision": 2,
            **extra,
        },
    )


def _reais(key: str, valor: Callable[[Dados], Any], **extra: Any) -> Any:
    return VivoEasySensorDescription(
        key=key,
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="BRL",
        suggested_display_precision=2,
        valor=valor,
        **extra,
    )


def _hoje() -> Any:
    return dt_util.now().date()


def _plano(d: Dados) -> dict[str, Any]:
    plano = dados.plano(d)
    bonus = plano.get("bonus") or {}
    pagamento = plano.get("paymentMethod")
    return {
        "preco_total": plano.get("totalPrice"),
        "parcelas": plano.get("numberInstallments"),
        "pagamento": PAGAMENTOS.get(pagamento, pagamento),
        "bonus": bonus.get("description"),
        "bonus_validade": bonus.get("deadline"),
        "apps_inclusos": plano.get("includedApps"),
        "ofertas_inclusas": [
            o.get("description") for o in plano.get("includedOffers") or []
        ],
        "renovacao": (d.get("pagamento") or {}).get("renewDateMessage"),
    }


def _compras(d: Dados) -> dict[str, Any]:
    compras = d["compras"] or {}
    total = compras.get("totalPrice") or {}
    return {
        "cartao": total.get("card"),
        "pix": total.get("pix"),
        "bonus": total.get("bonus"),
        "pendentes": len(compras.get("pendingPurchases") or []),
        "compras": [
            {
                "data": c.get("date"),
                "descricao": c.get("description"),
                "valor": (c.get("price") or {}).get("total"),
                "status": c.get("status"),
                "reembolsada": c.get("isRefunded"),
            }
            for c in compras.get("purchases") or []
        ],
    }


def _gasto(d: Dados) -> float | None:
    compras = d["compras"]
    if compras is None:
        return None
    total = dados.gasto(compras.get("totalPrice") or {})
    return 0.0 if total is None and not compras.get("purchases") else total


def _notificacoes(d: Dados) -> dict[str, Any]:
    ultima = ((d["notificacoes"] or {}).get("notifications") or [{}])[0]
    quando = dt_util.parse_datetime(str(ultima.get("date") or ""))
    return {
        "titulo": ultima.get("title"),
        "mensagem": ultima.get("body"),
        # Vem em UTC, sem fuso.
        "data": quando
        and dt_util.as_local(
            quando if quando.tzinfo else quando.replace(tzinfo=dt_util.UTC)
        ),
        "tipo": ultima.get("type"),
    }


def _titular(d: Dados) -> dict[str, Any]:
    return {
        "cliente_desde": dados.data_br(d["perfil"].get("adherenceDate")),
        "oferta_com_aparelho": d["perfil"].get("hasDevice"),
    }


def _saldos(produto: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "volume": s.get("value"),
            "unidade": s.get("type"),
            "validade": s.get("expirationDescription"),
        }
        for s in produto.get("balances") or []
    ]


SENSORES: tuple[VivoEasySensorDescription, ...] = (
    _gb(
        "internet_restante",
        dados.internet_restante,
        atributos=lambda d: {
            "ilimitado": any(p.get("unlimited") for p in dados.internet(d)),
            "saldos": [s for p in dados.internet(d) for s in _saldos(p)],
        },
    ),
    _gb(
        "internet_total",
        dados.internet_total,
        existe=lambda d: dados.internet_total(d) is not None,
    ),
    _gb(
        "internet_usada",
        dados.internet_usada,
        existe=lambda d: dados.internet_usada(d) is not None,
    ),
    VivoEasySensorDescription(
        key="internet_usada_percentual",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        valor=dados.internet_usada_pct,
        existe=lambda d: dados.internet_usada_pct(d) is not None,
    ),
    _gb("internet_por_dia", lambda d: dados.internet_por_dia(d, _hoje())),
    _gb(
        "internet_ultimo_dia",
        lambda d: next(reversed(dados.extrato_por_dia(d).values()), None),
        atributos=lambda d: {
            "dia": next(reversed(dados.extrato_por_dia(d)), None),
        },
    ),
    _gb(
        "internet_usada_no_mes",
        dados.extrato_do_mes,
        state_class=SensorStateClass.TOTAL_INCREASING,
        atributos=lambda d: {"por_dia": dados.extrato_por_dia(d)},
    ),
    _gb(
        "media_por_mes",
        dados.media_por_mes,
        atributos=lambda d: {"por_mes": dados.uso_por_mes(d)},
    ),
    _gb("media_por_dia", lambda d: dados.media_por_dia(d, _hoje())),
    _gb(
        "previsao_na_renovacao",
        lambda d: dados.previsao_na_renovacao(d, _hoje()),
        suggested_display_precision=1,
        existe=lambda d: dados.previsao_na_renovacao(d, _hoje()) is not None,
    ),
    VivoEasySensorDescription(
        key="plano",
        valor=lambda d: (
            dados.plano(d).get("title")
            or dados.plano(d).get("name")
            or (d["perfil"].get("plan") or {}).get("name")
        ),
        atributos=_plano,
    ),
    _reais(
        "preco_do_plano",
        lambda d: (
            dados.plano(d).get("price") or (d.get("pagamento") or {}).get("planValue")
        ),
    ),
    VivoEasySensorDescription(
        key="renovacao",
        device_class=SensorDeviceClass.DATE,
        valor=dados.renovacao,
        atributos=lambda d: {"texto": dados.assinatura(d).get("nextChargeDate")},
    ),
    VivoEasySensorDescription(
        key="dias_para_renovacao",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.DAYS,
        valor=lambda d: dados.dias_para_renovacao(d, _hoje()),
    ),
    VivoEasySensorDescription(
        key="assinatura_valida_ate",
        device_class=SensorDeviceClass.DATE,
        valor=lambda d: dados.data_br(
            dados.assinatura(d).get("subscriptionExpirationDate")
        ),
        atributos=lambda d: {
            "texto": dados.assinatura(d).get("subscriptionExpirationDate")
        },
    ),
    _reais(
        "gasto_no_mes",
        _gasto,
        atributos=_compras,
    ),
    _reais(
        "carteira",
        lambda d: round(sum(c.get("value") or 0 for c in dados.creditos(d)), 2),
        atributos=lambda d: {
            "creditos": [
                {
                    "nome": c.get("name"),
                    "valor": c.get("value"),
                    "vence_em": dados.data_br(c.get("expirationDate")),
                }
                for c in dados.creditos(d)
            ]
        },
    ),
    _reais("credito_pre_pago", lambda d: d["perfil"].get("overbalance")),
    VivoEasySensorDescription(
        key="cupons",
        state_class=SensorStateClass.MEASUREMENT,
        valor=lambda d: len(dados.cupons(d)),
        atributos=lambda d: {
            "cupons": [
                {
                    "nome": c.get("name"),
                    "valor": c.get("value"),
                    "dias_para_vencer": c.get("daysToExpire"),
                }
                for c in dados.cupons(d)
            ],
            "nao_vistos": d["painel"].get("unseenCoupons"),
        },
    ),
    _reais(
        "pacote_extra_mais_barato",
        lambda d: next((o["price"] for o in dados.pacotes(d)), None),
        atributos=lambda d: {
            "pacotes": [
                {
                    # Pacote de diárias vem com volume 0 e a quantidade em "daily".
                    "volume": o.get("volume") or o.get("daily"),
                    # O catálogo do Lite não manda a unidade.
                    "unidade": o.get("unit")
                    or ("GB" if o.get("volume") else "diárias"),
                    "preco": o["price"],
                    "preco_antigo": o.get("oldPrice"),
                }
                for o in dados.pacotes(d)
            ]
        },
    ),
    _reais(
        "limite_de_compras",
        lambda d: (d.get("limite") or {}).get("availableLimit"),
        atributos=lambda d: {
            nome: (d.get("limite") or {}).get(campo)
            for nome, campo in (
                ("limite_escolhido", "chosenLimit"),
                ("gasto_com_compras", "spentWithPurchases"),
                ("gasto_com_assinatura", "spentWithPrime"),
                ("gasto_com_renovacoes", "spentWithAutoRenewals"),
            )
        },
        # Limite 0 ou vazio quer dizer "sem limite".
        existe=lambda d: bool((d.get("limite") or {}).get("chosenLimit")),
    ),
    VivoEasySensorDescription(
        key="avisos",
        state_class=SensorStateClass.MEASUREMENT,
        valor=lambda d: len(dados.avisos(d)),
        atributos=lambda d: {
            "avisos": [
                {"titulo": a.get("title"), "descricao": a.get("description")}
                for a in dados.avisos(d)
            ]
        },
    ),
    VivoEasySensorDescription(
        key="notificacoes",
        state_class=SensorStateClass.MEASUREMENT,
        valor=lambda d: (
            None
            if d["notificacoes"] is None
            else len(d["notificacoes"].get("notifications") or [])
        ),
        atributos=_notificacoes,
    ),
    VivoEasySensorDescription(
        key="renovacoes_automaticas",
        state_class=SensorStateClass.MEASUREMENT,
        valor=lambda d: (
            None
            if d.get("renovacoes") is None
            else sum(bool(r.get("active")) for r in d["renovacoes"].get("items") or [])
        ),
        atributos=lambda d: {
            "itens": [
                {
                    "produto": r.get("description"),
                    "volume": r.get("volume"),
                    "preco": r.get("offerPrice"),
                    "ativa": r.get("active"),
                }
                for r in (d.get("renovacoes") or {}).get("items") or []
            ]
        },
        # Não se aplica ao Lite: o coordinator nem busca.
        existe=lambda d: d.get("renovacoes") is not None,
    ),
    VivoEasySensorDescription(
        key="indique_e_ganhe",
        entity_category=EntityCategory.DIAGNOSTIC,
        valor=lambda d: (d["indicacao"] or {}).get("code"),
        atributos=lambda d: {
            "usos": (d["indicacao"] or {}).get("currentUse"),
            "usos_maximos": (d["indicacao"] or {}).get("maxUse"),
        },
        existe=lambda d: bool((d["indicacao"] or {}).get("code")),
    ),
    VivoEasySensorDescription(
        key="titular",
        entity_category=EntityCategory.DIAGNOSTIC,
        # O Lite manda só o apelido.
        valor=lambda d: d["perfil"].get("name") or d["perfil"].get("nickname"),
        atributos=_titular,
    ),
)

# Produtos que têm nome traduzido; os demais usam o título que a Vivo manda.
PRODUTOS_TRADUZIDOS = {
    "INTERNATIONAL_BUNDLE",
    "LIMITED_INTERNET",
    "NATIONAL_VOICE",
    "NONVIVOCALLS",
    "SVA_CALL",
    "SVA_EXTERNAL_USE",
    "UNLIMITED_INTERNET",
}
# Destes o app só mostra o valor em reais.
PRODUTOS_EM_REAIS = {"INTERNATIONAL", "SVA", "VIVO_SERVICES"}


def _produto(
    chave: str, consumo: dict[str, Any], lite: bool
) -> VivoEasySensorDescription:
    """Descrição do sensor de consumo de um produto."""

    def ler(campo: str) -> Callable[[Dados], Any]:
        return lambda d: (dados.consumo(d).get(chave) or {}).get(campo)

    def volume(d: Dados) -> float | None:
        produto = dados.consumo(d).get(chave) or {}
        if produto.get("unlimited"):
            return None
        return dados.em_gb(produto.get("remainingVolume"), produto.get("unit"))

    def centavos(d: Dados) -> float | None:
        valor = volume(d)
        return None if valor is None else valor / 100

    key = f"consumo_{chave.lower()}"
    unidade = consumo.get("unit")
    comum: dict[str, Any] = {
        "titulo": None
        if chave in PRODUTOS_TRADUZIDOS
        else consumo.get("title") or chave.replace("_", " ").capitalize(),
        "existe": lambda d: bool(dados.consumo(d).get(chave)),
        "atributos": lambda d: {
            "titulo": ler("title")(d),
            "descricao": ler("description")(d),
            "ilimitado": ler("unlimited")(d),
            "diarias": ler("daily")(d),
            "saldos": _saldos(dados.consumo(d).get(chave) or {}),
        },
    }
    if chave in PRODUTOS_EM_REAIS:
        return _reais(key, ler("cash"), **comum)
    if unidade == "MONEY":
        return _reais(key, volume, **comum)
    if unidade == "CENT":
        return _reais(key, centavos, **comum)
    # No Easy clássico, tudo que não é internet é contado em diárias, em "daily".
    diarias = not lite and chave not in dados.PRODUTOS_INTERNET
    if diarias or (unidade in ("DAY", "DAILY") and chave != "NATIONAL_VOICE"):
        return VivoEasySensorDescription(
            key=key,
            native_unit_of_measurement="diárias",
            state_class=SensorStateClass.MEASUREMENT,
            valor=ler("daily") if diarias else volume,
            **comum,
        )
    if unidade in ("GB", "MB") and chave != "NATIONAL_VOICE":
        return _gb(key, volume, **comum)
    # Voz e SMS e apps do plano: o app mostra "Inclusos", sem quantidade.
    return VivoEasySensorDescription(
        key=key,
        valor=lambda d: "Incluso" if dados.consumo(d).get(chave) else None,
        **comum,
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: VivoEasyConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Cria os sensores da linha e os que aparecerem depois (ex.: pacote novo)."""
    coordinator = entry.runtime_data
    criados: set[str] = set()

    @callback
    def criar() -> None:
        data = coordinator.data
        lite = bool((data["perfil"].get("plan") or {}).get("npv"))
        produtos = (
            _produto(chave, consumo, lite)
            for chave, consumo in dados.consumo(data).items()
            # A internet inteira já está em "internet_restante"; aqui só as partes.
            if consumo
            and (chave not in dados.PRODUTOS_INTERNET or len(dados.internet(data)) > 1)
        )
        novos = [
            d for d in (*SENSORES, *produtos) if d.key not in criados and d.existe(data)
        ]
        criados.update(d.key for d in novos)
        async_add_entities(VivoEasySensor(coordinator, d) for d in novos)

    criar()
    entry.async_on_unload(coordinator.async_add_listener(criar))


class VivoEasySensor(VivoEasyEntity, SensorEntity):
    """Sensor lido do coordinator."""

    entity_description: VivoEasySensorDescription

    def __init__(
        self, coordinator: VivoEasyCoordinator, description: VivoEasySensorDescription
    ) -> None:
        """Inicializa."""
        super().__init__(coordinator, description.key)
        self.entity_description = description
        if description.titulo:
            self._attr_name = description.titulo
        else:
            self._attr_translation_key = description.key

    @property
    def native_value(self) -> Any:
        """Estado."""
        return self.entity_description.valor(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Atributos."""
        atributos = self.entity_description.atributos
        return atributos(self.coordinator.data) if atributos else None
