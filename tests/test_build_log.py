"""Run with python -B -m unittest discover -s tests, ESPHome, Git and a host compiler."""

import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest


class BuildLogTest(unittest.TestCase):
    def test_build_and_boot_group_sensors_but_keep_refs_separate(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            shutil.copytree(Path(__file__).resolve().parents[1] / "components", root / "components")
            repo = root / "heating"
            repo.mkdir()

            def git(*args):
                return subprocess.check_output(
                    ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
                     "-c", "commit.gpgsign=false", *args],
                    cwd=repo, text=True,
                ).strip()

            git("init", "-q", "-b", "main")
            (repo / "common.yaml").write_text("substitutions: {test_value: '1'}\n")
            git("add", "common.yaml")
            git("commit", "-qm", "First version")
            git("tag", "v1")
            first = git("rev-parse", "HEAD")
            git("commit", "-qm", "Second version", "--allow-empty")
            second = git("rev-parse", "HEAD")

            config = root / "device.yaml"
            config.write_text(f"""\
esphome:
  name: log-test
  compile_process_limit: 4
host:
logger:
  level: INFO
packages:
  latest:
    url: &repo "{repo.as_uri()}"
    files: [common.yaml]
  release:
    url: *repo
    ref: v1
    files: [common.yaml]
external_components:
  - source: components
    components: [package_commit]
text_sensor:
  - platform: package_commit
    name: Latest
    source: {{url: *repo}}
  - platform: package_commit
    name: Short
    source: {{url: *repo}}
    filters:
      - lambda: return x.substr(0, 8);
  - platform: package_commit
    name: Release
    source: {{url: *repo, ref: v1}}
""")
            result = subprocess.run(
                ["esphome", "compile", str(config)],
                env={**os.environ, "ESPHOME_DATA_DIR": str(root / "data")},
                cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout)
            lines = [line for line in result.stdout.splitlines() if "Package Commit" in line]
            self.assertEqual(len(lines), 3, lines)
            self.assertIn("tracked Git sources (2)", lines[0])
            self.assertIn(f"(Latest, Short) = {second}  [heating@HEAD]", lines[1])
            self.assertIn(f"(Release) = {first}  [heating@v1]", lines[2])
            self.assertNotIn(str(root), "\n".join(lines))

            # Run the generated firmware locally. The ESPHome loop runs indefinitely.
            program = root / "data/build/log-test/.pioenvs/log-test/program"
            with subprocess.Popen(
                [str(program)], cwd=root, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True,
            ) as device:
                try:
                    output, _ = device.communicate(timeout=2)
                except subprocess.TimeoutExpired:
                    device.terminate()
                    output, _ = device.communicate(timeout=5)
                else:
                    self.fail(f"Host firmware exited during startup: {output}")

            output = re.sub(r"\x1b\[[0-9;]*m", "", output)
            boot = [line for line in output.splitlines() if "[I][package_commit:" in line]
            expected = [line[line.index("Package Commit"):] for line in lines]
            self.assertEqual([line.split("]: ", 1)[-1] for line in boot], expected, output)
