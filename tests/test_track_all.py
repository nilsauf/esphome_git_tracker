"""Integration checks with local Git packages and the actual ESPHome generator."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]


def git(repo, *args):
    return subprocess.check_output(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
         "-c", "commit.gpgsign=false", *args],
        cwd=repo, text=True,
    ).strip()


class TrackAllTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        shutil.copytree(PROJECT / "components", self.root / "components")

        self.base = self.root / "base"
        self.base.mkdir()
        (self.base / "one.yaml").write_text("substitutions: {one: '1'}\n")
        (self.base / "two.yaml").write_text("substitutions: {two: '2'}\n")
        self.v1 = self.commit(self.base)
        git(self.base, "tag", "v1")
        git(self.base, "commit", "-qm", "Second version", "--allow-empty")
        self.current = git(self.base, "rev-parse", "HEAD")

        self.heating = self.root / "heating"
        self.heating.mkdir()
        (self.heating / "device.yaml").write_text(f"""\
packages:
  nested:
    url: "{self.base.as_uri()}"
    ref: main
    files: [one.yaml]
""")
        self.heating_sha = self.commit(self.heating)
        self.packages = f"""\
packages:
  heating:
    url: "{self.heating.as_uri()}"
    ref: main
    files: [device.yaml]
"""

    def commit(self, repo):
        git(repo, "init", "-qb", "main")
        git(repo, "add", ".")
        git(repo, "commit", "-qm", "Initial")
        return git(repo, "rev-parse", "HEAD")

    def generate(self, yaml, source="components", error=None):
        config = self.root / "device.yaml"
        config.write_text(f"""\
esphome:
  name: auto-test
host:
logger:
external_components:
  - source: {source}
    components: [package_commit]
{yaml}
""")
        run = subprocess.run(
            ["esphome", "compile", "--only-generate", str(config)],
            cwd=self.root, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            env={**os.environ, "ESPHOME_DATA_DIR": str(self.root / "data")},
        )
        if error:
            self.assertNotEqual(run.returncode, 0)
            self.assertIn(error, run.stdout)
            return
        self.assertEqual(run.returncode, 0, run.stdout)
        cpp = (self.root / "data/build/auto-test/src/main.cpp").read_text()
        return cpp, run.stdout

    def test_nested_duplicate_and_distinct_refs(self):
        cpp, log = self.generate(self.packages + "package_commit:\n")
        self.assertEqual(cpp.count("->set_commit("), 2)
        self.assertIn(f"(base Git-Commit) = {self.current}", log)
        self.assertIn(f"(heating Git-Commit) = {self.heating_sha}", log)
        multiple = self.packages + f"""\
  again:
    url: "{self.base.as_uri()}"
    ref: main
    files: [two.yaml]
  release:
    url: "{self.base.as_uri()}"
    ref: v1
    files: [one.yaml]
package_commit:
  track_all: true
"""
        cpp, log = self.generate(multiple)
        self.assertEqual(cpp.count("->set_commit("), 3)
        self.assertIn(f"(base Git-Commit (main)) = {self.current}", log)
        self.assertIn(f"(base Git-Commit (v1)) = {self.v1}", log)
        self.assertIn("tracked Git sources (3)", log)
        cpp, log = self.generate(multiple + f"""\
text_sensor:
  - platform: package_commit
    source: {{url: "{self.base.as_uri()}", ref: v1}}
    entity_category: config
""")
        self.assertEqual(cpp.count("->set_commit("), 3)
        self.assertIn(f"(base Git-Commit (main)) = {self.current}", log)
        self.assertIn(f"(base Git-Commit) = {self.v1}", log)

    def test_manual_precedence_and_filtering(self):
        manual = f"""\
text_sensor:
  - platform: package_commit
    source: {{url: "{self.heating.as_uri()}", ref: main}}
    name: My Heating
    entity_category: config
    filters:
      - lambda: return x.substr(0, 8);
"""
        for sections in ["package_commit:\n" + manual, manual + "package_commit:\n"]:
            cpp, log = self.generate(self.packages + sections)
            self.assertEqual(cpp.count("->set_commit("), 2)
            self.assertIn(f"(My Heating) = {self.heating_sha}", log)
            self.assertIn("category:config", cpp)
            self.assertIn("x.substr(0, 8)", cpp)
        for option in ["track_all: false", "exclude: [base, heating]",
                       f'exclude: ["{self.base.as_uri()}"]']:
            cpp, log = self.generate(self.packages + f"package_commit:\n  {option}\n" + manual)
            self.assertEqual(cpp.count("->set_commit("), 1)
            self.assertIn(f"(My Heating) = {self.heating_sha}", log)
            self.assertNotIn(self.current, cpp)

    def test_component_checkout_is_independent_of_its_yaml_package(self):
        plugin = self.root / "plugin"
        shutil.copytree(PROJECT / "components", plugin / "components")
        shutil.copyfile(PROJECT / "sensor.yaml", plugin / "sensor.yaml")
        (plugin / "settings.yaml").write_text("substitutions: {setting: enabled}\n")
        released = self.commit(plugin)
        git(plugin, "tag", "v1")
        git(plugin, "commit", "-qm", "Newer", "--allow-empty")
        latest = git(plugin, "rev-parse", "HEAD")
        src = f'{{type: git, url: "{plugin.as_uri()}", ref: v1}}'
        packages = self.packages + f"""\
  settings:
    url: "{plugin.as_uri()}"
    ref: main
    files: [settings.yaml]
"""
        for options, count in [("", 2), ("include_self: true", 3),
                               ("include_self: true\n  track_all: false", 1)]:
            cpp, log = self.generate(packages + "package_commit:\n  " + options, src)
            self.assertEqual(cpp.count("->set_commit("), count)
            self.assertNotIn(latest, cpp)
            self.assertIn(f"package_commit v1 = {released}", log)
            self.assertEqual(cpp.count(f'->set_commit("{released}")'), int(bool(options)))

    def test_clear_errors(self):
        self.generate("package_commit:", error="Keine Git-Pakete")
        self.generate(self.packages + "package_commit:\n  include_self: true",
                      error="include_self benötigt")
        self.generate(self.packages + "text_sensor:\n  - platform: package_commit",
                      error="erkennt 2 Git-Paketquellen")
