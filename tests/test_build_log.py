"""Run with python -B -m unittest discover -s tests, with ESPHome and Git installed."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class BuildLogTest(unittest.TestCase):
    def test_summary_groups_sensors_but_keeps_refs_separate(self):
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
host:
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
                ["esphome", "compile", "--only-generate", str(config)],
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
