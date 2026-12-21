"""Reports are deterministic and contain only public checkout metadata."""

from pathlib import Path
import unittest

from components.git_tracker.model import Revision, Snapshot, Source, SourceKind
from components.git_tracker.reporting import build_report
from components.git_tracker.tracking import TrackOptions, create_tracking_plan


class ReportingTest(unittest.TestCase):
    def test_grouped_sources_keep_tag_and_sanitized_origin(self):
        url = "https://user:token@example.org/a/b.git?key=private"
        package = Source(url, "main")
        external = Source(url, "main", SourceKind.EXTERNAL)
        revisions = {package: Revision("abc"), external: Revision("abc", "v2")}
        plan = create_tracking_plan(
            TrackOptions(), [external], [(package, "Heat 100%")], None, revisions.get
        )
        self.assertEqual(build_report(plan), (
            "Git Tracker (Git metadata unavailable)",
            "Git Tracker: tracked Git sources (1)",
            "Git Tracker [Package + External] (Heat 100%) = abc  [example.org/a/b@main, tag v2]",
        ))

    def test_self_has_one_line_and_local_paths_are_private(self):
        root = Path.cwd().resolve()
        tracker = Snapshot(Source(root.as_uri(), None, SourceKind.SELF, root), Revision("abc", "v1"))
        local = Source("file:///private/driver", None, SourceKind.LOCAL)
        plan = create_tracking_plan(
            TrackOptions(local_repositories=True, self=True), [local], [], tracker,
            lambda _: Revision("def", dirty=True),
        )
        self.assertEqual(build_report(plan), (
            "Git Tracker v1 = abc  [local checkout]",
            "Git Tracker: tracked Git sources (1)",
            "Git Tracker [Local] (driver Git-Commit) = def  [driver@HEAD, dirty]",
        ))
