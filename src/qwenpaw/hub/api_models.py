# -*- coding: utf-8 -*-
"""Validated request models for QwenPaw Hub APIs."""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qsl, urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .config import HubConfig
from .user_profile import HubUserProfile


class RuntimeCreateBody(BaseModel):
    """Request body for a new managed runtime."""

    model_config = ConfigDict(extra="forbid")

    runtime_id: str = Field(min_length=1, max_length=64)
    metadata: dict[str, Any] = Field(default_factory=dict)
    auto_start: bool = False


class DockerImagePullBody(BaseModel):
    """Request an asynchronous Docker image pull."""

    reference: str = Field(min_length=1, max_length=512)


class CredentialsBody(BaseModel):
    """Login or bootstrap registration credentials."""

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=8, max_length=1024)
    invite_code: str | None = Field(default=None, max_length=128)


class AdminUserCreateBody(CredentialsBody):
    """Administrator request for a managed account."""

    role: str = "user"


class AdminUserPatchBody(BaseModel):
    """Administrator changes that invalidate existing user tokens."""

    role: str | None = None
    disabled: bool | None = None
    profile: HubUserProfile | None = None


class PasswordChangeBody(BaseModel):
    """Authenticated password replacement request."""

    new_password: str = Field(min_length=8, max_length=1024)


class MobileEntryBody(BaseModel):
    """Cloudflare pairing URL used by the stable Hub mobile entry."""

    model_config = ConfigDict(extra="forbid")

    entry_url: str = Field(min_length=1, max_length=2048)

    @field_validator("entry_url")
    @classmethod
    def validate_entry_url(cls, value: str) -> str:
        """Accept only complete Cloudflare bridge pairing URLs."""
        if any(
            character.isspace()
            or ord(character) < 32
            or 127 <= ord(character) <= 159
            for character in value
        ):
            raise ValueError(
                "entry_url must not contain whitespace or control characters",
            )
        try:
            parsed = urlsplit(value)
            hostname = parsed.hostname
        except ValueError as exc:
            raise ValueError("entry_url must be a valid URL") from exc
        suffix = ".trycloudflare.com"
        subdomain = (
            hostname[: -len(suffix)]
            if hostname and hostname.endswith(suffix)
            else ""
        )
        if (
            parsed.scheme != "https"
            or not hostname
            or not subdomain
            or any(not label for label in subdomain.split("."))
        ):
            raise ValueError("entry_url must use an https Cloudflare tunnel hostname")
        if (
            parsed.username is not None
            or parsed.password is not None
            or "@" in parsed.netloc
        ):
            raise ValueError("entry_url must not contain userinfo")
        try:
            port = parsed.port
        except ValueError as exc:
            raise ValueError("entry_url must not contain a port") from exc
        if port is not None or ":" in parsed.netloc:
            raise ValueError("entry_url must not contain a port")
        if "#" in value:
            raise ValueError("entry_url must not contain a fragment")
        if parsed.path != "/m/bridge":
            raise ValueError("entry_url path must be /m/bridge")
        try:
            query = parse_qsl(
                parsed.query,
                keep_blank_values=True,
                strict_parsing=True,
            )
        except ValueError as exc:
            raise ValueError("entry_url query is invalid") from exc
        names = [name for name, _ in query]
        if (
            len(query) != 2
            or set(names) != {"sid", "code"}
            or any(not item_value for _, item_value in query)
        ):
            raise ValueError(
                "entry_url query must contain one non-empty sid and code",
            )
        return value


class HubSettingsBody(BaseModel):
    """Atomic administrator update for the complete Hub configuration."""

    revision: int = Field(ge=1)
    config: HubConfig


class CredentialBody(BaseModel):
    """Tenant-scoped credential write without a plaintext read endpoint."""

    scope: str = "tenant"
    name: str = Field(min_length=1, max_length=128)
    value: str = Field(min_length=1, max_length=65536)
