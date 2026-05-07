from __future__ import annotations

from typing import Protocol

from cloud_entrypoints.models import ProviderResult


class CollectorError(RuntimeError):
    """Raised when a provider collector cannot run."""


class Collector(Protocol):
    def collect(self) -> ProviderResult:
        """Return provider entrypoints and non-fatal warnings."""

