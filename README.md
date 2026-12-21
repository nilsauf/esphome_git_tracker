# ESPHome Git Tracker

Git Tracker shows the Git commits of your ESPHome packages, external components and local component repositories as diagnostic text sensors in Home Assistant. ESPHome reads each checkout when it generates the firmware. The device publishes the full commit hashes at startup without contacting a Git server.

## Install from GitHub

In ESPHome Device Builder, open your device YAML and add the following snippet. ESPHome downloads Git Tracker directly from GitHub. If you already have an `external_components:` list, append the Git Tracker entry to it.

```yaml
external_components:
  - source: github://nilsauf/esphome_git_tracker@main
    components: [git_tracker]

git_tracker:
```

The empty `git_tracker:` section automatically tracks your existing Git packages and Git-based external components. If Git Tracker is your only Git source, add `track: {self: true}` under `git_tracker:` to create a sensor for the tracker itself.

Compile and install the firmware. Search the build log for `Git Tracker`. With the ESPHome API enabled, you can compare the hashes in the log with the sensors under **Diagnostics** on the device page in Home Assistant.

For example, the package `github://user/heating/common.yaml@main` creates a sensor named **user⁄heating Git-Commit**. Its hash identifies a commit in the entire repository. It can change even when `common.yaml` stays the same.

## Migrate from package_commit

This release changes the component name and configuration. It does not accept the previous keys. Update the component code and the device YAML together.

1. Use the [GitHub source above](#install-from-github) or a revision of your own repository that contains `components/git_tracker/`. For a local installation, copy the complete directory.
2. Change `components: [package_commit]` to `components: [git_tracker]` and each manual `platform: package_commit` to `platform: git_tracker`. If you import `sensor.yaml`, update that package to the same revision.
3. Rename the top-level `package_commit:` section to `git_tracker:`. Move the tracking switches under `track:` using the table below. Keep `exclude:` alongside `track:`.

| Previous key | New key under `git_tracker` |
| --- | --- |
| `track_all` | `track.packages` |
| `track_external_components` | `track.external_components` |
| `track_local_repositories` | `track.local_repositories` |
| `include_self` | `track.self` |
| `exclude` | `exclude` |

**If you used `track_all: false`**, set both `packages: false` and `external_components: false` under `track:` to disable both. Previously the second setting inherited the first. Existing manual names and the naming format for repository sensors are unchanged.

## Track Git packages and external components

An empty `git_tracker:` section enables automatic tracking with the following defaults. All four switches are independent. You can omit any setting you want to keep at its default.

```yaml
git_tracker:
  track:
    packages: true
    external_components: true
    local_repositories: false
    self: false
  exclude: []
```

| Option | Effect |
| --- | --- |
| `track.packages` | Track Git packages, including packages loaded by other packages. Several YAML files from one checkout share a sensor. |
| `track.external_components` | Track ESPHome-managed Git sources under `external_components`. |
| `track.local_repositories` | Track Git repositories containing local components declared under `external_components`. |
| `track.self` | Add a sensor for the tracker itself. Requires a Git checkout. |
| `exclude` | Skip automatic sensors for matching repositories across all refs. Use an exact path such as `user/repo`, a full clone URL for a specific server, or the directory name for a local Git source. |

To switch from the single-sensor setup, replace the bare `text_sensor` entry or the import of `sensor.yaml` with `git_tracker:`. Keep your package sources and `external_components`. Build and install the firmware for new sensors to appear in Home Assistant.

For example, the following configuration tracks all packages except `user/test-repo`. It also reports the component's own commit and gives the heating sensor a custom name.

```yaml
packages:
  heating: &heating github://user/heating/common.yaml@main
  base: github://user/base/common.yaml@main
  test: github://user/test-repo/test.yaml@main

external_components:
  - source: github://nilsauf/esphome_git_tracker@main
    components: [git_tracker]

git_tracker:
  track:
    self: true
  exclude:
    - user/test-repo

text_sensor:
  - platform: git_tracker
    source: *heating
    name: "Heating firmware"
```

An explicit sensor for a source takes precedence over automatic generation, even if its repository is excluded. Its name, icon, category and filters still apply. Use `source` to identify the package when several are loaded. The exclusion list only affects sensor generation. ESPHome still loads the packages.

If automatic names collide, the component adds the ref, then the host if needed. For example, two branches may appear as `user⁄base Git-Commit (main)` and `user⁄base Git-Commit (dev)`. Use explicit names to keep entity names stable when changing branches.

The optional `track.self` sensor uses the actual tracker checkout, even if a package from that repository uses a different ref. Its commit still appears separately in the log. When a manual package sensor uses the same repository and ref, it replaces the tracker sensor only if both checkouts have the same commit. Otherwise the build warns and keeps both sensors.

### Track external components and local repositories

Keep your existing `external_components` entries. You can use this configuration even without any Git packages.

```yaml
git_tracker:
  track:
    packages: false
    external_components: true
    local_repositories: true
```

ESPHome-managed Git sources include GitHub shorthand, other Git servers and `type: git` with a `file://` URL. The tracker reads the checkout that ESPHome already prepared. It never refreshes that checkout itself.

For a local path, the tracker checks the components allowed by the source's `components` list, or all available components when omitted. Each module's nearest Git checkout must contain its `__init__.py` at HEAD. Plain copies are skipped. The tracker does not scan unrelated repositories, local YAML includes or the configuration directory for other projects. The local name comes from the repository directory. Use that name in `exclude`.

If a local checkout has staged or unstaged changes to tracked files anywhere in the repository, the build and startup logs show `dirty`. Untracked files are ignored. The sensor still publishes HEAD. Uncommitted edits cannot be reconstructed from that hash. For external and local components the logs also include an exact Git tag if available.

**Shared repositories.** ESPHome keeps separate caches for packages and external components. For the same repository and ref, identical commits share an automatic sensor. If the checkouts differ, the build warns and creates separate sensors labeled `[packages]` and `[external_components]`. Different refs retain their own sensors.

To override the name or filters, use a manual `text_sensor` with the same `source`. A GitHub component shorthand without a YAML filename or a block with `type: git`, `url` and optional `ref` selects the external checkout. An untyped URL and ref selects the package first. For a local source, use `type: local` and `path`. If one directory contains multiple repositories, specify the module subdirectory. See the [complete example](examples/externe-komponenten.yaml).

## Check all tracked versions during the build and at startup

During code generation, ESPHome prints one INFO summary for the component and all `git_tracker` sensors. No extra YAML is required. This example shows three sensors tracking two sources.

```text
INFO Git Tracker = a4675a0865fec5744de20820e84c56b0e1428c80  [github.com/nilsauf/esphome_git_tracker@main]
INFO Git Tracker: tracked Git sources (2)
INFO Git Tracker [Package] (team⁄repo Git-Commit) = 91b4be230b0350eceb012c4795f304d983a5bdab  [git.example.org/team/repo@main]
INFO Git Tracker [External] (Extras Git-Commit, Extras short) = 274ea83db16c5e118d8466ddb3ef468781012f46  [gitlab.com/user/repo@main]
```

Each line identifies the source as `[Package]`, `[External]` or `[Local]` and lists the associated sensor names. Matching automatic sources share one line. Different branches or tags get separate lines. An omitted ref appears as `HEAD`. The log always shows the full commit embedded in the firmware, even when a sensor filter shortens the value in Home Assistant.

The first line identifies the component code loaded through `external_components`. It reports the full commit and, when available, a Git tag pointing directly at that commit. An explicitly fetched matching tag takes priority. An untagged commit shows only the hash and source. The component never fetches tags or infers a release from a branch name.

The component line is independent of the tracked source count and package selection. Even if you load `sensor.yaml` at a different ref, the first line identifies the actual component checkout. The summary omits URL credentials, query strings, and local parent directories.

To see the summary without compiling the firmware, run `esphome compile --only-generate device.yaml` with your device file.

### Device startup log

The device prints the same summary at INFO level under the `git_tracker` tag during ESPHome's startup configuration dump. An API client can request another configuration dump after connecting. Each dump contains one summary, even if several sensors track the same source. The device uses the embedded values without contacting the Git server.

If your device already has `logger:` enabled at INFO or a more verbose level, no changes are needed. Otherwise, add or adjust the top-level logger section.

```yaml
logger:
  level: INFO
```

With logging disabled or filtered to WARN or ERROR, the build log still includes the summary and the sensors still publish their values. If a long line is cut off, increase `tx_buffer_size` under `logger`.

## Track one Git package with sensor.yaml

To track just one package, keep the GitHub component source and replace the top-level `git_tracker:` section with the `commit_sensor` package shown below. [sensor.yaml](sensor.yaml) defines the text sensor for you. Replace `github://user/heating/common.yaml@main` with your own package source.

```yaml
packages:
  common: github://user/heating/common.yaml@main
  commit_sensor: github://nilsauf/esphome_git_tracker/sensor.yaml@main

external_components:
  - source: github://nilsauf/esphome_git_tracker@main
    components: [git_tracker]
```

The sensor automatically selects `user/heating` in this example. If you change `@main` to another branch or tag for Git Tracker, use the same ref for both `commit_sensor` and `external_components`.

## Other installation options

### Use your own Git server

To host Git Tracker on another Git server, keep `components/git_tracker/` and `sensor.yaml` at the repository root and use its clone URL. The following example produces a sensor named `team⁄home⁄Smart-Home Git-Commit`.

```yaml
packages:
  common:
    url: https://git.example.org/team/home/Smart-Home.git
    ref: main
    files: [common.yaml]
  commit_sensor:
    url: &sensor_url https://git.example.org/team/esphome-git-tracker.git
    ref: main
    files: [sensor.yaml]

external_components:
  - source:
      type: git
      url: *sensor_url
      ref: main
    components: [git_tracker]
```

For private repositories, configure authentication for each Git source in ESPHome using local `!secret` entries. The text sensor itself needs no credentials.

### Load a local copy

Copy [components/git_tracker](components/git_tracker) into a `components/` directory next to your device YAML. In the Home Assistant add-on, this is typically `/config/esphome/components/git_tracker/`. Replace the GitHub entry in `external_components` with the local source and keep `git_tracker:` for automatic tracking.

```yaml
external_components:
  - source:
      type: local
      path: components
    components: [git_tracker]
```

With only the component files, the build log reports `Git metadata unavailable` for Git Tracker. Package sensors still work normally. To retain the tracker revision, keep the full checkout including `.git/` and set `path` to its `components/` directory.

## Select a package manually

You can still configure `text_sensor` entries without adding the top-level `git_tracker:` section. The following selection rules apply to each individual sensor when its `source` is omitted.

| Git packages loaded | Automatic selection |
| --- | --- |
| One package repository | That repository |
| The component repository and one other package repository | The other repository |
| Only the component repository loaded as a package | The component repository |
| Several sources remain | Set `source` for each sensor. |
| No Git packages | Add a Git repository under `packages`. |

The sensor also considers packages loaded indirectly. It counts each URL and ref combination once. Different branches count as separate sources. A local `!include` or a repository listed only under `external_components` does not count as a Git package.

Set `source` to select a loaded package explicitly. This setting takes precedence, even for the component's own repository. A YAML anchor in the same file is a convenient way to reuse a source. The following snippet assumes you kept the `external_components` section from the [GitHub installation](#install-from-github).

```yaml
packages:
  heating: &heating github://user/heating/common.yaml@main
  extras: &extras gitlab://user/repo/extras.yaml@main

text_sensor:
  - platform: git_tracker
    source: *heating
  - platform: git_tracker
    source: *extras
    name: "Extras Git-Commit"
```

In the long form, `source` contains only `url` and an optional `ref`. Match the package values exactly, including any `.git` suffix. If the package omits `ref`, omit it from the sensor too. The [multiple sources example](examples/mehrere.yaml) shows both URL and shorthand syntax.

When identifying its own repository automatically, the component ignores the branch or tag. For this comparison, it treats HTTP(S) URLs with and without a trailing `.git` as equivalent. Different protocols or server aliases can prevent a match.

## Customize the display

| Option | Default | Effect |
| --- | --- | --- |
| `name` | `owner⁄repository Git-Commit` | Overrides the generated name. |
| `entity_category` | `diagnostic` | Set to `""` to remove the category. |
| `icon` | `mdi:git` | Changes the icon. |
| `filters` | None | Changes the published text. |

If you have one Git package, add this override to the [automatic tracking configuration](#install-from-github) to use a custom name and display the first 12 characters of the hash.

```yaml
text_sensor:
  - platform: git_tracker
    name: "Firmware version"
    filters:
      - lambda: return x.substr(0, 12);
```

The generated name includes the owner, groups, subgroups, and repository, preserving their original capitalization. The display name uses the Unicode fraction slash `⁄` (U+2044). Keep the regular `/` in source URLs. The display name omits the hostname, credentials, `.git` suffix, YAML filename, and branch. For `file://` sources, it shows only the final directory name.

If the name exceeds ESPHome's limit of 120 UTF-8 bytes, the component drops the ` Git-Commit` suffix first. If the path alone is too long or several sources share a display name, give each sensor a short, distinct name.

## Updates and troubleshooting

| Symptom | What to check |
| --- | --- |
| The hash stays the same after a push. | Check the build log to see whether ESPHome refreshed the checkout. Compile and install the new firmware. |
| ESPHome reports multiple sources. | Check for nested packages and different branches. Select the package with `source`. |
| The local checkout is missing. | Check the URL, ref, access permissions, and installed ESPHome version. |
| The sensor is missing from Home Assistant. | Check the installed firmware, the API connection, and the Diagnostics section. Renaming a sensor can change its entity ID. |

The GitHub setup follows the `main` branch when ESPHome refreshes its checkout. ESPHome caches packages and external components separately. To check for updates when ESPHome loads the configuration, set `refresh: always` alongside `ref` in the long-form package definition. For the external component, place `refresh: always` at the same level as `components`. Avoid concurrent updates to the same checkout during code generation.

The component uses internal ESPHome functions. Testing covered ESPHome 2026.12.1 with local Git repositories, a native host build, and ESP32 code generation. Testing in the Home Assistant add-on and on physical hardware is still pending.

See the examples for [automatic tracking](examples/tracking.yaml), [local loading](examples/beispiel.yaml), [shorthand syntax](examples/kurzform.yaml), [a Git component](examples/git.yaml), and [a Git package](examples/git-paket.yaml).

## How Git Tracker builds the firmware

ESPHome loads package and component checkouts before Git Tracker reads them. [SourceCatalog](components/git_tracker/catalog.py) maps the configuration to those checkouts and [GitRepository](components/git_tracker/git_repository.py) reads their revisions. Git Tracker keeps this state for one build.

The [tracking rules](components/git_tracker/tracking.py) produce an immutable plan. They compare repository, ref and commit before merging sources, preserve manual sensor options and assign unique automatic names. The tracker itself participates in this comparison when enabled. Its own log line always identifies the code checkout when available.

The [text sensor](components/git_tracker/text_sensor.py) embeds the planned hashes in the firmware. After ESPHome assigns the final sensor IDs, [reporting](components/git_tracker/reporting.py) formats a single version summary for the build log and the device startup log. The device only publishes the embedded values.

## Run the tests

[GitHub Actions](.github/workflows/tests.yml) runs the full suite on every push to any branch or tag. It builds ESP32 firmware for `esp32dev` and runs the native host firmware on Linux. Tests compare the build and startup logs, read the sensors through the ESPHome API and check the values against local Git commits. No Home Assistant instance, hardware or repository secrets are required.

You can run the selection, naming and reporting tests with Python 3.12 alone. The following command disables third-party packages and requires no ESPHome installation, Git executable or compiler.

```bash
python -B -S -m unittest discover -s tests/unit -t tests -v
```

To run the full suite locally, use a Git checkout, Python 3.12 in a virtual environment, Git and a C++20 compiler. From the repository root, run

```bash
python -m pip install -r tests/requirements.txt
python -B -m unittest discover -s tests -v
```

To run one group separately, use `-s tests/integration -t tests` for Git and ESPHome configuration tests or `-s tests/e2e -t tests` for firmware, API and log checks.

By default, the local ESP32 test checks generated C++ without downloading the ESP32 toolchain. To compile the firmware as in CI, allow ESPHome to download ESP-IDF and its tools and run

```bash
GIT_TRACKER_BUILD_ESP32=1 python -B -m unittest discover -s tests -v
```
