"""Generate ESP32 firmware locally and run the complete toolchain in CI."""

import os

from support import CompilerTestCase


class ESP32Test(CompilerTestCase):
    def test_esp32_firmware(self):
        _, tracker_sha, source, _ = self.shared_tracker()
        cpp, log = self.generate(
            self.packages + "git_tracker:\n",
            source=source,
            target="""\
esp32:
  board: esp32dev
api:
wifi:
  ssid: "testnetwork"
  password: 'examplepassword'""",
            build=os.environ.get("GIT_TRACKER_BUILD_ESP32") == "1",
        )
        self.assertEqual(cpp.count("->set_commit("), 3)
        for sha in [self.current, self.heating_sha, tracker_sha]:
            self.assertIn(f'->set_commit("{sha}")', cpp)
            self.assertIn(sha, log)
