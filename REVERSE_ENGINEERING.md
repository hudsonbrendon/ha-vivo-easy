# Engenharia reversa do app Vivo Easy

Alvo: `br.com.vivo.vivoeasy` **4.3.12** (versionCode 319), comparado com a 4.3.9 (315).
Análise **estática** com `jadx` e REA; o app nunca foi executado. As leituras foram conferidas
com uma conta Lite real em 27/12/2026. Kotlin nativo passado no R8,
com os DTOs legíveis em `br.com.zup.vivoeasy3.data.model.*`. O "Vivo Easy Lite" aparece no
código como **NPV**.

Legenda: **[código]** lido no app · **[servidor]** visto em resposta do gateway ·
**[dedução]** não confirmado.

## Backend

- Gateway: `https://vivo.gateway.zup.me/easy/v3/` [código]
- O site `easy.vivo.com.br` fica atrás de verificação da Cloudflare e não foi analisado. O app
  cobre tudo o que a integração usa.
- Entre 4.3.9 e 4.3.12 só entraram `GET sdk/payment-method` e `POST payment/session`; nenhum
  endpoint saiu. [código]

## Headers (`g4/d.java`)

| Header | Valor |
|---|---|
| `X-Organization-Slug` | `vivo` |
| `X-Application-Key` | muda a cada versão: `0cc041d0d209013f1f3c1e3a3ce09531` na 4.3.12 |
| `x-app-version` | `4.3.12` |
| `User-Agent`, `x-app-os` | `ANDROID` |
| `x-app-device` | modelo do aparelho (a integração manda `Home Assistant`) |
| `authorization` | `Bearer ` + base64(`<x-uid>:<x-access-token>`), em `zi/j0.d()` |
| `x-uid` | uid da sessão |
| `x-circle-id` | devolvido pelo login e reenviado |

Em 27/12/2026 a chave da 4.3.9 respondia `403 Application key is not allowed to call this
resource method` em qualquer rota, e a da 4.3.12 respondia normalmente. [servidor]

**Token rotativo**: toda resposta pode trazer `x-uid` e `x-access-token` novos, que valem na
próxima chamada (`g4/g.b()`). O app faz chamadas em paralelo com o mesmo token, sinal de que o
anterior não morre na hora [dedução]; a integração lê em série e não depende disso.

**Hashcash**: desafio-resposta. O desafio chega no header `x-hashcash` da resposta (`g4/d`) ou
no corpo do erro, com `code = HASHCASH_NOT_FOUND` e o desafio em `detail` (`s6/g.c()`). A resposta
é `<desafio>:<i>` tal que `sha256` dela comece com `n` zeros hexadecimais (`n` = primeiro campo).

## Login

`GET clients/{msisdn}/status/v2` (sem sessão) diz se a linha é Easy; depois
`POST authenticate?isAutoLogin=false`:

```json
{
  "msisdn": "DDNNNNNNNNN",
  "password": "<PBKDF2>",
  "deviceId": "<SHA-1 do android_id, hexadecimal maiúsculo>",
  "deviceToken": "NO_VALUE"
}
```

- O número tem 11 dígitos, sem o 55. No Java o campo se chama `number`, mas o `@SerializedName`
  é `msisdn`. A versão 0.1 desta integração mandava `number` e nunca chegou a entrar.
- `password` = PBKDF2-HMAC-SHA1(senha, salt `a,0,2,b,3,q,1,l,o,4,7,8,c,9,01,02`, 1000 iterações,
  64 bytes) em hexadecimal (`SecurityUtils.generateHash`). A senha tem 6 caracteres.
- Só neste POST vão os 7 headers `x-device-*`: `brand`, `model`, `manufacturer`, `fingerPrint`,
  `userAgent`, `uuid` (android_id cru) e `wifiMacAddress` (constante `02:00:00:00:00:00`). [código]
  **Com a senha certa e algum deles faltando, o servidor responde 401 sem corpo**; com a senha
  errada, responde `INVALID_PASSWORD` do mesmo jeito. O conteúdo é livre: a integração manda
  `Home Assistant`. [servidor]
- A resposta traz `x-uid` e `x-access-token` nos headers, e `mustMigrateSoon` no corpo.
- Não há passo de SMS para aparelho novo no login por senha.
- Sessão expirada (401): o app refaz o login com `isAutoLogin=true` (`el/p.java`).

### Erros

Formato do app: `{code, title, text, detail, actionUrl}`. Do gateway: `{statusCode, error, message}`.

| Código ou status | Significado |
|---|---|
| `INVALID_PASSWORD`, `CUSTOMER_IS_BLACKLISTED_LOGIN` | login recusado; a integração não insiste |
| `CUSTOMER_NOT_FOUND` | não é linha Easy |
| `AUDIENCE_BLOCKED` | a conta foi levada para o app Vivo e este login acabou |
| `SYSTEM_MAINTENANCE` | manutenção |
| 403 sem código | versão ou chave do app recusada |

## Leituras usadas

| Endpoint | DTO | Observação |
|---|---|---|
| `clients` | `Client` | `plan.npv` = Lite; `isSdk` = pagamento pelo SDK novo; `overbalance` = pré-pago |
| `clients/dashboard/v2` | `DashboardConsumption` | Lite; o clássico usa `clients/dashboard` |
| `primes/current/status/v3` | `NPVMySubscription` | empresa usa `/v3/b2b`; o clássico usa `/v2` (`MySubscriptionEasyPrimeV2`), sem data de renovação e com as marcas dentro de `plan` |
| `clients/{msisdn}/status/v2` | `LineStatus` | |
| `extracts/internet/period/{ano}-{mês}` | `HistoryConsume` | vai só até o dia anterior; mês sem zero à esquerda; dias em `dd-MM-yyyy`; bytes em base 1024; só o mês atual e os cinco anteriores (antes disso, 500 `GENERAL_ERROR`) |
| `purchase-history/{ano}/{mês}/v3` | `Shopping` | clássico usa `/v2`; total em `totalPrice.total` e inclui o que o bônus pagou; mês mais antigo que seis meses atrás dá 410 |
| `notifications/q?startingAt=` | `NotificationResponse` | data em `yyyy-MM-dd` |
| `mgm/client/v2` | `InfoMgm` | indique e ganhe |
| `catalogs/clients/addons/internet/v2` | `CatalogInternet` | empresa usa `/b2b`; lido a cada 12 h |
| `sdk/payment-method` | `ManagePaymentsResponse` | só se `isSdk` |
| `renewals`, `purchase-limit` | `Renewals`, `PurchaseLimit` | o app não oferece no Lite |

Detalhes que enganam:

- `consumption` é um mapa `EasyProduct -> Consumption`. `UNLIMITED_INTERNET` é "Gigas que não
  expiram", não internet ilimitada.
- No Lite, a internet vem como `LIMITED_INTERNET` ("Gigas que expiram"), sem `totalVolume`. A
  franquia está em `plan.internetAmount` da assinatura. [servidor]
- `clients` do Lite traz `nickname` e não traz `name`. [servidor]
- `mustMigrateSoon` e `offboardingMessage` ("Em breve o APP Easy sera migrado para o APP Vivo")
  já vêm ligados em `clients`. [servidor]
- Voz e SMS (`NATIONAL_VOICE`) aparecem como "Inclusos". Não há campo de minutos nem de SMS.
- O crédito pré-pago vem junto dos bônus em `wallet.credits`, marcado com `0` na posição 14 do
  `id` (`Credit.isPrepaid`).
- As datas mudam de formato: `nextChargeDate` = `27/01/27 20:00`, `subscriptionExpirationDate` =
  `26/12/27`, `balances[].expirationDate` = `27/01/2027`. [servidor]
- As semanas do extrato não batem com os dias (parte da semana 1 aparece na 5); só a soma dos
  dias é igual ao total. [servidor]
- No clássico, tudo que não é internet é contado em diárias, no campo `daily`.
- `notifications[].date` vem em UTC, sem fuso.
- `OfferAddon.daily` é quantidade de diárias, não validade.

## Por que não há ações

- **Compra** (`POST purchases`, `POST payment/session`): o corpo leva um id de sessão da
  ClearSale e o SDK novo leva um da Topaz, ambos gerados pelo antifraude no aparelho. Inventar
  esses valores seria burlar o antifraude.
- **Cancelamento da linha**: irreversível.
- **Renovação automática**: o app não oferece no Lite.
