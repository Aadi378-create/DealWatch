import json
from pathlib import Path
from typing import Protocol

from .model import Offer, Scope, Snapshot, label


class ProviderError(Exception):
    def __init__(self, message, retry_after_seconds=0):
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class Provider(Protocol):
    source: str

    def fetch(self, scope: Scope) -> Snapshot:
        """Fetch a complete, successful snapshot for the exact watch context."""


class FileProvider:
    """Read a complete, normalized snapshot export supplied by the operator."""

    def __init__(self, path: Path, source="simulated"):
        self.path = path
        self.source = label(source, "source")

    def fetch(self, scope):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            candidates = [
                entry for entry in data if Scope(**entry["scope"]) == scope
            ]
            if len(candidates) != 1:
                raise ValueError("Expected exactly one snapshot for this provider, outlet and context")
            entry = candidates[0]
            return Snapshot(
                scope, entry["observed_at"],
                tuple(Offer.from_dict(offer) for offer in entry["offers"]),
            )
        except (OSError, TypeError, ValueError, KeyError, AttributeError) as error:
            raise ProviderError("Price feed is unavailable or invalid") from error
