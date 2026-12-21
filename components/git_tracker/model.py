"""Immutable Git data shared by discovery, selection and reporting."""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from urllib.parse import urlsplit


class SourceKind(StrEnum):
    PACKAGE = "packages"
    EXTERNAL = "external_components"
    LOCAL = "local"
    SELF = "self"


@dataclass(frozen=True)
class Source:
    url: str
    ref: str | None
    kind: SourceKind = SourceKind.PACKAGE
    repo: Path | None = None

    @property
    def local_tracker(self):
        return self.kind == SourceKind.SELF and self.repo is not None and self.url == self.repo.as_uri()

    @property
    def identity(self):
        return repository_id(self.url), self.ref


@dataclass(frozen=True)
class Revision:
    sha: str
    tag: str | None = None
    dirty: bool = False


def repository_id(url):
    """Compare Git URLs without changing the original cache key."""
    parsed = urlsplit(url)
    host = parsed.netloc.rpartition("@")[2].lower()
    path = parsed.path.rstrip("/")
    if parsed.scheme in ("https", "http"):
        path = path.removesuffix(".git")
    return parsed.scheme, host, path, parsed.query


@dataclass(frozen=True)
class Snapshot:
    source: Source
    revision: Revision


def log_repository(url):
    """Keep the host and repository, excluding userinfo, query and local paths."""
    parsed = urlsplit(url)
    path = parsed.path.rstrip("/")
    if parsed.scheme == "file":
        return path.rsplit("/", 1)[-1]
    host = parsed.netloc.rpartition("@")[2]
    return host + path.removesuffix(".git")
