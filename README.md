<p align="center">
  <img src="custom_components/vivo_easy/brand/logo@2x.png" alt="Vivo Easy" height="128">
</p>

# Vivo Easy para Home Assistant

[![Tests](https://github.com/hudsonbrendon/ha-vivo-easy/actions/workflows/tests.yml/badge.svg)](https://github.com/hudsonbrendon/ha-vivo-easy/actions/workflows/tests.yml)
[![Hassfest](https://github.com/hudsonbrendon/ha-vivo-easy/actions/workflows/hassfest.yml/badge.svg)](https://github.com/hudsonbrendon/ha-vivo-easy/actions/workflows/hassfest.yml)
[![HACS](https://github.com/hudsonbrendon/ha-vivo-easy/actions/workflows/validate.yml/badge.svg)](https://github.com/hudsonbrendon/ha-vivo-easy/actions/workflows/validate.yml)
[![Release](https://img.shields.io/github/v/release/hudsonbrendon/ha-vivo-easy?sort=semver)](https://github.com/hudsonbrendon/ha-vivo-easy/releases)
[![Downloads](https://img.shields.io/github/downloads/hudsonbrendon/ha-vivo-easy/total)](https://github.com/hudsonbrendon/ha-vivo-easy/releases)
[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.10.0%2B-18BCF2?logo=homeassistant&logoColor=white)](https://www.home-assistant.io/)
[![License](https://img.shields.io/github/license/hudsonbrendon/ha-vivo-easy)](LICENSE)

Integração **não oficial** que traz a sua linha **Vivo Easy** ou **Vivo Easy Lite** para o
Home Assistant:

- **Internet**: quanto sobra, quanto já usou, uso do último dia e do mês, e quantos GB por dia
  dá para gastar até a renovação.
- **Histórico**: uso por dia e gasto dos últimos seis meses, guardados nas estatísticas do Home
  Assistant, e a média por mês e por dia.
- **Previsão**: se a internet dura até a renovação e, se não durar, em que dia acaba.
- **Plano**: nome, preço, dia da renovação, validade da assinatura, bônus e forma de pagamento.
- **Dinheiro**: gasto do mês, carteira de bônus, crédito pré-pago, cupons e o pacote extra
  mais barato.
- **Avisos**: linha ativa, problema na renovação, cancelamento agendado e um calendário de
  vencimentos.

> [!WARNING]
> A Vivo não tem API pública para clientes. Esta integração usa a mesma API do app Vivo Easy,
> descoberta por engenharia reversa ([REVERSE_ENGINEERING.md](REVERSE_ENGINEERING.md)). Ela pode
> parar de funcionar quando a Vivo mudar algo. Projeto pessoal, sem vínculo com a Vivo. Use só
> com a sua própria linha.
> A integração só **lê** dados: não compra pacote, não mexe em pagamento e não altera a linha.

## Instalação

[![Abrir no HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=hudsonbrendon&repository=ha-vivo-easy&category=integration)

Ou manualmente no HACS (no HA 2026.11+: **Marketplace**):

1. Menu ⋮ → **Repositórios personalizados**.
2. URL `https://github.com/hudsonbrendon/ha-vivo-easy`, categoria **Integração** → **Adicionar**.
3. Procure **Vivo Easy**, clique em **Baixar** e **reinicie** o Home Assistant.

Sem HACS: copie `custom_components/vivo_easy` da
[última versão](https://github.com/hudsonbrendon/ha-vivo-easy/releases/latest) para
`/config/custom_components/` e reinicie.

## Configuração

[![Adicionar integração](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=vivo_easy)

| Campo | O que colocar |
|---|---|
| Número da linha | DDD + número, só dígitos (ex.: `31999999999`) |
| Senha do app | a senha de **6 caracteres** do app Vivo Easy |

Trocou a senha no app? Use **Reconfigurar** no menu da integração. Se a Vivo recusar a sessão,
o Home Assistant pede a senha nova sozinho.

## Entidades

Os dados são atualizados a cada 30 minutos.

| Entidade | O que mostra |
|---|---|
| `sensor.vivo_easy_internet_restante` | GB que sobram; validade de cada saldo nos atributos |
| `sensor.vivo_easy_internet_total`, `_internet_usada`, `_percentual_de_internet_usada` | franquia, GB usados e percentual |
| `sensor.vivo_easy_internet_por_dia_ate_a_renovacao` | GB por dia que dá para gastar até a renovação |
| `sensor.vivo_easy_internet_usada_no_ultimo_dia`, `_internet_usada_no_mes` | extrato de uso. Vai só até o dia anterior (data no atributo `dia`); o mês é o do calendário, não o do plano |
| `sensor.vivo_easy_media_de_internet_por_mes` | média dos meses fechados (até cinco), com cada mês no atributo `por_mes` |
| `sensor.vivo_easy_media_de_internet_por_dia` | média dos últimos 30 dias do extrato |
| `sensor.vivo_easy_previsao_de_internet_na_renovacao` | GB que sobram no dia da renovação nesse ritmo; negativo é o que vai faltar |
| `binary_sensor.vivo_easy_internet_vai_faltar` | ligado quando a previsão é negativa; o dia em que acaba fica no atributo `acaba_em` |
| `sensor.vivo_easy_voz_e_sms` e apps | "Incluso": o app não informa minutos nem SMS restantes |
| `sensor.vivo_easy_plano`, `_preco_do_plano` | plano atual, com bônus, apps inclusos e pagamento |
| `sensor.vivo_easy_renovacao_dos_beneficios`, `_dias_para_a_renovacao` | quando a franquia volta |
| `sensor.vivo_easy_assinatura_valida_ate` | fim da assinatura |
| `sensor.vivo_easy_gasto_no_mes` | total do mês sem o que o bônus pagou, com a lista de compras |
| `sensor.vivo_easy_carteira`, `_credito_pre_pago`, `_cupons` | bônus, crédito e cupons |
| `sensor.vivo_easy_pacote_extra_mais_barato` | menor preço, com todos os pacotes nos atributos |
| `sensor.vivo_easy_avisos`, `_notificacoes` | avisos da tela inicial e notificações do app |
| `sensor.vivo_easy_indique_e_ganhe`, `_titular` | código de indicação e nome do titular |
| `sensor.vivo_easy_renovacoes_automaticas`, `_limite_de_compras_disponivel` | só no Vivo Easy clássico |
| `binary_sensor.vivo_easy_linha_ativa` | linha ativa |
| `binary_sensor.vivo_easy_problema_na_renovacao` | a cobrança da renovação falhou |
| `binary_sensor.vivo_easy_aguardando_renovacao`, `_cancelamento_agendado` | situação da assinatura |
| `calendar.vivo_easy_vencimentos` | renovação, fim da assinatura, bônus e cupons |

## Histórico de uso

A Vivo informa seis meses, contando o atual. A integração importa tudo na primeira leitura e
continua guardando os dias seguintes, então o histórico passa dos seis meses com o tempo. São
duas estatísticas, com os quatro últimos dígitos da linha no lugar de `9999`:

| Estatística | O que guarda |
|---|---|
| `vivo_easy:internet_9999` | GB por dia |
| `vivo_easy:gasto_9999` | reais por dia de compra, sem bônus nem compra reembolsada |

O **painel de Energia não aceita GB**: ele só trabalha com energia, gás e água. Use um card de
**gráfico de estatísticas** em qualquer painel:

```yaml
type: statistics-graph
title: Internet por mês
chart_type: bar
period: month
days_to_show: 180
stat_types: [change]
entities:
  - vivo_easy:internet_9999
```

## Exemplos de automação

**Avisar quando a internet não for durar até a renovação**

```yaml
alias: Vivo Easy - internet vai faltar
triggers:
  - trigger: state
    entity_id: binary_sensor.vivo_easy_internet_vai_faltar
    from: "off"
    to: "on"
actions:
  - action: notify.notify
    data:
      message: >-
        Nesse ritmo a internet acaba em
        {{ state_attr('binary_sensor.vivo_easy_internet_vai_faltar', 'acaba_em') }}.
```

**Avisar quando a internet estiver acabando**

```yaml
alias: Vivo Easy - internet acabando
triggers:
  - trigger: numeric_state
    entity_id: sensor.vivo_easy_internet_restante
    below: 5
actions:
  - action: notify.notify
    data:
      message: >-
        Restam {{ states('sensor.vivo_easy_internet_restante') }} GB
        e faltam {{ states('sensor.vivo_easy_dias_para_a_renovacao') }} dias para renovar.
```

**Avisar se a renovação falhar**

```yaml
alias: Vivo Easy - renovação falhou
triggers:
  - trigger: state
    entity_id: binary_sensor.vivo_easy_problema_na_renovacao
    to: "on"
actions:
  - action: notify.notify
    data:
      message: "A renovação do Vivo Easy falhou. Confira o pagamento no app."
```

## Solução de problemas

| Sintoma | Causa e solução |
|---|---|
| "Senha recusada pela Vivo" | Confira a senha no app Vivo Easy. Não é a senha do app Vivo nem do Meu Vivo |
| "Este número não é uma linha Vivo Easy" | A linha é de outro plano (Controle, Pós, Pré) |
| "A Vivo levou esta linha para o app Vivo" | A Vivo está migrando clientes. Nessas linhas o login do Vivo Easy deixa de existir |
| "O servidor recusou a versão do app" | A Vivo aposentou a versão que a integração imita. Abra uma issue |
| Um sensor "desconhecido" | Aquela leitura falhou ou a Vivo não informa o dado para a sua linha |

Para abrir uma issue, mande o **diagnóstico** (menu ⋮ da integração → **Baixar diagnóstico**):
ele traz as respostas da Vivo sem nome, número, CPF, e-mail e senha. Confira antes de publicar.
Para logs detalhados:

```yaml
logger:
  logs:
    custom_components.vivo_easy: debug
```

## Privacidade

O número e o hash da senha ficam salvos só no seu Home Assistant (e nos backups dele). O hash
serve para entrar na conta, então trate-o como senha. Os atributos dos sensores (compras, avisos,
notificações) não vão para o histórico. A integração fala apenas com
`vivo.gateway.zup.me`, o servidor do app Vivo Easy.

## Remoção

**Configurações → Dispositivos e serviços → Vivo Easy → ⋮ → Excluir**. Depois, se quiser, remova
o repositório no HACS.

## Desenvolvimento

```bash
uv run --python 3.14 --with-requirements requirements_test.txt pytest
uv run --python 3.14 --with-requirements requirements_test.txt ruff check custom_components tests
```

A resposta usada nos testes (`tests/fixtures/lite.json`) tem os formatos de uma conta Lite real,
com valores inventados. Detalhes da API em [REVERSE_ENGINEERING.md](REVERSE_ENGINEERING.md).

## Licença

[MIT](LICENSE)
