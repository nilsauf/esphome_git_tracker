"""Locate checkouts already loaded by ESPHome and snapshot their Git metadata."""

from dataclasses import dataclass
from pathlib import Path
import re
from urllib.parse import urlsplit

from esphome import git
from esphome.components import external_components, packages
import esphome.config_validation as cv
from esphome.const import (
    CONF_COMPONENTS,
    CONF_EXTERNAL_COMPONENTS,
    CONF_PATH,
    CONF_REF,
    CONF_TYPE,
    CONF_URL,
)
from esphome.core import CORE, EsphomeError


@dataclass(frozen=True)
class Source:
    url: str
    ref: str | None
    kind: str = "packages"
    repo: Path | None = None

    @property
    def identity(self):
        return _repository_id(self.url), self.ref


@dataclass(frozen=True)
class Revision:
    sha: str
    tag: str | None = None
    dirty: bool = False


def _repository_id(url):
    """Compare Git URLs without changing the original cache key."""
    parsed = urlsplit(url)
    host = parsed.netloc.rpartition("@")[2].lower()
    path = parsed.path.rstrip("/")
    if parsed.scheme in ("https", "http"):
        path = path.removesuffix(".git")
    return parsed.scheme, host, path, parsed.query


def _component_origin():
    """Identify the source that supplied the imported module, not a YAML package."""
    if not hasattr(external_components, "get_sources"):
        return None
    component_dir = Path(__file__).resolve().parent
    for origin in external_components.get_sources():
        if (Path(origin.components_dir) / "package_commit").resolve() == component_dir:
            return origin
    return None


def _prefer_other_packages(loaded):
    """Ignore only the Git origin of the module actually imported by ESPHome."""
    origin = _component_origin()
    if len(loaded) < 2 or not origin or not origin.url:
        return loaded
    own_id = _repository_id(origin.url)
    return {key for key in loaded if _repository_id(key[0]) != own_id} or loaded


def _head(repo):
    sha = git.run_git_command(["git", "rev-parse", "--verify", "HEAD"], git_dir=repo).strip()
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", sha):
        raise EsphomeError("Ungültige Git-Commit-ID im Paket-Checkout.")
    return sha


def _log_repository(url):
    """Keep the host and repository, excluding userinfo, query and local paths."""
    parsed = urlsplit(url)
    path = parsed.path.rstrip("/")
    if parsed.scheme == "file":
        return path.rsplit("/", 1)[-1]
    host = parsed.netloc.rpartition("@")[2]
    return host + path.removesuffix(".git")


def _exact_tag(repo, sha, ref):
    """Accept only a tag for this commit, never a branch or an ancestor's tag."""
    tags = git.run_git_command(
        ["git", "tag", "--points-at", sha, "--sort=-version:refname"], git_dir=repo
    ).splitlines()
    if ref:
        requested = ref.removeprefix("refs/tags/")
        if requested in tags:
            return requested
        # A shallow fetch of a specific tag can leave only FETCH_HEAD. Check the
        # peeled commit as well, since annotated tags point at a tag object.
        fetch = repo / ".git" / "FETCH_HEAD"
        if fetch.is_file():
            with fetch.open(encoding="utf-8", errors="replace") as stream:
                record = stream.readline()
            if record.partition("\t\t")[2].startswith(f"tag '{requested}' of "):
                fetched = git.run_git_command(
                    ["git", "rev-parse", "--verify", "FETCH_HEAD^{commit}"], git_dir=repo
                )
                if fetched.strip() == sha:
                    return requested
    return tags[0] if tags else None


def component_revision():
    """Use one component snapshot for the optional sensor and both logs."""
    if "package_commit_revision" not in CORE.data:
        CORE.data["package_commit_revision"] = _read_component_revision()
    return CORE.data["package_commit_revision"]


def _read_component_revision():
    """Read the component checkout independently of the selected package refs."""
    origin = _component_origin()
    managed = getattr(origin, "repo_dir", None)
    repo = Path(managed).resolve() if managed else Path(__file__).resolve().parents[2]
    if not (repo / ".git").exists():
        return None
    try:
        sha = _head(repo)
        if not managed:
            # A folder copied into an unrelated configuration repo must not
            # inherit its commit. Require the tracked layout of this project.
            files = ["components/package_commit/text_sensor.py", "sensor.yaml"]
            tracked = git.run_git_command(
                ["git", "ls-tree", "--name-only", sha, "--", *files], git_dir=repo
            )
            if set(tracked.splitlines()) != set(files):
                return None
    except (git.GitException, EsphomeError, OSError):
        return None
    ref = origin.ref if origin else None
    try:
        tag = _exact_tag(repo, sha, ref)
    except (git.GitException, OSError, UnicodeError):
        tag = None
    source = "local checkout"
    if origin and origin.url:
        source = f"{_log_repository(origin.url)}@{ref or 'HEAD'}"
    return sha, tag, source


def package_sources():
    if not hasattr(packages, "get_remote_package_sources"):
        return None
    return [Source(item.url, item.ref) for item in packages.get_remote_package_sources()]


def _local_source(directory):
    """Only accept a repository with committed files in this component tree."""
    directory = Path(directory).resolve()
    for root in (directory, *directory.parents):
        if not (root / ".git").exists():
            continue
        path = (directory / "__init__.py").relative_to(root).as_posix()
        try:
            files = git.run_git_command(
                ["git", "--literal-pathspecs", "ls-tree", "--name-only", "HEAD", "--", path],
                git_dir=root,
            )
            if not files:
                return None
            ref = git.run_git_command(
                ["git", "rev-parse", "--abbrev-ref", "HEAD"], git_dir=root
            ).strip()
        except (git.GitException, OSError):
            return None
        return Source(root.as_uri(), None if ref == "HEAD" else ref, "local", root)
    return None


def _local_components(directory, index):
    # ESPHome processes the entries in configuration order. Check only allowed
    # modules, including submodules and symlinks sharing a components directory.
    entries = CORE.raw_config.get(CONF_EXTERNAL_COMPONENTS, [])
    if not isinstance(entries, list):
        entries = [entries]
    allowed = entries[index].get(CONF_COMPONENTS, "all")
    if allowed == "all":
        paths = (p.parent for p in sorted(directory.glob("*/__init__.py")))
    else:
        if isinstance(allowed, str):
            allowed = [allowed]
        paths = (directory / name for name in allowed)
    cache = CORE.data.setdefault("package_commit_local", {})
    for path in paths:
        module = path.resolve()
        if module == Path(__file__).resolve().parent:
            continue
        if module not in cache:
            cache[module] = _local_source(module)
        if cache[module]:
            yield module, cache[module]


def external_sources(*, managed, local, local_path=None):
    """Use ESPHome's source list, never scan unrelated directories or caches."""
    if not hasattr(external_components, "get_sources"):
        raise EsphomeError("Diese ESPHome-Version unterstützt keine externen Git-Quellen.")
    origin = _component_origin()
    for index, item in enumerate(external_components.get_sources()):
        directory = Path(item.components_dir).resolve()
        if item.url and managed and item != origin:
            if not item.repo_dir:
                raise EsphomeError("Git-Checkout der externen Komponente fehlt.")
            yield Source(item.url, item.ref, "external_components", Path(item.repo_dir))
        elif not item.url and local:
            for module, source in _local_components(directory, index):
                if local_path is None or local_path in (directory, module):
                    yield source


def resolve_source(source):
    loaded = package_sources()
    if source is None:
        if loaded is None:
            raise EsphomeError("Diese ESPHome-Version benötigt eine explizite Angabe von source.")
        candidates = _prefer_other_packages({(s.url, s.ref) for s in loaded})
        if len(candidates) != 1:
            raise EsphomeError(
                f"package_commit erkennt {len(candidates)} Git-Paketquellen. "
                "Genau eine Quelle erforderlich oder source mit url und ggf. ref angeben."
            )
        return Source(*next(iter(candidates)))

    if isinstance(source, str):
        try:
            src = git.GitFile.from_shorthand(source)
        except ValueError:
            try:
                source = cv.SOURCE_SCHEMA(source)
            except cv.Invalid as exc:
                raise EsphomeError(
                    "Ungültige Git-Kurzform. Für andere Git-Server source als Block "
                    "mit url und ggf. ref angeben."
                ) from exc
        else:
            source = {CONF_URL: src.git_url, CONF_REF: src.ref}

    if source.get(CONF_TYPE) == "local":
        path = Path(CORE.relative_config_path(source[CONF_PATH])).resolve()
        matches = set(external_sources(managed=False, local=True, local_path=path))
        if len(matches) == 1:
            return matches.pop()
        if matches:
            raise EsphomeError("Mehrere lokale Git-Quellen. Pfad zum Komponentenordner angeben.")
        raise EsphomeError("Keine externe Komponente mit Git-Checkout unter diesem Pfad.")

    requested = Source(source[CONF_URL], source.get(CONF_REF))
    # An untyped URL keeps its historical package precedence.
    if CONF_TYPE not in source and (loaded is None or requested in loaded):
        return requested
    for item in external_sources(managed=True, local=False):
        if (item.url, item.ref) == (requested.url, requested.ref):
            return item
    raise EsphomeError(
        "Quelle nicht als ESPHome-Paket oder externe Komponente geladen. "
        "URL (inklusive .git) und ref müssen exakt übereinstimmen."
    )


def _read_revision(source):
    repo = source.repo
    if repo is None:
        # Keep the loader's original URL and ref, including an omitted ref.
        key_fn = getattr(git, "_cache_key", None)
        key = key_fn(source.url, source.ref) if key_fn else f"{source.url}@{source.ref}"
        repo = Path(git._compute_destination_path(key, "packages")).resolve()
    if not (repo / ".git").exists():
        raise EsphomeError("Git-Checkout fehlt. Quelle und ESPHome-Version prüfen.")
    sha = _head(repo)
    if source.kind == "packages":
        return Revision(sha)
    dirty = False
    if source.kind == "local":
        dirty = bool(git.run_git_command(
            ["git", "--no-optional-locks", "status", "--porcelain", "--untracked-files=no"],
            git_dir=repo,
        ).strip())
    return Revision(sha, _exact_tag(repo, sha, source.ref), dirty)


def revision(source):
    """Compare and publish the same snapshot even with manual overrides."""
    cache = CORE.data.setdefault("package_commit_snapshots", {})
    if source not in cache:
        try:
            cache[source] = _read_revision(source)
        except (git.GitException, OSError) as exc:
            raise EsphomeError(
                f"Git-Version für {_log_repository(source.url)} nicht lesbar."
            ) from exc
    return cache[source]
