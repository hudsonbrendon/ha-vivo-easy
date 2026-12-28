# Changelog

## 0.3.0 - 2026-12-27

- **Histórico de uso**: GB por dia e gasto dos últimos seis meses nas estatísticas de longo
  prazo do Home Assistant (`vivo_easy:internet_<final>` e `vivo_easy:gasto_<final>`).
- Novos sensores: média de internet por mês e por dia, e previsão de internet na renovação.
  Mês que a Vivo não respondeu não entra na conta.
- Novo binário: internet vai faltar, com o dia em que ela acaba.
- Corrigido: "gasto no mês" somava o que o bônus da carteira pagou.

## 0.2.0 - 2026-12-27

Refeita sobre o app 4.3.12, com suporte ao **Vivo Easy Lite**.

- **O login agora segue o app.** O número vai no campo `msisdn`, o `authorization` é
  `Bearer base64(uid:token)` e a chave é a da 4.3.12. O gateway já recusa a chave antiga.
- Conferida com uma conta Lite real em 27/12/2026.
- Novos sensores: internet total, usada e percentual, por dia até a renovação, usada no último
  dia do extrato e no mês; preço do plano, dias para a renovação, pacote extra mais barato, avisos, limite de compras.
- Novos binários: problema na renovação, aguardando renovação, cancelamento agendado.
- Calendário de vencimentos.
- Reautenticação e troca de senha pela interface. Só o hash da senha fica guardado.
- Queda de rede ao iniciar agora tenta de novo; senha recusada pede a nova e não insiste.
- Aviso em Reparos quando a Vivo marca a conta para migrar ao app Vivo.
- Corrigido: "gasto no mês" ficava sempre em 0, "linha ativa" ficava desligada com a linha
  ativa, o pré-pago era somado na carteira e leitura que falhou aparecia como 0.
- O número da linha saiu do nome do dispositivo e dos `entity_id`.
- **Removidas as ações** (comprar, renovar, avaliar, cancelar): a compra exige a sessão do
  antifraude do celular e os corpos das demais estavam errados. A integração só lê.

## 0.1.1 - 2026-10-30

Modernization for Home Assistant 2026.10 (Python 3.14).

- `api.py`: use `asyncio.timeout` (the `async_timeout` package is no longer
  shipped with Home Assistant).
- `entity.py`: import `DeviceInfo` from `homeassistant.helpers.device_registry`
  (the old `helpers.device_info` path does not exist, platforms failed to load).
- Services are registered in `async_setup` (`CONFIG_SCHEMA` config-entry only)
  instead of on every entry setup.
- Platforms use `AddConfigEntryEntitiesCallback` and declare `PARALLEL_UPDATES`.
- New `diagnostics.py` (password, line number, CPF, e-mail and ids redacted).
- Added `quality_scale.yaml`, `pyproject.toml` (ruff), `requirements_test.txt`,
  GitHub workflows (tests on Python 3.14, hassfest, HACS, release) and Home
  Assistant tests (setup/unload, config flow, diagnostics, services).
- `hacs.json`: minimum Home Assistant 2026.10.0 (Python 3.14 syntax).

## 0.1.0

First release.
