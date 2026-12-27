from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote


@dataclass(frozen=True)
class Scope:
    """Where a runner is registered: an organization, or a single repository."""

    owner: str
    repo: str | None = None

    @classmethod
    def parse(cls, value: str) -> Scope:
        owner, _, repo = value.partition("/")
        return cls(owner, repo or None)

    def __str__(self) -> str:
        return f"{self.owner}/{self.repo}" if self.repo else self.owner

    @property
    def api_path(self) -> str:
        if self.repo:
            return f"/repos/{quote(self.owner)}/{quote(self.repo)}"
        return f"/orgs/{quote(self.owner)}"
