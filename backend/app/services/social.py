"""Server-side verification of Google / Facebook tokens obtained by the mobile SDKs.

The app never sends us "I am user X": it sends a token signed by the provider and we
check signature, audience (our client id / app id) and expiry ourselves.
"""

import asyncio
from dataclasses import dataclass
from typing import Literal, Protocol

import httpx
import jwt

from app.core.config import settings
from app.core.errors import AppError

Provider = Literal["google", "facebook"]

GOOGLE_CERTS_URL = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUERS = ("accounts.google.com", "https://accounts.google.com")
FACEBOOK_GRAPH = "https://graph.facebook.com/v19.0"


@dataclass(frozen=True)
class SocialIdentity:
    provider: Provider
    uid: str
    email: str | None
    email_verified: bool
    name: str | None


class SocialVerifier(Protocol):
    async def verify(self, provider: Provider, token: str) -> SocialIdentity: ...


def _invalid(provider: str) -> AppError:
    return AppError(401, "invalid_social_token", f"The {provider} token could not be verified")


class ProviderVerifier:
    def __init__(self) -> None:
        self._google_keys = jwt.PyJWKClient(GOOGLE_CERTS_URL, cache_keys=True)

    async def verify(self, provider: Provider, token: str) -> SocialIdentity:
        if provider == "google":
            return await self._google(token)
        return await self._facebook(token)

    async def _google(self, id_token: str) -> SocialIdentity:
        if not settings.google_client_ids:
            raise AppError(503, "provider_disabled", "Google sign-in is not configured")
        try:
            key = await asyncio.to_thread(self._google_keys.get_signing_key_from_jwt, id_token)
            claims = jwt.decode(
                id_token,
                key.key,
                algorithms=["RS256"],
                audience=settings.google_client_ids,
                options={"require": ["sub", "exp", "iss", "aud"]},
            )
        except jwt.PyJWTError as exc:
            raise _invalid("Google") from exc
        if claims.get("iss") not in GOOGLE_ISSUERS:
            raise _invalid("Google")
        return SocialIdentity(
            provider="google",
            uid=claims["sub"],
            email=claims.get("email"),
            email_verified=bool(claims.get("email_verified")),
            name=claims.get("name"),
        )

    async def _facebook(self, access_token: str) -> SocialIdentity:
        if not settings.facebook_app_id or not settings.facebook_app_secret:
            raise AppError(503, "provider_disabled", "Facebook sign-in is not configured")
        app_token = f"{settings.facebook_app_id}|{settings.facebook_app_secret}"
        async with httpx.AsyncClient(timeout=10) as http:
            debug = await http.get(
                f"{FACEBOOK_GRAPH}/debug_token",
                params={"input_token": access_token, "access_token": app_token},
            )
            data = debug.json().get("data", {}) if debug.status_code == 200 else {}
            if not data.get("is_valid") or data.get("app_id") != settings.facebook_app_id:
                raise _invalid("Facebook")
            me = await http.get(
                f"{FACEBOOK_GRAPH}/me",
                params={"fields": "id,name,email", "access_token": access_token},
            )
        if me.status_code != 200:
            raise _invalid("Facebook")
        profile = me.json()
        if profile.get("id") != data.get("user_id"):
            raise _invalid("Facebook")
        # Facebook only returns e-mails it has confirmed.
        return SocialIdentity(
            provider="facebook",
            uid=profile["id"],
            email=profile.get("email"),
            email_verified=profile.get("email") is not None,
            name=profile.get("name"),
        )


_verifier: SocialVerifier | None = None


def get_social_verifier() -> SocialVerifier:
    global _verifier
    if _verifier is None:
        _verifier = ProviderVerifier()
    return _verifier
