"""Reports are deterministic and contain only public checkout metadata."""

from pathlib import Path
import unittest

from tracker_core.model import Revision, Snapshot, Source, SourceKind
from tracker_core.reporting import build_report
from tracker_core.tracking import TrackOptions, create_tracking_plan


class ReportingTest(unittest.TestCase):
    def test_grouped_sources_keep_tag_and_sanitized_origin(self):
        url = "https://user:token@example.org/a/b.git?key=private"
        package = Source(url, "main")
        external = Source(url, "main", SourceKind.EXTERNAL)
        sha = "abcdef01" * 5
        revisions = {package: Revision(sha, "abcdef0"), external: Revision(sha, "abcdef0", "v2")}
        plan = create_tracking_plan(
            TrackOptions(self=False), [external], [(package, "Heat 100%")], None, revisions.get
        )
        self.assertEqual(build_report(plan), (
            "Git Tracker (Git metadata unavailable)",
            "Git Tracker: tracked Git sources (1)",
            "Git Tracker [Package + External] (Heat 100%) = abcdef0  [example.org/a/b@main, tag v2]",
        ))

    def test_self_has_one_line_and_local_paths_are_private(self):
        root = Path.cwd().resolve()
        tracker = Snapshot(
            Source(root.as_uri(), None, SourceKind.SELF, root),
            Revision("abc12345" * 5, "abc12345", "v1"),
        )
        local = Source("file:///private/driver", None, SourceKind.LOCAL)
        plan = create_tracking_plan(
            TrackOptions(local_repositories=True, self=True), [local], [], tracker,
            lambda _: Revision("def67890" * 8, "def6789", dirty=True),
        )
        self.assertEqual(build_report(plan), (
            "Git Tracker v1 = abc12345  [local checkout]",
            "Git Tracker: tracked Git sources (1)",
            "Git Tracker [Local] (driver Git-Commit) = def6789  [driver@HEAD, dirty]",
        ))
