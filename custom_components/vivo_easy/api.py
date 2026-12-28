"""Cliente da API do Vivo Easy (engenharia reversa do app br.com.vivo.vivoeasy).

Só leitura. O que o app 4.3.12 faz e este cliente repete:

- `authorization` é `Bearer base64(<x-uid>:<x-access-token>)` (`zi/j0.d()`);
- toda resposta pode trazer `x-uid`/`x-access-token` novos, que valem a partir da
  próxima chamada (`g4/g.b()`). Por isso as leituras são feitas uma por vez;
- hashcash é desafio-resposta: a chamada vai sem ele e só é refeita se o servidor
  pedir, no header `x-hashcash` (`g4/d`) ou no corpo do erro (`s6/g.c()`).

Detalhes e evidências em REVERSE_ENGINEERING.md.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
from typing import Any

import aiohttp

from .const import LOGGER

BASE_URL = "https://vivo.gateway.zup.me/easy/v3"

# A chave muda a cada versão do app: atualizar as duas juntas.
APP_VERSION = "4.3.12"
APPLICATION_KEY = "0cc041d0d209013f1f3c1e3a3ce09531"

# SecurityUtils.generateHash: PBKDF2WithHmacSHA1, 1000 iterações, 64 bytes.
_PWD_SALT = b"a,0,2,b,3,q,1,l,o,4,7,8,c,9,01,02"

_TIMEOUT = 20
_MAX_HASHCASH_ZEROS = 5  # 6 já custaria perto de 1 min num mini PC

CODE_HASHCASH = "HASHCASH_NOT_FOUND"
CODE_MAINTENANCE = "SYSTEM_MAINTENANCE"
CODE_MOVED = "AUDIENCE_BLOCKED"
CODE_NOT_EASY = "CUSTOMER_NOT_FOUND"
CODES_REFUSED = {"INVALID_PASSWORD", "CUSTOMER_IS_BLACKLISTED_LOGIN"}


class VivoEasyApiError(Exception):
    """Erro da API; `code` é o código do servidor, quando ele manda um."""

    def __init__(self, message: str, code: str | None = None, status: int = 0) -> None:
        """Guarda a mensagem, o código e o status HTTP."""
        super().__init__(message)
        self.code = code
        self.status = status


class VivoEasyApiCommunicationError(VivoEasyApiError):
    """Sem resposta: rede, timeout ou manutenção."""


class VivoEasyApiBlockedError(VivoEasyApiError):
    """Tentar de novo não adianta: linha fora do Easy ou versão do app recusada."""


class VivoEasyApiAuthenticationError(VivoEasyApiError):
    """Login recusado ou sessão expirada."""


def normalize_msisdn(value: str) -> str | None:
    """DDD + 9 dígitos, sem o 55, como o app manda. None se não for celular."""
    digits = "".join(c for c in value if c.isdigit())
    if len(digits) == 13 and digits.startswith("55"):
        digits = digits[2:]
    return digits if len(digits) == 11 else None


def generate_hash(password: str) -> str:
    """SecurityUtils.generateHash: PBKDF2-HMAC-SHA1 em hexadecimal."""
    return hashlib.pbkdf2_hmac("sha1", password.encode(), _PWD_SALT, 1000, 64).hex()


def solve_hashcash(challenge: str) -> str:
    """Acha i tal que sha256("<desafio>:<i>") comece com n zeros (desafio = "n:...")."""
    try:
        zeros = int(challenge.split(":")[0])
    except ValueError as err:
        msg = "desafio hashcash em formato desconhecido"
        raise VivoEasyApiError(msg) from err
    if zeros > _MAX_HASHCASH_ZEROS:
        msg = f"desafio hashcash difícil demais ({zeros} zeros)"
        raise VivoEasyApiError(msg)
    target = "0" * zeros
    i = 0
    while True:
        candidate = f"{challenge}:{i}"
        if hashlib.sha256(candidate.encode()).hexdigest().startswith(target):
            return candidate
        i += 1


class VivoEasyApiClient:
    """Sessão de uma linha. Não é seguro para chamadas em paralelo."""

    def __init__(
        self,
        msisdn: str,
        password_hash: str,
        session: aiohttp.ClientSession,
        device_id: str,
    ) -> None:
        """`msisdn` já normalizado, senha já em hash, `device_id` fixo por linha."""
        self.msisdn = msisdn
        self._password_hash = password_hash
        self._session = session
        self._device_id = device_id
        self._token = ""
        self._uid = ""
        self._circle: dict[str, str] = {}
        self.must_migrate = False

    @property
    def logged_in(self) -> bool:
        """Já tem token de uma sessão."""
        return bool(self._token and self._uid)

    def _headers(self) -> dict[str, str]:
        headers = {
            "X-Organization-Slug": "vivo",
            "X-Application-Key": APPLICATION_KEY,
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "ANDROID",
            "x-app-os": "ANDROID",
            "x-app-device": "Home Assistant",
            "x-app-version": APP_VERSION,
            **self._circle,
        }
        if self.logged_in:
            session = base64.b64encode(f"{self._uid}:{self._token}".encode()).decode()
            headers["authorization"] = f"Bearer {session}"
            headers["x-uid"] = self._uid
        return headers

    async def async_login(self, *, auto: bool = False) -> None:
        """Entra com número e senha. `auto` é o login silencioso do app."""
        self._token = self._uid = ""
        self._circle = {}
        try:
            body = await self._request(
                "POST",
                f"authenticate?isAutoLogin={str(auto).lower()}",
                json={
                    "msisdn": self.msisdn,
                    "password": self._password_hash,
                    "deviceId": hashlib.sha1(self._device_id.encode())
                    .hexdigest()
                    .upper(),
                    "deviceToken": "NO_VALUE",
                },
                headers={
                    "x-device-brand": "Home Assistant",
                    "x-device-manufacturer": "Home Assistant",
                    "x-device-model": "Home Assistant",
                    "x-device-fingerPrint": "Home Assistant",
                    "x-device-userAgent": "Home Assistant",
                    "x-device-uuid": self._device_id,
                    # Constante do app, que não lê o MAC de verdade.
                    "x-device-wifiMacAddress": "02:00:00:00:00:00",
                },
            )
        except VivoEasyApiError as err:
            # Só é recusa o que o servidor chama de recusa, ou um 4xx sem explicação
            # (insistir com a senha errada pode bloquear a conta). O resto passa.
            sem_motivo = err.code is None and 400 <= err.status < 500
            if type(err) is VivoEasyApiError and (
                err.code in CODES_REFUSED or (sem_motivo and err.status != 429)
            ):
                raise VivoEasyApiAuthenticationError(str(err), err.code) from err
            raise
        if not self.logged_in:
            msg = "o login respondeu sem x-uid/x-access-token"
            raise VivoEasyApiAuthenticationError(msg)
        self.must_migrate = bool(isinstance(body, dict) and body.get("mustMigrateSoon"))

    async def async_get(self, path: str) -> Any:
        """GET autenticado."""
        return await self._request("GET", path)

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        hashcash: dict[str, str] = {}
        while True:
            status, body, challenge = await self._send(
                method, path, json, {**self._headers(), **(headers or {}), **hashcash}
            )
            error = body if status >= 400 and isinstance(body, dict) else {}
            code = error.get("code")
            if code == CODE_HASHCASH:
                challenge = challenge or error.get("detail")
            if challenge and not hashcash:
                solved = await asyncio.to_thread(solve_hashcash, challenge)
                hashcash = {"x-hashcash": solved}
                continue
            if status < 400:
                return body
            break

        text = next(
            (error[k] for k in ("text", "title", "message", "code") if error.get(k)),
            f"HTTP {status}",
        )
        if code == CODE_MAINTENANCE:
            raise VivoEasyApiCommunicationError(text, code)
        if code in (CODE_MOVED, CODE_NOT_EASY):
            raise VivoEasyApiBlockedError(text, code)
        if status == 403 and not code:
            msg = f"o servidor recusou a versão {APP_VERSION} do app ({text})"
            raise VivoEasyApiBlockedError(msg)
        if status == 401:
            raise VivoEasyApiAuthenticationError(text, code)
        raise VivoEasyApiError(text, code, status)

    async def _send(
        self,
        method: str,
        path: str,
        json: dict[str, Any] | None,
        headers: dict[str, str],
    ) -> tuple[int, Any, str | None]:
        """Uma ida ao servidor: (status, corpo, desafio) e troca do token."""
        try:
            async with (
                asyncio.timeout(_TIMEOUT),
                self._session.request(
                    method, f"{BASE_URL}/{path}", headers=headers, json=json
                ) as resp,
            ):
                try:
                    body = await resp.json(content_type=None)
                except ValueError:
                    body = None
        except (TimeoutError, aiohttp.ClientError) as err:
            msg = f"sem resposta do Vivo Easy ({type(err).__name__})"
            raise VivoEasyApiCommunicationError(msg) from err

        self._uid = resp.headers.get("x-uid") or self._uid
        self._token = resp.headers.get("x-access-token") or self._token
        if path.startswith("authenticate"):
            if circle := resp.headers.get("x-circle-id"):
                self._circle = {"x-circle-id": circle}
        LOGGER.debug(
            "%s %s -> %s %s (id %s)",
            method,
            path.replace(self.msisdn, "<linha>"),
            resp.status,
            body.get("code", "")
            if resp.status >= 400 and isinstance(body, dict)
            else "",
            resp.headers.get("x-easy-request-id"),
        )
        return resp.status, body, resp.headers.get("x-hashcash")
