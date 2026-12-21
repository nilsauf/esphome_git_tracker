"""Select and name sensors once. No filesystem, ESPHome or logging dependencies."""

from collections import Counter
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

from .model import Snapshot, Source, log_repository, repository_id


@dataclass(frozen=True)
class TrackOptions:
    packages: bool = True
    external_components: bool = True
    local_repositories: bool = False
    self: bool = False
    exclude: tuple[str, ...] = ()


@dataclass(frozen=True)
class TrackedSource:
    origins: tuple[Snapshot, ...]
    names: tuple[str, ...]
    automatic: bool

    @property
    def source(self):
        return self.origins[0].source

    @property
    def revision(self):
        return self.origins[0].revision


@dataclass(frozen=True)
class TrackingPlan:
    entries: tuple[TrackedSource, ...]
    tracker: Snapshot | None
    warnings: tuple[str, ...]

    @property
    def automatic(self):
        return tuple(entry for entry in self.entries if entry.automatic)

    def for_source(self, source: Source) -> TrackedSource:
        for entry in self.entries:
            if any(item.source == source for item in entry.origins):
                return entry
        raise ValueError("Quelle fehlt im Tracking-Plan.")


def sensor_name(url, limit=120):
    """Keep the full remote namespace without exposing credentials or local directories."""
    parsed = urlsplit(url)
    path = unquote(parsed.path).strip("/")
    if parsed.scheme == "file":
        path = path.rsplit("/", 1)[-1]
    # ESPHome reserves ASCII "/" for URLs and uses U+2044 in entity names.
    repo = path.removesuffix(".git").replace("/", "\u2044")
    if not repo:
        return "Git-Commit"
    if len(repo.encode("utf-8")) > limit:
        raise ValueError(
            f"Vollständiger Repository-Name länger als {limit} UTF-8-Bytes. "
            "Bitte einen kürzeren Namen über 'name' angeben."
        )
    label = f"{repo} Git-Commit"
    return label if len(label.encode("utf-8")) <= limit else repo


def _excluded(url, rules):
    parsed = urlsplit(url)
    path = unquote(parsed.path).strip("/").removesuffix(".git")
    if parsed.scheme == "file":
        path = path.rsplit("/", 1)[-1]
    return any(
        repository_id(rule) == repository_id(url)
        if "://" in rule
        else rule.strip("/").removesuffix(".git") == path
        for rule in rules
    )


def _auto_names(selected, manual_names):
    """Disambiguate branches, tags and identically named repos on different hosts."""
    counts = Counter(selected.values())
    counts.update(manual_names)
    names = {}
    for key, name in selected.items():
        if counts[name] > 1:
            ref = key.ref or "HEAD"
            name += " (" + ref.replace("/", "⁄") + ")"
        names[key] = name
    counts = Counter(names.values())
    counts.update(manual_names)
    used = set(manual_names)
    for key, name in names.items():
        if counts[name] > 1:
            host = urlsplit(key.url).netloc.rpartition("@")[2]
            name += f" [{host or 'local'}]"
        base = name
        number = 2
        while name in used:
            name = f"{base} ({number})"
            number += 1
        used.add(name)
        yield key, name


def create_tracking_plan(options, available, manual, tracker, read_revision, *, limit=120):
    """Filter before reading Git. Only merge identical repository, ref and HEAD."""
    own = tracker.source if tracker else None
    candidates = [
        item for item in available
        if (not own or repository_id(item.url) != repository_id(own.url))
        and not _excluded(item.url, options.exclude)
    ]
    snapshots = {}
    if options.self:
        if not own:
            raise ValueError("track.self benötigt die Komponente als Git-Checkout.")
        if not _excluded(own.url, options.exclude):
            candidates.append(own)
            snapshots[own] = tracker

    overrides = {}
    for source, name in manual:
        overrides.setdefault(source, []).append(name)
    groups = {}
    for item in dict.fromkeys([*overrides, *candidates]):
        snapshot = snapshots.get(item) or Snapshot(item, read_revision(item))
        commits = groups.setdefault(item.identity, {})
        commits.setdefault(snapshot.revision.sha, []).append(snapshot)

    warnings = []
    selected = {}
    entries = []
    automatic = {}
    for commits in groups.values():
        conflict = len(commits) > 1
        if conflict:
            example = next(iter(commits.values()))[0].source
            versions = ", ".join(
                f"{items[0].source.kind}={sha}" for sha, items in commits.items()
            )
            warnings.append(
                f"Unterschiedliche Commits für {log_repository(example.url)}"
                f"@{example.ref or 'HEAD'}: {versions}"
            )
        for items in commits.values():
            names = tuple(
                name for item in items for name in overrides.get(item.source, ())
            )
            if names:
                entries.append(TrackedSource(tuple(items), names, False))
                continue
            key = items[0].source
            name = "git_tracker Git-Commit" if key.local_tracker else sensor_name(key.url, limit)
            selected[key] = f"{name} [{key.kind}]" if conflict else name
            automatic[key] = tuple(items)

    names = _auto_names(selected, [name for _, name in manual])
    entries.extend(
        TrackedSource(automatic[key], (name,), True) for key, name in names
    )
    if not entries:
        if not available and options.packages and options.external_components and not options.self:
            raise ValueError("Keine Git-Pakete oder externen Git-Quellen gefunden.")
        if options.packages or options.external_components or options.local_repositories or options.self:
            warnings.append("Keine Git-Quellen für die automatische Auswahl.")
    return TrackingPlan(tuple(entries), tracker, tuple(warnings))
