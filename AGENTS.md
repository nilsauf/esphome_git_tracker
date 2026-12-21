# Working in this repository

These instructions apply to the entire project, including documentation and examples.

## Git and delivery

**For every task, commit all your project changes to this existing repository.** This includes small fixes, documentation, examples, tests, and changes to this file. Continue the existing history on subsequent tasks.

1. Before editing, run `git rev-parse --show-toplevel`, `git status --short --branch`, and `git log -1 --oneline`. When working from a ZIP, extract the latest project version, including `.git/`. If the history is missing, look for the complete project archive in the available workspace. Report missing Git data instead of creating a replacement history.
2. Preserve other people's changes. Stage only your own files or hunks. Keep build artifacts, local test configurations, credentials, caches, and output ZIPs out of commits.
3. Run checks appropriate to the task. Review the staged changes with `git diff --cached` and `git diff --cached --check`. Make focused commits with short German subject lines, such as `fix: Paketquelle bei mehreren Branches eindeutig auswählen`. For Codex commits, use command-local Git options to keep the existing identity `OpenAI Codex <codex@openai.com>`.
4. After committing, run `git status --short --branch` and `git log -1 --oneline`. Leave none of your project changes uncommitted. If a commit fails, preserve the changes and report the specific error. Rewrite history only when explicitly requested. A local commit grants no permission to publish or push.
5. When delivering a ZIP, create it outside the repository and include the full `.git/` history. First check that the archive will exclude private Git configuration data and unrelated working files. Extract it into a separate directory and compare `git rev-parse HEAD` with the original. Run `git fsck --full` and check the working tree. Report the new commit IDs, the tests you ran, and any remaining limitations.

## Project layout

- [README.md](README.md) explains installation, configuration, and limitations for users. Keep the German examples in [examples](examples) up to date when the interface changes.
- [__init__.py](components/git_tracker/__init__.py) validates the top-level YAML and expands automatic sensors. [text_sensor.py](components/git_tracker/text_sensor.py) validates manual sensors and emits C++ code. [sensor.yaml](sensor.yaml) enables one default sensor.
- [context.py](components/git_tracker/context.py) owns the single build context, the immutable plan and final ESPHome entity bindings. Keep all caches scoped to this build.
- [catalog.py](components/git_tracker/catalog.py) isolates ESPHome source registries, selectors and cache paths. [git_repository.py](components/git_tracker/git_repository.py) owns all read-only Git operations through the provided command adapter.
- [model.py](components/git_tracker/model.py), [tracking.py](components/git_tracker/tracking.py) and [reporting.py](components/git_tracker/reporting.py) hold immutable values, selection rules and log formatting. Keep these modules independent of ESPHome.
- [git_tracker.h](components/git_tracker/git_tracker.h) publishes the embedded values and invokes the generated report callback.
- Run `python -B -m unittest discover -s tests -v` from the repository root. Add policy tests under `tests/unit`, real repository and configuration checks under `tests/integration` and firmware checks under `tests/e2e`. See the README for isolated commands.

## Behavior to preserve

- Read `HEAD` from each checkout that ESPHome uses. Compare the actual commits even for a manual package sharing the tracker URL and ref. Retain both sensors and warn if the commits differ. Keep the four `git_tracker.track` switches independent. By default enable packages and external Git components, and disable local repositories and the tracker itself. The sensor must never update the checkout or query the remote for its latest commit. Report a clear error if the source is missing or ambiguous.
- An explicit `source` takes precedence. During automatic selection, skip the component's own Git repository if another package source is available. Use the original URL and ref for the cache key.
- Generate the default name from the full repository path, using `⁄` (U+2044) as the separator. Respect custom names and categories. The defaults are `diagnostic` and `mdi:git`. Keep credentials and local directory paths out of names and messages.
- When updating ESPHome, check the internal functions that handle package sources, external components, and cache paths. Document the version you actually tested.

## Local smoke test

Run this Bash test from the project root with ESPHome and Git installed. It uses this repository as a local Git source and checks that the sensor reports the current commit. Temporary files stay outside the project tree. The test reads the latest commit, so if you change `sensor.yaml`, run the test again after committing the change.

```bash
set -eu
work=$(mktemp -d)
expected=$(git rev-parse HEAD)
cp -R components "$work/components"
cat > "$work/test.yaml" <<YAML
esphome:
  name: git-tracker-test
host:
logger:
packages:
  commit_sensor:
    url: "$(python3 -c 'from pathlib import Path; print(Path.cwd().as_uri())')"
    files: [sensor.yaml]
external_components:
  - source:
      type: local
      path: components
    components: [git_tracker]
YAML
export ESPHOME_DATA_DIR="$work/data"
esphome config "$work/test.yaml"
esphome compile --only-generate "$work/test.yaml" > "$work/build.log" 2>&1
grep -F "Git Tracker [Package] (" "$work/build.log" | grep -F "$expected"
```

For C++ changes, also compile the host configuration without `--only-generate`. For source selection, test with two independent repositories at different commits. Check detection of the component's own repository, explicit selection, and the error for ambiguous sources. For name generation, cover subgroups, long UTF-8 names, and manual overrides. Use local test sources for example URLs. In the handoff, distinguish configuration validation, code generation, compilation, and tests on physical devices.
