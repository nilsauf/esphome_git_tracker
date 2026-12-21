"""Format the same immutable version report for the build and device logs."""

from .model import Snapshot, SourceKind
from .tracking import TrackedSource, TrackingPlan

_LABELS = {
    SourceKind.PACKAGE: "Package",
    SourceKind.EXTERNAL: "External",
    SourceKind.LOCAL: "Local",
}


def _tracker_line(tracker: Snapshot | None) -> str:
    if tracker is None:
        return "Git Tracker (Git metadata unavailable)"
    source, revision = tracker.source, tracker.revision
    origin = "local checkout" if source.local_tracker else source.log_name
    version = f" {revision.tag}" if revision.tag else ""
    return f"Git Tracker{version} = {revision.short_sha}  [{origin}]"


def _entry_line(entry: TrackedSource) -> str:
    # The tracker always gets its own line, including on a shared commit.
    group = [s for s in entry.origins if s.source.kind != SourceKind.SELF]
    kinds = " + ".join(dict.fromkeys(_LABELS[s.source.kind] for s in group))
    details = [entry.source.log_name]
    tag = next((s.revision.tag for s in group if s.revision.tag), None)
    if tag:
        details.append(f"tag {tag}")
    if any(s.revision.dirty for s in group):
        details.append("dirty")
    return (
        f"Git Tracker [{kinds}] ({', '.join(entry.names)}) = {entry.revision.short_sha}"
        f"  [{', '.join(details)}]"
    )


def build_report(plan: TrackingPlan) -> tuple[str, ...]:
    entries = [e for e in plan.entries if e.source.kind != SourceKind.SELF]
    return (
        _tracker_line(plan.tracker),
        f"Git Tracker: tracked Git sources ({len(entries)})",
        *(_entry_line(entry) for entry in entries),
    )
