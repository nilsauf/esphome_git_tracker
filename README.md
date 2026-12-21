# ESPHome Package Commit

Which version of your Git package is running on your device? The `package_commit` text sensor shows the full commit hash of the package repository in Home Assistant. ESPHome reads the hash from its local checkout when it generates the firmware. The device publishes the value at startup and needs no access to the Git server.

For `github://user/heating/common.yaml@main`, look for **user⁄heating Git-Commit** under **Diagnostics** on the device page. The hash identifies a commit in the entire repository. It can change even when `common.yaml` stays the same.

## Quick start with the Home Assistant add-on

You need a working device YAML file with the ESPHome API enabled and a package hosted in Git. The examples below are snippets for that file.

1. Extract the ZIP. Copy the [components/package_commit](components/package_commit) directory and all three files into `/config/esphome/components/package_commit/`. This example assumes that your device YAML file is directly under `/config/esphome/`.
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

text_sensor:
  - platform: package_commit
```

Compile and install the firmware. Search the build log for `Package Commit`. After the device restarts, compare the ID in the log with the sensor value in Home Assistant. The configuration above displays the full hash in both places.

## Check all tracked versions during the build and at startup

During code generation, ESPHome prints one INFO summary for the component and all `package_commit` sensors. No extra YAML is required. For example, three sensors tracking two sources with a tagged component release produce a summary like this one.

```text
INFO Package Commit: package_commit v1.2.3 = bd0bda0bdd3fc9f05c1f67ce0034d9153153cd30  [github.com/user/esphome-package-commit@v1.2.3]
INFO Package Commit: tracked Git sources (2)
INFO Package Commit (team⁄repo Git-Commit) = 91b4be230b0350eceb012c4795f304d983a5bdab  [git.example.org/team/repo@main]
INFO Package Commit (Extras Git-Commit, Extras short) = 274ea83db16c5e118d8466ddb3ef468781012f46  [gitlab.com/user/repo@main]
```

Each repository URL and ref combination appears once, with all associated sensor names. Different branches or tags get separate lines. An omitted ref appears as `HEAD`. The log always shows the full commit embedded in the firmware, even when a sensor filter shortens the value in Home Assistant.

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

Replace only the `external_components` section in the quick start. You can then customize the entry under `text_sensor`.

```yaml
external_components:
  - source: github://user/esphome-package-commit@main
    components: [package_commit]
```

### Use the default settings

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

## Select a package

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

To use a custom name and display the first 12 characters of the hash, replace the sensor entry in the quick start with the following snippet.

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

See the examples for [local loading](examples/beispiel.yaml), [shorthand syntax](examples/kurzform.yaml), [a Git component](examples/git.yaml), and [a Git package](examples/git-paket.yaml).
