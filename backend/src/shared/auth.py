"""Authentication helpers extracting caller identity from Cognito JWT claims."""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from typing import Any

from src.shared.clock import Clock, SystemClock
from src.shared.config import Settings
from src.shared.errors import UnauthorizedError

LOCAL_TOKEN_PREFIX = "local."


@dataclass(frozen=True)
class AuthenticatedUser:
    """Validated caller identity derived from Cognito JWT or local dev token."""

    user_id: str
    email: str | None = None
    display_name: str | None = None


def _get_header_case_insensitive(headers: dict[str, Any] | None, name: str) -> str | None:
    if not isinstance(headers, dict):
        return None
    target = name.lower()
    for key, value in headers.items():
        if str(key).lower() == target and isinstance(value, str):
            return value
    return None


def _decode_local_token(token: str, clock: Clock) -> AuthenticatedUser:
    if not token.startswith(LOCAL_TOKEN_PREFIX):
        raise UnauthorizedError("Invalid authentication token.")
    encoded = token.removeprefix(LOCAL_TOKEN_PREFIX)
    if not encoded:
        raise UnauthorizedError("Invalid authentication token.")

    padding = "=" * (-len(encoded) % 4)
    try:
        raw_json = base64.urlsafe_b64decode(f"{encoded}{padding}").decode("utf-8")
        claims = json.loads(raw_json)
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise UnauthorizedError("Malformed authentication token.") from exc

    if not isinstance(claims, dict):
        raise UnauthorizedError("Malformed authentication token.")

    sub = claims.get("sub")
    if not isinstance(sub, str) or not sub.strip():
        raise UnauthorizedError("Authentication token missing subject.")

    exp = claims.get("exp")
    if isinstance(exp, int | float) and clock.utc_now().timestamp() >= float(exp):
        raise UnauthorizedError("Authentication token has expired.")

    email = claims.get("email")
    name = claims.get("name")
    return AuthenticatedUser(
        user_id=sub.strip(),
        email=email.strip().lower() if isinstance(email, str) and email.strip() else None,
        display_name=name.strip() if isinstance(name, str) and name.strip() else None,
    )


def extract_authenticated_user(
    event: dict[str, Any],
    *,
    settings: Settings,
    clock: Clock | None = None,
) -> AuthenticatedUser:
    """Extract verified caller identity from API Gateway JWT claims or local dev token."""
    resolved_clock = clock or SystemClock()

    request_context = event.get("requestContext")
    if isinstance(request_context, dict):
        authorizer = request_context.get("authorizer")
        if isinstance(authorizer, dict):
            jwt_data = authorizer.get("jwt")
            if isinstance(jwt_data, dict):
                claims = jwt_data.get("claims")
                if isinstance(claims, dict):
                    sub = claims.get("sub")
                    if isinstance(sub, str) and sub.strip():
                        email = claims.get("email")
                        name = claims.get("name")
                        return AuthenticatedUser(
                            user_id=sub.strip(),
                            email=(
                                email.strip().lower()
                                if isinstance(email, str) and email.strip()
                                else None
                            ),
                            display_name=(
                                name.strip() if isinstance(name, str) and name.strip() else None
                            ),
                        )

    if settings.app_env == "local" and settings.allow_local_auth_bypass:
        auth_header = _get_header_case_insensitive(event.get("headers"), "Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            bearer = auth_header.removeprefix("Bearer ").strip()
            return _decode_local_token(bearer, resolved_clock)

    raise UnauthorizedError("Authentication required.")
