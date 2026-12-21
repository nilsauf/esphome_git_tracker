"""Immutable Git data shared by discovery, selection and reporting."""

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from urllib.parse import unquote, urlsplit


class SourceKind(StrEnum):
    PACKAGE = "packages"
    EXTERNAL = "external_components"
    LOCAL = "local"
    SELF = "self"


@dataclass(frozen=True)
class RepositoryIdentity:
    """Canonical identity for comparison, with safe names for each output."""

    scheme: str
    host: str
    path: str = field(repr=False)
    query: str = field(repr=False)

    @classmethod
    def from_url(cls, url: str):
        parsed = urlsplit(url)
        path = parsed.path.rstrip("/")
        if parsed.scheme in ("https", "http"):
            path = path.removesuffix(".git")
        return cls(parsed.scheme, parsed.netloc.rpartition("@")[2].lower(), path, parsed.query)

    @property
    def log_name(self):
        if self.scheme == "file":
            return self.path.rsplit("/", 1)[-1]
        return self.host + self.path.removesuffix(".git")

    @property
    def _namespace(self):
        path = unquote(self.path).strip("/")
        if self.scheme == "file":
            path = path.rsplit("/", 1)[-1]
        return path.removesuffix(".git")

    @property
    def display_name(self):
        return self._namespace.replace("/", "⁄")

    def matches(self, rule: str) -> bool:
        if "://" in rule:
            return self == RepositoryIdentity.from_url(rule)
        return rule.strip("/").removesuffix(".git") == self._namespace


@dataclass(frozen=True)
class Source:
    url: str = field(repr=False)
    ref: str | None
    kind: SourceKind = SourceKind.PACKAGE
    repo: Path | None = field(default=None, repr=False)
    repository: RepositoryIdentity = field(init=False, compare=False)

    def __post_init__(self):
        # Preserve the unmodified URL for ESPHome's cache and explicit selectors.
        object.__setattr__(self, "repository", RepositoryIdentity.from_url(self.url))

    @property
    def local_tracker(self):
        return self.kind == SourceKind.SELF and self.repo is not None and self.url == self.repo.as_uri()

    @property
    def log_name(self):
        return f"{self.repository.log_name}@{self.ref or 'HEAD'}"

    @property
    def identity(self):
        return self.repository, self.ref


@dataclass(frozen=True)
class Revision:
    sha: str
    short_sha: str
    tag: str | None = None
    dirty: bool = False


@dataclass(frozen=True)
class Snapshot:
    source: Source
    revision: Revision
