"""Private local configuration, separate from task files, public DTOs and exports."""

import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Final
from uuid import UUID, uuid4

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
    def __init__(self, root: Path) -> None:
        self.path: Final[Path] = root / "providers.json"
        try:
            self.records: Registry = Registry.model_validate_json(self.path.read_bytes())
        except FileNotFoundError:
            self.records = Registry()
        except ValidationError:
            raise ValueError("Invalid provider configuration") from None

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
                temporary.write(data.encode())
                temporary.close()
                temp_path.replace(self.path)
            finally:
                temp_path.unlink(missing_ok=True)
        self.records = records
