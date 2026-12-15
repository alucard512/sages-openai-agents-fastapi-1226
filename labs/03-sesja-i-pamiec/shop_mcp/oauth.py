#!/usr/bin/env python3

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from mcp.server.auth.provider import (
    AccessToken, AuthorizationCode, AuthorizationParams, OAuthAuthorizationServerProvider, RefreshToken,
    RegistrationError, TokenError,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken

from db import now
from shop_mcp.auth import access_token_for
from shop_mcp.identity import ShopContext
from shop_mcp.tokens import OAUTH, OAUTH_ACCESS_TTL, REFRESH, SCOPE

REQUEST_TTL = timedelta(minutes=10)  # czas na kliknięcie zgody
CODE_TTL = timedelta(minutes=5)


def _later(ttl: timedelta) -> str:
    return (datetime.now(timezone.utc) + ttl).isoformat(timespec="microseconds")


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class ShopAuthProvider(OAuthAuthorizationServerProvider[AuthorizationCode, RefreshToken, AccessToken]):
    """Serwer autoryzacji OAuth 2.1 (kod + PKCE + dynamiczna rejestracja klienta) oparty o SQLite.

    SDK wystawia trasy /authorize, /token, /register, /revoke i metadane; tu jest tylko persystencja i decyzja,
    kto ma prawo wydać zgodę: /authorize przekierowuje na ekran zgody (router.py), który korzysta z cookie sesji
    sklepu, więc kod i tokeny są zawsze powiązane z zalogowanym użytkownikiem, a nie z danymi z żądania.
    """

    def __init__(self, shop: ShopContext) -> None:
        self.shop = shop

    # --- klienci (DCR) ---
    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        with self.shop.svc.db.connect() as conn:
            row = conn.execute("SELECT client_info_json FROM mcp_oauth_clients WHERE client_id = ?", (client_id,)).fetchone()
        return OAuthClientInformationFull.model_validate_json(row["client_info_json"]) if row else None

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        for uri in client_info.redirect_uris or []:
            parsed = urlparse(str(uri))
            if parsed.scheme != "http" or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
                raise RegistrationError("invalid_redirect_uri", "Dozwolone tylko adresy zwrotne http://localhost lub 127.0.0.1.")
        with self.shop.svc.db.connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO mcp_oauth_clients (client_id, client_info_json, created_at) VALUES (?, ?, ?)",
                (client_info.client_id, client_info.model_dump_json(), now()),
            )

    # --- żądanie autoryzacji -> ekran zgody ---
    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        req_id = secrets.token_urlsafe(24)
        with self.shop.svc.db.connect() as conn:
            conn.execute(
                "INSERT INTO mcp_oauth_requests (req_id, client_id, params_json, expires_at) VALUES (?, ?, ?, ?)",
                (req_id, client.client_id, params.model_dump_json(), _later(REQUEST_TTL)),
            )
        return f"{self.shop.public_url}/mcp-consent?req={req_id}"

    def load_request(self, req_id: str) -> tuple[OAuthClientInformationFull, AuthorizationParams] | None:
        """Oczekujące żądanie autoryzacji (niewygasłe) dla ekranu zgody."""
        with self.shop.svc.db.connect() as conn:
            row = conn.execute("SELECT * FROM mcp_oauth_requests WHERE req_id = ?", (req_id,)).fetchone()
            client = conn.execute(
                "SELECT client_info_json FROM mcp_oauth_clients WHERE client_id = ?", (row["client_id"],)
            ).fetchone() if row else None
        if row is None or client is None or row["expires_at"] <= now():
            return None
        return (
            OAuthClientInformationFull.model_validate_json(client["client_info_json"]),
            AuthorizationParams.model_validate_json(row["params_json"]),
        )

    def grant(self, req_id: str, user_id: int) -> str | None:
        """Zgoda użytkownika: jednorazowy kod autoryzacyjny powiązany z user_id. Zwraca kod albo None."""
        loaded = self.load_request(req_id)
        if loaded is None:
            return None
        client, params = loaded
        code = secrets.token_urlsafe(32)
        with self.shop.svc.db.connect() as conn:
            conn.execute("DELETE FROM mcp_oauth_requests WHERE req_id = ?", (req_id,))
            conn.execute(
                "INSERT INTO mcp_oauth_codes (code_hash, client_id, user_id, params_json, expires_at) VALUES (?, ?, ?, ?, ?)",
                (_hash(code), client.client_id, user_id, params.model_dump_json(), _later(CODE_TTL)),
            )
        return code

    def deny(self, req_id: str) -> None:
        with self.shop.svc.db.connect() as conn:
            conn.execute("DELETE FROM mcp_oauth_requests WHERE req_id = ?", (req_id,))

    # --- kod -> tokeny ---
    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> AuthorizationCode | None:
        with self.shop.svc.db.connect() as conn:
            row = conn.execute("SELECT * FROM mcp_oauth_codes WHERE code_hash = ?", (_hash(authorization_code),)).fetchone()
        if row is None or row["client_id"] != client.client_id or row["used_at"] or row["expires_at"] <= now():
            return None
        params = AuthorizationParams.model_validate_json(row["params_json"])
        return AuthorizationCode(
            code=authorization_code, scopes=params.scopes or [SCOPE],
            expires_at=datetime.fromisoformat(row["expires_at"]).timestamp(), client_id=client.client_id,
            code_challenge=params.code_challenge, redirect_uri=params.redirect_uri,
            redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly, resource=params.resource,
            subject=str(row["user_id"]),
        )

    def _issue(self, user_id: int, client_id: str) -> OAuthToken:
        access, _ = self.shop.tokens.create(user_id, OAUTH, name="OAuth", client_id=client_id)
        refresh, _ = self.shop.tokens.create(user_id, REFRESH, name="OAuth (odświeżanie)", client_id=client_id)
        return OAuthToken(
            access_token=access, token_type="Bearer", expires_in=int(OAUTH_ACCESS_TTL.total_seconds()),
            refresh_token=refresh, scope=SCOPE,
        )

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode
    ) -> OAuthToken:
        with self.shop.svc.db.connect() as conn:
            # Jednorazowość: tylko pierwsza wymiana kodu przechodzi (UPDATE ... WHERE used_at IS NULL).
            cur = conn.execute(
                "UPDATE mcp_oauth_codes SET used_at = ? WHERE code_hash = ? AND used_at IS NULL",
                (now(), _hash(authorization_code.code)),
            )
        if cur.rowcount != 1 or authorization_code.subject is None:
            raise TokenError("invalid_grant", "Kod autoryzacyjny został już użyty.")
        return self._issue(int(authorization_code.subject), client.client_id)

    # --- odświeżanie ---
    async def load_refresh_token(self, client: OAuthClientInformationFull, refresh_token: str) -> RefreshToken | None:
        row = self.shop.tokens.verify(refresh_token, kinds=(REFRESH,))
        if row is None or row["client_id"] != client.client_id:
            return None
        return RefreshToken(
            token=refresh_token, client_id=client.client_id, scopes=row["scopes"].split(),
            expires_at=int(datetime.fromisoformat(row["expires_at"]).timestamp()), subject=str(row["user_id"]),
        )

    async def exchange_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: RefreshToken, scopes: list[str]
    ) -> OAuthToken:
        if refresh_token.subject is None:
            raise TokenError("invalid_grant", "Nieprawidłowy token odświeżania.")
        self.shop.tokens.revoke_plain(refresh_token.token)  # rotacja: stary token odświeżania przestaje działać
        return self._issue(int(refresh_token.subject), client.client_id)

    # --- weryfikacja i unieważnianie ---
    async def load_access_token(self, token: str) -> AccessToken | None:
        return access_token_for(self.shop, token)

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        self.shop.tokens.revoke_plain(token.token)


def csrf_token(session_token: str, req_id: str) -> str:
    """Token CSRF ekranu zgody: powiązany z sesją i żądaniem (atakujący nie zna cookie sesji)."""
    return hashlib.sha256(f"csrf:{session_token}:{req_id}".encode()).hexdigest()

