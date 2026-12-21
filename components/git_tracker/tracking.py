"""Select and name sensors once. No filesystem, ESPHome or logging dependencies."""

from collections import Counter
from dataclasses import dataclass

from .model import Snapshot, Source


@dataclass(frozen=True)
class TrackOptions:
    packages: bool = True
    external_components: bool = True
    local_repositories: bool = False
    self: bool = True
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


def sensor_name(source: Source, limit=120):
    """Use the full namespace and drop the suffix before exceeding the byte limit."""
    if source.local_tracker:
        return "git_tracker Git-Commit"
    repo = source.repository.display_name
    if not repo:
        return "Git-Commit"
    if len(repo.encode("utf-8")) > limit:
        raise ValueError(
            f"Vollständiger Repository-Name länger als {limit} UTF-8-Bytes. "
            "Bitte einen kürzeren Namen über 'name' angeben."
        )
    label = f"{repo} Git-Commit"
    return label if len(label.encode("utf-8")) <= limit else repo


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
            host = key.repository.host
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
        if (not own or item.repository != own.repository)
        and not any(map(item.repository.matches, options.exclude))
    ]
    snapshots = {}
    if options.self:
        if not own:
            raise ValueError(
                "track.self benötigt die Komponente als Git-Checkout. "
                "Für eine lokale Kopie track.self auf false setzen."
            )
        if not any(map(own.repository.matches, options.exclude)):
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
                f"{items[0].source.kind}={items[0].revision.short_sha}"
                for items in commits.values()
            )
            warnings.append(
                f"Unterschiedliche Commits für {example.log_name}: {versions}"
            )
        for items in commits.values():
            names = tuple(
                name for item in items for name in overrides.get(item.source, ())
            )
            if names:
                entries.append(TrackedSource(tuple(items), names, False))
                continue
            key = items[0].source
            name = sensor_name(key, limit)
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
