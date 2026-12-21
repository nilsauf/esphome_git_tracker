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

            def git(*args, cwd=repo):
                return subprocess.check_output(
                    ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
                     "-c", "commit.gpgsign=false", *args],
                    cwd=cwd, text=True,
                ).strip()

            git("init", "-q", "-b", "main")
            (repo / "common.yaml").write_text("substitutions: {test_value: '1'}\n")
            git("add", "common.yaml")
            git("commit", "-qm", "First version")
            git("tag", "v1")
            first = git("rev-parse", "HEAD")
            git("commit", "-qm", "Second version", "--allow-empty")
            second = git("rev-parse", "HEAD")

            # Use a separate component repository. Pin its code to an older
            # annotated tag, then test other refs and both local layouts below.
            plugin = root / "plugin"
            shutil.copytree(root / "components", plugin / "components")
            shutil.copyfile(Path(__file__).resolve().parents[1] / "sensor.yaml", plugin / "sensor.yaml")
            git("init", "-q", "-b", "main", cwd=plugin)
            git("add", "components", "sensor.yaml", cwd=plugin)
            git("commit", "-qm", "Release", cwd=plugin)
            released = git("rev-parse", "HEAD", cwd=plugin)
            git("tag", "-a", "v1.2.3", "-m", "Release", cwd=plugin)
            git("tag", "v1.2.4", cwd=plugin)
            git("commit", "-qm", "Development", "--allow-empty", cwd=plugin)
            current = git("rev-parse", "HEAD", cwd=plugin)
            git("branch", "v5.0", cwd=plugin)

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
  - source:
      type: git
      url: "{plugin.as_uri()}"
      ref: v1.2.3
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
            self.assertEqual(len(lines), 4, lines)
            self.assertIn(f"package_commit v1.2.3 = {released}  [plugin@v1.2.3]", lines[0])
            self.assertIn("tracked Git sources (2)", lines[1])
            self.assertIn(f"(Latest, Short) = {second}  [heating@HEAD]", lines[2])
            self.assertIn(f"(Release) = {first}  [heating@v1]", lines[3])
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

            for source, expected_version in [
                (f"{{type: git, url: '{plugin.as_uri()}', ref: v1.2.4}}",
                 f"v1.2.4 = {released}  [plugin@v1.2.4]"),
                (f"{{type: git, url: '{plugin.as_uri()}', ref: v5.0}}",
                 f"= {current}  [plugin@v5.0]"),
                ("plugin/components", f"= {current}  [local checkout]"),
                ("components", "(Git metadata unavailable)"),
            ]:
                with self.subTest(source=source):
                    # A local copy cannot identify its own remote package URL.
                    if source.startswith("{"):
                        sensor = f"""\
  sensor:
    url: "{plugin.as_uri()}"
    ref: main
    files: [sensor.yaml]
"""
                    else:
                        sensor = "text_sensor:\n  - platform: package_commit\n"
                    config.write_text(f"""\
esphome:
  name: log-test
host:
packages:
  heating:
    url: "{repo.as_uri()}"
    files: [common.yaml]
{sensor}external_components:
  - source: {source}
    components: [package_commit]
""")
                    output = subprocess.check_output(
                        ["esphome", "compile", "--only-generate", str(config)],
                        env={**os.environ, "ESPHOME_DATA_DIR": str(root / "data")},
                        cwd=root, stderr=subprocess.STDOUT, text=True,
                    )
                    self.assertIn(f"Package Commit: package_commit {expected_version}", output)
                    self.assertIn("tracked Git sources (1)", output)
                    self.assertIn(f"(heating Git-Commit) = {second}", output)
