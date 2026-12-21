"""Integration checks with local Git packages and the actual ESPHome generator."""

import asyncio
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import unittest

import aioesphomeapi as api

PROJECT = Path(__file__).resolve().parents[1]


def git(repo, *args):
    return subprocess.check_output(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
         "-c", "commit.gpgsign=false", *args],
        cwd=repo, text=True,
    ).strip()


async def read_sensors(port):
    """Wait for startup and the initial state of every API text sensor."""
    async with asyncio.timeout(15):
        while True:
            client = api.APIClient("127.0.0.1", port)
            try:
                await client.connect(login=True)
                break
            except api.APIConnectionError:
                await asyncio.sleep(0.1)
        try:
            entities, _ = await client.list_entities_services()
            sensors = [e for e in entities if isinstance(e, api.TextSensorInfo)]
            pending = {e.key for e in sensors}
            values = {}
            ready = asyncio.Event()

            def receive(state):
                if isinstance(state, api.TextSensorState) and state.key in pending:
                    values[state.key] = state.state
                    pending.remove(state.key)
                    if not pending:
                        ready.set()

            if pending:
                client.subscribe_states(receive)
                await ready.wait()
            return [(e.name, e.entity_category, values[e.key]) for e in sensors]
        finally:
            await client.disconnect()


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
    components: [package_commit]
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

    def test_external_only_manual_and_excluded(self):
        repo, sha = self.component_repo("display_driver")
        git(repo, "tag", "v2")
        external = f"""\
  - source: &display {{type: git, url: "{repo.as_uri()}", ref: v2}}
    components: [display_driver]
"""
        cpp, log = self.generate(external + "package_commit:\n")
        self.assertEqual(cpp.count("->set_commit("), 1)
        self.assertIn(f"(display_driver Git-Commit) = {sha}", log)
        self.assertIn("[display_driver@v2, external_components, tag v2]", log)
        self.assertNotIn(str(self.root), "\n".join(
            line for line in log.splitlines() if "Package Commit" in line
        ))
        for options in ["exclude: [display_driver]", "track_external_components: false",
                        "track_all: false"]:
            cpp, _ = self.generate(external + self.packages + "package_commit:\n  " + options)
            self.assertNotIn(sha, cpp)
        cpp, log = self.generate(external + self.packages + """\
package_commit:
  track_all: false
  track_external_components: true
text_sensor:
  - platform: package_commit
    source: *display
    name: Display version
    entity_category: config
""")
        self.assertEqual(cpp.count("->set_commit("), 1)
        self.assertIn(f"(Display version) = {sha}", log)
        self.assertIn("category:config", cpp)

    def test_local_repositories_are_opt_in(self):
        repo, sha = self.component_repo("local_driver")
        plain = self.root / "plain" / "untracked_driver"
        plain.mkdir(parents=True)
        (plain / "__init__.py").touch()
        local = """\
  - source: &driver {type: local, path: local_driver/components}
    components: [local_driver]
  - source: plain
    components: [untracked_driver]
"""
        cpp, _ = self.generate(local + self.packages + "package_commit:\n")
        self.assertNotIn(sha, cpp)
        config = local + "package_commit:\n  track_local_repositories: true\n"
        cpp, log = self.generate(config)
        self.assertEqual(cpp.count("->set_commit("), 1)
        self.assertIn(f"(local_driver Git-Commit) = {sha}  [local_driver@main, local]", log)
        (repo / "components/local_driver/__init__.py").write_text("# changed\n")
        cpp, log = self.generate(config)
        self.assertIn("[local_driver@main, local, dirty]", log)
        self.assertIn(f'->set_commit("{sha}")', cpp)
        self.assertNotIn(str(self.root), "\n".join(
            line for line in log.splitlines() if "Package Commit" in line
        ))
        cpp, _ = self.generate(config + "  exclude: [local_driver]\n")
        self.assertNotIn(sha, cpp)
        cpp, log = self.generate(config + """\
text_sensor:
  - platform: package_commit
    source: *driver
    name: Local version
""")
        self.assertEqual(cpp.count("->set_commit("), 1)
        self.assertIn(f"(Local version) = {sha}", log)
        self.generate(local + """\
text_sensor:
  - platform: package_commit
    source: {type: local, path: plain}
""", error="Keine externe Komponente mit Git-Checkout")

    def test_local_component_subdirectories(self):
        commits = {}
        for module in ["driver_a", "driver_b"]:
            path = self.root / "components" / module
            path.mkdir()
            (path / "__init__.py").write_text(f"# {module}\n")
            commits[module] = self.commit(path)
        # One plain directory contains the tracker plus two independent checkouts.
        config = """\
  - source: components
    components: [driver_a]
package_commit:
  track_local_repositories: true
"""
        cpp, _ = self.generate(config)
        self.assertIn(commits["driver_a"], cpp)
        self.assertNotIn(commits["driver_b"], cpp)
        config = config.replace("[driver_a]", "[driver_a, driver_b]")
        cpp, log = self.generate(config + """\
text_sensor:
  - platform: package_commit
    source: {type: local, path: components/driver_a}
    name: My Driver
""")
        self.assertEqual(cpp.count("->set_commit("), 2)
        self.assertIn(f"(My Driver) = {commits['driver_a']}", log)
        self.assertIn(f"(driver_b Git-Commit) = {commits['driver_b']}", log)

    def test_shared_repository_compares_actual_checkouts(self):
        repo, first = self.component_repo("shared_driver")
        yaml = f"""\
  - source: &driver {{type: git, url: "{repo.as_uri()}", ref: main}}
    components: [shared_driver]
    refresh: never
packages:
  shared:
    url: "{repo.as_uri()}"
    ref: main
    refresh: always
    files: [common.yaml]
package_commit:
"""
        cpp, log = self.generate(yaml)
        self.assertEqual(cpp.count("->set_commit("), 1)
        self.assertIn(f"= {first}  [shared_driver@main, packages + external_components]", log)
        manual = """\
text_sensor:
  - platform: package_commit
    source: *driver
    name: Driver
"""
        cpp, log = self.generate(yaml + manual)
        self.assertEqual(cpp.count("->set_commit("), 1)
        self.assertIn(f"(Driver) = {first}", log)
        git(repo, "commit", "-qm", "Package update", "--allow-empty")
        second = git(repo, "rev-parse", "HEAD")
        cpp, log = self.generate(yaml)
        self.assertIn("Unterschiedliche Commits für shared_driver@main", log)
        self.assertEqual(cpp.count("->set_commit("), 2)
        self.assertIn(f"(shared_driver Git-Commit [packages]) = {second}", log)
        self.assertIn(f"(shared_driver Git-Commit [external_components]) = {first}", log)
        cpp, log = self.generate(yaml + manual)
        self.assertEqual(cpp.count("->set_commit("), 2)
        self.assertIn(f"(Driver) = {first}", log)
        self.assertIn(f"(shared_driver Git-Commit [packages]) = {second}", log)

    def test_sensor_yaml_reports_repository_head(self):
        cpp, log = self.generate(f"""\
packages:
  commit_sensor:
    url: "{PROJECT.as_uri()}"
    files: [sensor.yaml]
""")
        expected = git(PROJECT, "rev-parse", "HEAD")
        self.assertIn(f'->set_commit("{expected}")', cpp)
        self.assertIn(f"({PROJECT.name} Git-Commit) = {expected}", log)

    def test_esp32_firmware(self):
        cpp, log = self.generate(
            self.packages + "package_commit:\n",
            target="""\
esp32:
  board: esp32dev
api:
wifi:
  ssid: "testnetwork"
  password: 'examplepassword'""",
            build=os.environ.get("PACKAGE_COMMIT_BUILD_ESP32") == "1",
        )
        self.assertEqual(cpp.count("->set_commit("), 2)
        for sha in [self.current, self.heating_sha]:
            self.assertIn(f'->set_commit("{sha}")', cpp)
            self.assertIn(sha, log)

    def test_host_api_reports_actual_commits(self):
        plugin = self.root / "plugin"
        shutil.copytree(PROJECT / "components", plugin / "components")
        component_sha = self.commit(plugin)
        remote, remote_sha = self.component_repo("remote_driver")
        local, local_sha = self.component_repo("local_driver")
        (local / "common.yaml").write_text("# modified")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        external = f"""\
  - source: {{type: git, url: "{remote.as_uri()}", ref: main}}
    components: [remote_driver]
  - source: local_driver/components
    components: [local_driver]
"""
        _, log = self.generate(external + self.packages + f"""\
api:
  port: {port}
package_commit:
  include_self: true
  track_local_repositories: true
text_sensor:
  - platform: package_commit
    source: {{url: "{self.heating.as_uri()}", ref: main}}
    name: My Heating
    filters:
      - lambda: return x.substr(0, 8);
""", source=f'{{type: git, url: "{plugin.as_uri()}", ref: main}}', build=True)
        program = self.root / "data/build/auto-test/.pioenvs/auto-test/program"
        boot = self.root / "boot.log"
        with boot.open("w") as stream, subprocess.Popen(
            [program], cwd=self.root, stdout=stream, stderr=subprocess.STDOUT
        ) as device:
            try:
                sensors = asyncio.run(read_sensors(port))
            finally:
                device.terminate()
                try:
                    device.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    device.kill()
        for output in (log, boot.read_text()):
            self.assertIn(f"{remote_sha}  [remote_driver@main, external_components]", output)
            self.assertIn(f"{local_sha}  [local_driver@main, local, dirty]", output)
        diagnostic = api.EntityCategory.DIAGNOSTIC
        self.assertCountEqual(sensors, [
            ("base Git-Commit", diagnostic, self.current),
            ("My Heating", diagnostic, self.heating_sha[:8]),
            ("plugin Git-Commit", diagnostic, component_sha),
            ("remote_driver Git-Commit", diagnostic, remote_sha),
            ("local_driver Git-Commit", diagnostic, local_sha),
        ])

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
