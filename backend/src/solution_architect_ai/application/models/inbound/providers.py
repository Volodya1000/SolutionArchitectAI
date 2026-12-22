import re
from ipaddress import ip_address
from typing import ClassVar
from urllib.parse import SplitResult, urlsplit
from uuid import UUID

from pydantic import ConfigDict, Field, SecretStr, field_validator

from solution_architect_ai.application.models.dto import DTO


class ProviderDetails(DTO):
    name: str = Field(min_length=1, max_length=64)
    base_url: str = Field(min_length=1, max_length=512)
    model: str = Field(min_length=1, max_length=160, pattern=r"^[a-zA-Z0-9](?:[a-zA-Z0-9_.:-]|/)*$")


class ProviderConnection(DTO):
    base_url: str = Field(min_length=1, max_length=512)
    model_config: ClassVar[ConfigDict] = ConfigDict(
        hide_input_in_errors=True, str_strip_whitespace=True
    )
    api_key: SecretStr = Field(repr=False)

    @field_validator("api_key")
    @classmethod
    def validate_key(cls, value: SecretStr) -> SecretStr:
        key: str = value.get_secret_value()
        if not re.fullmatch(r"[!-~]{1,4096}", key) or key == "local-no-external-key":
            raise ValueError("invalid_api_key")
        return value

    @field_validator("base_url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        url: SplitResult = urlsplit(value)
        host: str = url.hostname or ""
        if (
            url.scheme != "https"
            or not host
            or url.username is not None
            or url.port == 0
            or re.search(r"[\\?#\s\x00-\x1f]", value)
        ):
            raise ValueError("invalid_base_url")
        if (
            not re.fullmatch(r"(?:/[a-zA-Z0-9._~-]+)*/?", url.path)
            or ".." in url.path.split("/")
            or "." in url.path.split("/")
            or url.path.rstrip("/").endswith(("/chat/completions", "/responses"))
        ):
            raise ValueError("invalid_base_url")
        validate_hostname(host)
        return value.rstrip("/")


def validate_hostname(host: str) -> None:
    try:
        if ip_address(host).is_global:
            return
    except ValueError:
        if re.fullmatch(r"(?:[a-z0-9][a-z0-9-]*\.)+[a-z][a-z0-9-]*", host) and not host.endswith(
            (".localhost", ".local", ".internal")
        ):
            return
    raise ValueError("invalid_hostname")


class NewProvider(ProviderConnection, ProviderDetails):
    pass


class SavedProvider(ProviderDetails):
    id: UUID


class ProviderCatalog(DTO):
    active_id: UUID | None
    providers: tuple[SavedProvider, ...]


class SelectProvider(DTO):
    id: UUID | None
    expected_active_id: UUID | None
