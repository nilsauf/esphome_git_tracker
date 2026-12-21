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


class CompilerTestCase(unittest.TestCase):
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
        self.current = git(self.base, "rev-parse", "--short", "HEAD")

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
        return git(repo, "rev-parse", "--short", "HEAD")

    def generate(self, yaml, source="components", error=None, *, target="host:", build=False):
        config = self.root / "device.yaml"
        config.write_text(f"""\
esphome:
  name: auto-test
  compile_process_limit: 4
{target}
logger:
external_components:
  - source: {source}
    components: [git_tracker]
{yaml}
""")
        command = ["esphome", "compile"]
        if not build:
            command.append("--only-generate")
        run = subprocess.run(
            [*command, str(config)],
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

    def component_repo(self, name):
        repo = self.root / name
        directory = repo / "components" / name
        directory.mkdir(parents=True)
        (directory / "__init__.py").write_text("CONFIG_SCHEMA = {}\n")
        (repo / "common.yaml").write_text("substitutions: {example: '1'}\n")
        sha = self.commit(repo)
        return repo, sha

    def shared_tracker(self):
        plugin = self.root / "plugin"
        shutil.copytree(PROJECT / "components", plugin / "components")
        (plugin / "settings.yaml").write_text("substitutions: {setting: enabled}\n")
        first = self.commit(plugin)
        source = f'{{type: git, url: "{plugin.as_uri()}", ref: main}}'
        config = f"""\
packages:
  settings:
    url: "{plugin.as_uri()}"
    ref: main
    refresh: always
    files: [settings.yaml]
git_tracker:
  track: {{self: true}}
text_sensor:
  - platform: git_tracker
    name: My Package
    source: {{url: "{plugin.as_uri()}", ref: main}}
"""
        return plugin, first, source, config
