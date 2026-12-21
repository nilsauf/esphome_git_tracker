"""Tracking policy with synthetic revisions and no Git or ESPHome processes."""

from dataclasses import FrozenInstanceError
import unittest

from tracker_core.model import Revision, Snapshot, Source, SourceKind
from tracker_core.tracking import TrackOptions, create_tracking_plan


class PlanTest(unittest.TestCase):
    def setUp(self):
        self.package = Source("https://example.org/team/display.git", "main")
        self.external = Source(self.package.url, "main", SourceKind.EXTERNAL)
        self.tracker = Source(self.package.url, "main", SourceKind.SELF)

    def test_merge_and_manual_precedence(self):
        reads = []

        def read(source):
            reads.append(source)
            return Revision("a" * 40, "a" * 7)

        manual = [(self.external, "Long"), (self.external, "Short")]
        plan = create_tracking_plan(
            TrackOptions(self=False), [self.package, self.package, self.external], manual, None, read
        )
        self.assertCountEqual(reads, [self.package, self.external])
        self.assertEqual(len(plan.entries), 1)
        self.assertEqual(plan.automatic, ())
        self.assertEqual(plan.for_source(self.package).names, ("Long", "Short"))
        with self.assertRaises(FrozenInstanceError):
            plan.entries[0].automatic = True

    def test_exclude_before_git_access(self):
        plan = create_tracking_plan(
            TrackOptions(self=False, exclude=("team/display",)), [self.package], [], None, self.fail
        )
        self.assertFalse(plan.entries)

    def test_self_compares_full_hashes_even_when_abbreviations_match(self):
        prefix = "abc1234"
        package = Revision(prefix + "a" * 33, prefix)
        for sha, count in [(package.sha, 1), (prefix + "b" * 33, 2)]:
            plan = create_tracking_plan(
                TrackOptions(), [], [(self.package, "Manual")],
                Snapshot(self.tracker, Revision(sha, prefix)), lambda source: package,
            )
            self.assertEqual(len(plan.entries), count)
            self.assertEqual(bool(plan.warnings), count == 2)
            self.assertEqual(plan.for_source(self.tracker).revision.sha, sha)
            self.assertEqual(plan.for_source(self.package).names, ("Manual",))
