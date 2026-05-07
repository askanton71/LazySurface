from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class EntryPoint:
    provider: str
    service: str
    type: str
    value: str
    region: str | None = None
    resource_id: str | None = None
    name: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ProviderResult:
    entries: list[EntryPoint] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

