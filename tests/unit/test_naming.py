"""Names preserve full namespaces and distinguish colliding refs or hosts."""

import unittest

from tracker_core.model import Revision, Source
from tracker_core.tracking import TrackOptions, create_tracking_plan, sensor_name


class NamingTest(unittest.TestCase):
    def test_utf8_byte_limit(self):
        self.assertEqual(sensor_name(Source("https://git/" + "ä" * 60, None)), "ä" * 60)
        with self.assertRaisesRegex(ValueError, "UTF-8"):
            sensor_name(Source("https://git/" + "ä" * 61, None))

    def test_distinct_servers(self):
        sources = [Source(f"https://{host}/a/b.git", "feat/1") for host in ("one", "two")]
        plan = create_tracking_plan(
            TrackOptions(self=False), sources, [], None, lambda _: Revision("a" * 40, "a" * 7)
        )
        self.assertEqual([entry.names[0] for entry in plan.entries], [
            "a⁄b Git-Commit (feat⁄1) [one]", "a⁄b Git-Commit (feat⁄1) [two]"
        ])
