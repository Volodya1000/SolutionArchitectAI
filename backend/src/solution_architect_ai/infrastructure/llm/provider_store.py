"""Private local configuration, separate from task files, public DTOs and exports."""

import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Final
from uuid import UUID, uuid4

from cryptography.fernet import Fernet, InvalidToken
from pydantic import BaseModel, Field, ValidationError

from solution_architect_ai.application.models.inbound.providers import (
    NewProvider,
    ProviderCatalog,
    SavedProvider,
)


class Entry(NewProvider):
    id: UUID

    def public(self) -> SavedProvider:
        return SavedProvider(id=self.id, name=self.name, base_url=self.base_url, model=self.model)


class Registry(BaseModel):
    active_id: UUID | None = None
    providers: tuple[Entry, ...] = Field(default=(), max_length=32)


class LocalProviderStore:
    def __init__(self, root: Path, key_root: Path) -> None:
        self.key_path: Final[Path] = key_root / "provider.key"
        self.path: Final[Path] = root / "providers.json"
        self.records: Registry = self._load()

    def _load(self) -> Registry:
        if not self.path.exists():
            return Registry()
        raw: bytes = self.path.read_bytes()
        try:
            if not self.key_path.exists() and raw.lstrip().startswith(b"{"):
                # Upgrade the previous local format only after validating the complete record.
                legacy: Registry = Registry.model_validate_json(raw)
                self._save(legacy)
                return legacy
            return Registry.model_validate_json(Fernet(self.key_path.read_bytes()).decrypt(raw))
        except (InvalidToken, ValidationError, ValueError, FileNotFoundError):
            raise ValueError("Provider registry or encryption key unavailable") from None

    def _encrypt(self, data: bytes) -> bytes:
        if not self.key_path.exists():
            if self.path.exists() and not self.path.read_bytes().lstrip().startswith(b"{"):
                raise OSError("Provider key unavailable")
            with self.key_path.open("xb") as key:
                self.key_path.chmod(0o600)
                key.write(Fernet.generate_key())
        return Fernet(self.key_path.read_bytes()).encrypt(data)

    def selected(self) -> Entry | None:
        if self.records.active_id is None:
            return None
        return self._find(self.records.active_id)

    def catalog(self) -> ProviderCatalog:
        return ProviderCatalog(
            active_id=self.records.active_id,
            providers=tuple(entry.public() for entry in self.records.providers),
        )

    def _find(self, provider_id: UUID) -> Entry:
        item: Entry
        for item in self.records.providers:
            if item.id == provider_id:
                return item
        raise ValueError("unknown_provider")

    def add(self, command: NewProvider) -> None:
        if any(row.name.casefold() == command.name.casefold() for row in self.records.providers):
            raise ValueError("duplicate_provider")
        new: Entry = Entry(id=uuid4(), **command.model_dump())
        self._save(
            Registry(active_id=self.records.active_id, providers=(*self.records.providers, new))
        )

    def select(self, provider_id: UUID | None) -> None:
        if provider_id is not None:
            self._find(provider_id)
        self._save(Registry(active_id=provider_id, providers=self.records.providers))

    def remove(self, provider_id: UUID) -> None:
        self._find(provider_id)
        if self.records.active_id == provider_id:
            raise ValueError("active_provider")
        self._save(
            Registry(
                active_id=self.records.active_id,
                providers=tuple(row for row in self.records.providers if row.id != provider_id),
            )
        )

    def _save(self, records: Registry) -> None:
        # NamedTemporaryFile creates a private file on the same volume for atomic replacement.
        data: str = json.dumps(
            {
                "active_id": str(records.active_id) if records.active_id else None,
                "providers": [
                    {
                        **row.public().model_dump(mode="json"),
                        "api_key": row.api_key.get_secret_value(),
                    }
                    for row in records.providers
                ],
            }
        )
        with NamedTemporaryFile(dir=self.path.parent, delete=False) as temporary:
            temp_path: Path = Path(temporary.name)
            try:
                temporary.write(self._encrypt(data.encode()))
                temporary.close()
                temp_path.replace(self.path)
            finally:
                temp_path.unlink(missing_ok=True)
        self.records = records
