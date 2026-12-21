"""Validate tracking options and inspect ESPHome's generated C++."""

import shutil

from support import CompilerTestCase, PROJECT, git


COPIED_TRACKER = "git_tracker:\n  track: {self: false}\n"


class TrackingTest(CompilerTestCase):
    def test_independent_tracking_switches(self):
        _, tracker_sha, source, _ = self.shared_tracker()
        external, external_sha = self.component_repo("external_driver")
        _, local_sha = self.component_repo("local_driver")
        yaml = f"""\
  - source: {{type: git, url: "{external.as_uri()}", ref: main}}
    components: [external_driver]
  - source: local_driver/components
    components: [local_driver]
""" + self.packages + "git_tracker:\n"
        packages = {self.current, self.heating_sha}
        defaults = packages | {external_sha, tracker_sha}
        for options, expected in [
            ("", defaults),
            ("  track: {}", defaults),
            ("  track: {self: false}", packages | {external_sha}),
            ("  track: {packages: false}", {external_sha, tracker_sha}),
            ("  track: {external_components: false}", packages | {tracker_sha}),
            ("  track: {local_repositories: true}", defaults | {local_sha}),
            ("  track: {packages: false, external_components: false, local_repositories: true}",
             {local_sha, tracker_sha}),
            ("  track: {packages: false, external_components: false}", {tracker_sha}),
            ("  track: {packages: false, external_components: false, self: false}", set()),
            ("  track: {packages: false}\n  exclude: [external_driver]", {tracker_sha}),
        ]:
            with self.subTest(options=options):
                cpp, _ = self.generate(yaml + options, source)
                self.assertEqual(cpp.count("->set_commit("), len(expected))
                for sha in expected:
                    self.assertIn(f'->set_commit("{sha}")', cpp)

    def test_reject_flat_tracking_options(self):
        for option in ["track_all", "track_external_components", "track_local_repositories",
                       "include_self"]:
            with self.subTest(option=option):
                self.generate(self.packages + f"git_tracker:\n  {option}: true\n", error=option)

    def test_external_only_manual_and_excluded(self):
        repo, sha = self.component_repo("display_driver")
        git(repo, "tag", "v2")
        external = f"""\
  - source: &display {{type: git, url: "{repo.as_uri()}", ref: v2}}
    components: [display_driver]
"""
        cpp, log = self.generate(external + COPIED_TRACKER)
        self.assertEqual(cpp.count("->set_commit("), 1)
        self.assertIn(f"(display_driver Git-Commit) = {sha}", log)
        self.assertIn("[display_driver@v2, tag v2]", log)
        self.assertNotIn(str(self.root), "\n".join(
            line for line in log.splitlines() if "Git Tracker" in line
        ))
        for config in [
            COPIED_TRACKER + "  exclude: [display_driver]",
            "git_tracker:\n  track: {self: false, external_components: false}",
            "git_tracker:\n  track: {self: false, packages: false, external_components: false}",
        ]:
            cpp, _ = self.generate(external + self.packages + config)
            self.assertNotIn(sha, cpp)
        cpp, log = self.generate(external + self.packages + """\
git_tracker:
  track:
    self: false
    packages: false
    external_components: true
text_sensor:
  - platform: git_tracker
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
        cpp, _ = self.generate(local + self.packages + COPIED_TRACKER)
        self.assertNotIn(sha, cpp)
        config = local + "git_tracker:\n  track: {self: false, local_repositories: true}\n"
        cpp, log = self.generate(config)
        self.assertEqual(cpp.count("->set_commit("), 1)
        self.assertIn(f"(local_driver Git-Commit) = {sha}  [local_driver@main]", log)
        (repo / "components/local_driver/__init__.py").write_text("# changed\n")
        cpp, log = self.generate(config)
        self.assertIn("[local_driver@main, dirty]", log)
        self.assertIn(f'->set_commit("{sha}")', cpp)
        self.assertNotIn(str(self.root), "\n".join(
            line for line in log.splitlines() if "Git Tracker" in line
        ))
        cpp, _ = self.generate(config + "  exclude: [local_driver]\n")
        self.assertNotIn(sha, cpp)
        cpp, log = self.generate(config + """\
text_sensor:
  - platform: git_tracker
    source: *driver
    name: Local version
""")
        self.assertEqual(cpp.count("->set_commit("), 1)
        self.assertIn(f"(Local version) = {sha}", log)
        self.generate(local + """\
text_sensor:
  - platform: git_tracker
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
git_tracker:
  track: {self: false, local_repositories: true}
"""
        cpp, _ = self.generate(config)
        self.assertIn(commits["driver_a"], cpp)
        self.assertNotIn(commits["driver_b"], cpp)
        config = config.replace("[driver_a]", "[driver_a, driver_b]")
        cpp, log = self.generate(config + """\
text_sensor:
  - platform: git_tracker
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
""" + COPIED_TRACKER
        cpp, log = self.generate(yaml)
        self.assertEqual(cpp.count("->set_commit("), 1)
        self.assertIn(f"Git Tracker [Package + External] (shared_driver Git-Commit) = {first}  [shared_driver@main]", log)
        manual = """\
text_sensor:
  - platform: git_tracker
    source: *driver
    name: Driver
"""
        cpp, log = self.generate(yaml + manual)
        self.assertEqual(cpp.count("->set_commit("), 1)
        self.assertIn(f"(Driver) = {first}", log)
        git(repo, "commit", "-qm", "Package update", "--allow-empty")
        second = git(repo, "rev-parse", "--short", "HEAD")
        cpp, log = self.generate(yaml)
        self.assertIn("Unterschiedliche Commits für shared_driver@main", log)
        self.assertEqual(cpp.count("->set_commit("), 2)
        self.assertIn(f"(shared_driver Git-Commit [packages]) = {second}", log)
        self.assertIn(f"(shared_driver Git-Commit [external_components]) = {first}", log)
        cpp, log = self.generate(yaml + manual)
        self.assertEqual(cpp.count("->set_commit("), 2)
        self.assertIn(f"(Driver) = {first}", log)
        self.assertIn(f"(shared_driver Git-Commit [packages]) = {second}", log)

    def test_manual_sensor_skips_the_component_repository(self):
        plugin, _, source, _ = self.shared_tracker()
        git(plugin, "tag", "v1")
        cpp, log = self.generate(f"""\
packages:
  settings:
    url: "{plugin.as_uri()}"
    ref: v1
    files: [settings.yaml]
  base:
    url: "{self.base.as_uri()}"
    files: [one.yaml]
text_sensor:
  - platform: git_tracker
""", source)
        self.assertEqual(cpp.count("->set_commit("), 1)
        self.assertIn(f'->set_commit("{self.current}")', cpp)
        self.assertIn(f"(base Git-Commit) = {self.current}", log)

    def test_copied_tracker_does_not_report_configuration_commit(self):
        git(self.root, "init", "-qb", "main")
        git(self.root, "add", "components")
        git(self.root, "commit", "-qm", "Copy tracker into device configuration")
        self.generate(self.packages + "git_tracker:\n", error="track.self benötigt")
        cpp, log = self.generate(self.packages + COPIED_TRACKER)
        self.assertIn("Git Tracker (Git metadata unavailable)", log)
        self.assertNotIn(git(self.root, "rev-parse", "--short", "HEAD"), cpp)

    def test_nested_duplicate_and_distinct_refs(self):
        cpp, log = self.generate(self.packages + COPIED_TRACKER)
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
git_tracker:
  track: {{self: false, packages: true}}
"""
        cpp, log = self.generate(multiple)
        self.assertEqual(cpp.count("->set_commit("), 3)
        self.assertIn(f"(base Git-Commit (main)) = {self.current}", log)
        self.assertIn(f"(base Git-Commit (v1)) = {self.v1}", log)
        self.assertIn("tracked Git sources (3)", log)
        cpp, log = self.generate(multiple + f"""\
text_sensor:
  - platform: git_tracker
    source: {{url: "{self.base.as_uri()}", ref: v1}}
    entity_category: config
""")
        self.assertEqual(cpp.count("->set_commit("), 3)
        self.assertIn(f"(base Git-Commit (main)) = {self.current}", log)
        self.assertIn(f"(base Git-Commit) = {self.v1}", log)

    def test_manual_precedence_and_filtering(self):
        manual = f"""\
text_sensor:
  - platform: git_tracker
    source: {{url: "{self.heating.as_uri()}", ref: main}}
    name: My Heating
    entity_category: config
    filters:
      - lambda: return x.substr(0, 5);
"""
        for sections in [COPIED_TRACKER + manual, manual + COPIED_TRACKER]:
            cpp, log = self.generate(self.packages + sections)
            self.assertEqual(cpp.count("->set_commit("), 2)
            self.assertIn(f"(My Heating) = {self.heating_sha}", log)
            self.assertIn("category:config", cpp)
            self.assertIn("x.substr(0, 5)", cpp)
        for config in [
            "git_tracker:\n  track: {self: false, packages: false}\n",
            COPIED_TRACKER + "  exclude: [base, heating]\n",
            COPIED_TRACKER + f'  exclude: ["{self.base.as_uri()}"]\n',
        ]:
            cpp, log = self.generate(self.packages + config + manual)
            self.assertEqual(cpp.count("->set_commit("), 1)
            self.assertIn(f"(My Heating) = {self.heating_sha}", log)
            self.assertNotIn(self.current, cpp)

    def test_component_checkout_is_independent_of_its_yaml_package(self):
        plugin = self.root / "plugin"
        shutil.copytree(PROJECT / "components", plugin / "components")
        (plugin / "settings.yaml").write_text("substitutions: {setting: enabled}\n")
        released = self.commit(plugin)
        git(plugin, "tag", "v1")
        git(plugin, "commit", "-qm", "Newer", "--allow-empty")
        latest = git(plugin, "rev-parse", "--short", "HEAD")
        src = f'{{type: git, url: "{plugin.as_uri()}", ref: v1}}'
        packages = self.packages + f"""\
  settings:
    url: "{plugin.as_uri()}"
    ref: main
    files: [settings.yaml]
"""
        for options, count, include_self in [
            ("", 3, True),
            ("track: {self: false}", 2, False),
            ("track: {self: true, packages: false, external_components: false}", 1, True),
        ]:
            cpp, log = self.generate(packages + "git_tracker:\n  " + options, src)
            self.assertEqual(cpp.count("->set_commit("), count)
            self.assertNotIn(latest, cpp)
            self.assertIn(f"Git Tracker v1 = {released}", log)
            self.assertEqual(cpp.count(f'->set_commit("{released}")'), int(include_self))

    def test_self_same_commit_keeps_manual_sensor(self):
        _, sha, source, config = self.shared_tracker()
        cpp, log = self.generate(config, source)
        self.assertEqual(cpp.count("->set_commit("), 1)
        self.assertIn(f'->set_commit("{sha}")', cpp)
        self.assertIn(f"(My Package) = {sha}  [plugin@main]", log)
        self.assertIn(f"Git Tracker = {sha}  [plugin@main]", log)
        self.assertNotIn("Unterschiedliche Commits", log)

    def test_self_keeps_distinct_cached_revision_with_manual_package(self):
        plugin, first, source, config = self.shared_tracker()
        self.generate(config, source)
        # Only the package refreshes. The tracker code stays on its first checkout.
        git(plugin, "commit", "-qm", "Package update", "--allow-empty")
        second = git(plugin, "rev-parse", "--short", "HEAD")
        cpp, log = self.generate(config, source)
        self.assertIn(
            f"Unterschiedliche Commits für plugin@main: packages={second}, self={first}", log
        )
        self.assertIn(f"Git Tracker = {first}", log)
        self.assertIn(f"(My Package) = {second}", log)
        self.assertEqual(cpp.count("->set_commit("), 2)
        for sha in [first, second]:
            self.assertIn(f'->set_commit("{sha}")', cpp)

    def test_excluded_tracker_still_logs_its_revision(self):
        _, sha, source, _ = self.shared_tracker()
        cpp, log = self.generate(self.packages + """\
git_tracker:
  track: {self: true}
  exclude: [plugin]
""", source)
        self.assertIn(f"Git Tracker = {sha}", log)
        self.assertNotIn(f'->set_commit("{sha}")', cpp)
        self.assertEqual(cpp.count("->set_commit("), 2)

    def test_duplicate_manual_entries_keep_names_and_filters(self):
        cpp, log = self.generate(self.packages + COPIED_TRACKER + f"""\
  exclude: [base]
text_sensor:
  - platform: git_tracker
    name: Heating long
    source: &repo {{url: "{self.heating.as_uri()}", ref: main}}
  - platform: git_tracker
    name: Heating short
    source: *repo
    filters:
      - lambda: return x.substr(0, 5);
""")
        self.assertEqual(cpp.count(f'->set_commit("{self.heating_sha}")'), 2)
        self.assertIn("x.substr(0, 5)", cpp)
        self.assertIn("tracked Git sources (1)", log)
        self.assertIn(f"(Heating long, Heating short) = {self.heating_sha}", log)

    def test_unnamed_manual_sensor_logs_generated_id(self):
        cpp, log = self.generate(self.packages + COPIED_TRACKER + f"""\
text_sensor:
  - platform: git_tracker
    name: ""
    source: {{url: "{self.heating.as_uri()}", ref: main}}
""")
        variable = next(
            line.strip().split("->")[0] for line in cpp.splitlines()
            if f'->set_commit("{self.heating_sha}")' in line
        )
        self.assertIn(f"({variable}) = {self.heating_sha}", log)

    def test_clear_errors(self):
        self.generate(COPIED_TRACKER, error="Keine Git-Pakete")
        self.generate(self.packages + "git_tracker:\n  track: {self: true}",
                      error="track.self benötigt")
        self.generate(self.packages + "text_sensor:\n  - platform: git_tracker",
                      error="erkennt 2 Git-Paketquellen")
