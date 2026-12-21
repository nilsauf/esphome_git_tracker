# ESPHome Package Commit

Which version of your Git package is running on your device? The `package_commit` text sensor shows the full commit hash of the package repository in Home Assistant. ESPHome reads the hash from its local checkout when it generates the firmware. The device publishes the value at startup and needs no access to the Git server.

For `github://user/heating/common.yaml@main`, look for **user⁄heating Git-Commit** under **Diagnostics** on the device page. The hash identifies a commit in the entire repository. It can change even when `common.yaml` stays the same.

## Quick start with the Home Assistant add-on

You need a working device YAML file with the ESPHome API enabled and a package hosted in Git. The examples below are snippets for that file.

1. Extract the ZIP. Copy the [components/package_commit](components/package_commit) directory and all its files into `/config/esphome/components/package_commit/`. This example assumes that your device YAML file is directly under `/config/esphome/`.
2. Open your device YAML file in ESPHome Device Builder. If you already use a Git package, keep its existing entry. Otherwise, replace `user/heating/common.yaml@main` with your package source.
3. Add the entries below. For sections that already exist, merge in the missing entries so each top-level YAML key appears only once.

```yaml
packages:
  common: github://user/heating/common.yaml@main

external_components:
  - source:
      type: local
      path: components
    components: [package_commit]

package_commit:
```

Compile and install the firmware. Search the build log for `Package Commit`. After the device restarts, compare the ID in the log with the sensor value in Home Assistant. The configuration above displays the full hash in both places.

## Track Git packages and external components

The empty top-level `package_commit:` section enables automatic tracking. It creates diagnostic text sensors for Git packages, nested packages and Git sources under `external_components`. To keep the earlier package-only behavior, set `track_external_components: false`. Several YAML files from the same checkout share a sensor. If you add another Git package, its sensor appears after you build and install the new firmware.

To switch from the single-sensor setup, replace the bare `text_sensor` entry or the import of `sensor.yaml` with `package_commit:`. Keep your package sources and `external_components`. Existing configurations without the new top-level section retain their original behavior.

| Option | Default | Effect |
| --- | --- | --- |
| `track_all` | `true` | Automatically register Git packages. Also sets the default for external Git components. |
| `track_external_components` | Same as `track_all` | Track ESPHome-managed Git sources under `external_components`. Set this to `true` with `track_all: false` to track external Git components without packages. |
| `track_local_repositories` | `false` | Track Git repositories containing local components declared under `external_components`. Independent of the other two switches. |
| `include_self` | `false` | Add a sensor for the commit of the component code itself. This works even if you load the component only through `external_components`. It requires an actual Git checkout. |
| `exclude` | `[]` | Skip automatic sensors for matching repositories across all refs. Use an exact path such as `user/repo`, a full clone URL for a specific server, or the directory name for a local Git source. |

For example, the following configuration tracks all packages except `user/test-repo`. It also reports the component's own commit and gives the heating sensor a custom name.

```yaml
packages:
  heating: &heating github://user/heating/common.yaml@main
  base: github://user/base/common.yaml@main
  test: github://user/test-repo/test.yaml@main

external_components:
  - source: github://user/esphome-package-commit@main
    components: [package_commit]

package_commit:
  track_all: true
  include_self: true
  exclude:
    - user/test-repo

text_sensor:
  - platform: package_commit
    source: *heating
    name: "Heating firmware"
```

An explicit sensor for a source takes precedence over automatic generation, even if its repository is excluded. Its name, icon, category and filters still apply. Use `source` to identify the package when several are loaded. The exclusion list only affects sensor generation. ESPHome still loads the packages.

If automatic names collide, the component adds the ref, then the host if needed. For example, two branches may appear as `user⁄base Git-Commit (main)` and `user⁄base Git-Commit (dev)`. Use explicit names to keep entity names stable when changing branches.

The optional `include_self` sensor uses the actual tracker checkout, even if a package from that repository uses a different ref. Its commit still appears separately in the log.

### Track external components and local repositories

Keep your existing `external_components` entries. You can use this configuration even without any Git packages.

```yaml
package_commit:
  track_external_components: true
  track_local_repositories: true
```

ESPHome-managed Git sources include GitHub shorthand, other Git servers and `type: git` with a `file://` URL. The tracker reads the checkout that ESPHome already prepared. It never refreshes that checkout itself.

For a local path, the tracker checks the components allowed by the source's `components` list, or all available components when omitted. Each module's nearest Git checkout must contain its `__init__.py` at HEAD. Plain copies are skipped. The tracker does not scan unrelated repositories, local YAML includes or the configuration directory for other projects. The local name comes from the repository directory. Use that name in `exclude`.

If a local checkout has staged or unstaged changes to tracked files anywhere in the repository, the build and startup logs show `dirty`. Untracked files are ignored. The sensor still publishes HEAD. Uncommitted edits cannot be reconstructed from that hash. For external and local components the logs also include an exact Git tag if available.

**Shared repositories.** ESPHome keeps separate caches for packages and external components. For the same repository and ref, identical commits share an automatic sensor. If the checkouts differ, the build warns and creates separate sensors labeled `[packages]` and `[external_components]`. Different refs retain their own sensors.

To override the name or filters, use a manual `text_sensor` with the same `source`. A GitHub component shorthand without a YAML filename or a block with `type: git`, `url` and optional `ref` selects the external checkout. An untyped URL and ref selects the package first. For a local source, use `type: local` and `path`. If one directory contains multiple repositories, specify the module subdirectory. See the [complete example](examples/externe-komponenten.yaml).

## Check all tracked versions during the build and at startup

During code generation, ESPHome prints one INFO summary for the component and all `package_commit` sensors. No extra YAML is required. For example, three sensors tracking two sources with a tagged component release produce a summary like this one.

```text
INFO Package Commit: package_commit v1.2.3 = bd0bda0bdd3fc9f05c1f67ce0034d9153153cd30  [github.com/user/esphome-package-commit@v1.2.3]
INFO Package Commit: tracked Git sources (2)
INFO Package Commit (team⁄repo Git-Commit) = 91b4be230b0350eceb012c4795f304d983a5bdab  [git.example.org/team/repo@main]
INFO Package Commit (Extras Git-Commit, Extras short) = 274ea83db16c5e118d8466ddb3ef468781012f46  [gitlab.com/user/repo@main]
```

Each tracked checkout appears with its associated sensor names. Matching automatic sources share one line. Different branches or tags get separate lines. An omitted ref appears as `HEAD`. The log always shows the full commit embedded in the firmware, even when a sensor filter shortens the value in Home Assistant.

The first line identifies the component code loaded through `external_components`. It reports the full commit and, when available, a Git tag pointing directly at that commit. An explicitly fetched matching tag takes priority. An untagged commit shows only the hash and source. The component never fetches tags or infers a release from a branch name.

The component line is independent of the tracked source count and package selection. Even if you load `sensor.yaml` at a different ref, the first line identifies the actual component checkout. The summary omits URL credentials, query strings, and local parent directories.

For a local installation, keep the full repository including `.git/` and point the local component path at its `components/` directory to retain the component revision. If you copy only the component files, the first line reports `Git metadata unavailable`. Package sensors still work normally.

To see the summary without compiling the firmware, run `esphome compile --only-generate device.yaml` with your device file.

### Device startup log

The device prints the same summary at INFO level under the `package_commit` tag during ESPHome's startup configuration dump. An API client can request another configuration dump after connecting. Each dump contains one summary, even if several sensors track the same source. The device uses the embedded values without contacting the Git server.

If your device already has `logger:` enabled at INFO or a more verbose level, no changes are needed. Otherwise, add or adjust the top-level logger section.

```yaml
logger:
  level: INFO
```

With logging disabled or filtered to WARN or ERROR, the build log still includes the summary and the sensors still publish their values. If a long line is cut off, increase `tx_buffer_size` under `logger`.

## Load the component directly from Git

If you host this repository on a Git server, you can skip the local copy. Replace `user/esphome-package-commit` with your component repository. Its root must contain `components/package_commit/`. To use the package option, include [sensor.yaml](sensor.yaml) at the root as well.

### Configure the sensor yourself

Replace only the `external_components` section in the quick start. Keep `package_commit:` for automatic tracking, or use individual sensors as described below.

```yaml
external_components:
  - source: github://user/esphome-package-commit@main
    components: [package_commit]
```

### Load one sensor through sensor.yaml

This example loads the sensor as a package. Omit the separate `text_sensor` entry. The sensor automatically selects `user/heating`.

```yaml
packages:
  common: github://user/heating/common.yaml@main
  commit_sensor: github://user/esphome-package-commit/sensor.yaml@main

external_components:
  - source: github://user/esphome-package-commit@main
    components: [package_commit]
```

### Use your own Git server

For Gitea, Forgejo, self-hosted GitLab, or another Git server that ESPHome can reach, use the clone URL. The following example produces a sensor named `team⁄home⁄Smart-Home Git-Commit`.

```yaml
packages:
  common:
    url: https://git.example.org/team/home/Smart-Home.git
    ref: main
    files: [common.yaml]
  commit_sensor:
    url: &sensor_url https://git.example.org/team/esphome-package-commit.git
    ref: main
    files: [sensor.yaml]

external_components:
  - source:
      type: git
      url: *sensor_url
      ref: main
    components: [package_commit]
```

For private repositories, configure authentication for each Git source in ESPHome using local `!secret` entries. The text sensor itself needs no credentials.

## Select a package manually

You can still configure `text_sensor` entries without adding the top-level `package_commit:` section. The following selection rules apply to each individual sensor when its `source` is omitted.

| Git packages loaded | Automatic selection |
| --- | --- |
| One package repository | That repository |
| The component repository and one other package repository | The other repository |
| Only the component repository loaded as a package | The component repository |
| Several sources remain | Set `source` for each sensor. |
| No Git packages | Add a Git repository under `packages`. |

The sensor also considers packages loaded indirectly. It counts each URL and ref combination once. Different branches count as separate sources. A local `!include` or a repository listed only under `external_components` does not count as a Git package.

Set `source` to select a loaded package explicitly. This setting takes precedence, even for the component's own repository. A YAML anchor in the same file is a convenient way to reuse a source. The following snippet assumes you kept the `external_components` section from the quick start.

```yaml
packages:
  heating: &heating github://user/heating/common.yaml@main
  extras: &extras gitlab://user/repo/extras.yaml@main

text_sensor:
  - platform: package_commit
    source: *heating
  - platform: package_commit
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

To use a custom name and display the first 12 characters of the hash, add this override to the single-package quick start.

```yaml
text_sensor:
  - platform: package_commit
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

ESPHome caches packages and external components separately. To check for updates when ESPHome loads the configuration, set `refresh: always` alongside `ref` in the long-form package definition. For the external component, place `refresh: always` at the same level as `components`. Avoid concurrent updates to the same checkout during code generation.

The component uses internal ESPHome functions. Testing covered ESPHome 2026.12.1 with local Git repositories, a native host build, and ESP32 code generation. Testing in the Home Assistant add-on and on physical hardware is still pending.

See the examples for [automatic tracking](examples/track-all.yaml), [local loading](examples/beispiel.yaml), [shorthand syntax](examples/kurzform.yaml), [a Git component](examples/git.yaml), and [a Git package](examples/git-paket.yaml).

## Run the tests

[GitHub Actions](.github/workflows/tests.yml) runs the full suite on every push to any branch or tag. It builds ESP32 firmware for `esp32dev` and runs the native host firmware on Linux. Tests compare the build and startup logs, read the sensors through the ESPHome API and check the values against local Git commits. No Home Assistant instance, hardware or repository secrets are required.

To run the tests locally, use a Git checkout, Python 3.12 in a virtual environment, Git and a C++20 compiler. From the repository root, run

```bash
python -m pip install -r tests/requirements.txt
python -B -m unittest discover -s tests -v
```

By default, the local ESP32 test checks generated C++ without downloading the ESP32 toolchain. To compile the firmware as in CI, allow ESPHome to download ESP-IDF and its tools and run

```bash
PACKAGE_COMMIT_BUILD_ESP32=1 python -B -m unittest discover -s tests -v
```
