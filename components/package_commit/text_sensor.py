"""Git-Commit eines bereits geladenen ESPHome-Pakets, ohne Fetch oder Pull."""

import logging
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

import esphome.codegen as cg
import esphome.config_validation as cv
from esphome import git
from esphome.components import external_components, packages, text_sensor
from esphome.const import (
    CONF_ID,
    CONF_LOGGER,
    CONF_NAME,
    CONF_REF,
    CONF_SOURCE,
    CONF_URL,
    ENTITY_CATEGORY_DIAGNOSTIC,
)
from esphome.core import CORE, EsphomeError, coroutine_with_priority
from esphome.coroutine import CoroPriority
from esphome.cpp_generator import LambdaExpression

_LOGGER = logging.getLogger(__name__)
PackageCommitSensor = cg.esphome_ns.namespace("package_commit").class_(
    "PackageCommitSensor", text_sensor.TextSensor, cg.Component
)

# Keeping the explicit schema limited to URL and ref avoids copying credentials.
SOURCE_SCHEMA = cv.Any(
    cv.string_strict,
    cv.Schema({
        cv.Required(CONF_URL): cv.url,
        cv.Optional(CONF_REF): cv.string_strict,
    }),
)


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


def resolve_source(source):
    loaded = None
    if hasattr(packages, "get_remote_package_sources"):
        loaded = {(p.url, p.ref) for p in packages.get_remote_package_sources()}
    if source is None:
        if loaded is None:
            raise EsphomeError("Diese ESPHome-Version benötigt eine explizite Angabe von source.")
        loaded = _prefer_other_packages(loaded)
        if len(loaded) != 1:
            raise EsphomeError(
                f"package_commit erkennt {len(loaded)} Git-Paketquellen. "
                "Genau eine Quelle erforderlich oder source mit url und ggf. ref angeben."
            )
        return next(iter(loaded))
    if isinstance(source, dict):
        key = source[CONF_URL], source.get(CONF_REF)
    else:
        try:
            src = git.GitFile.from_shorthand(source)
        except ValueError as exc:
            raise EsphomeError(
                "Ungültige Git-Kurzform. Für andere Git-Server source als Block "
                "mit url und ggf. ref angeben."
            ) from exc
        key = src.git_url, src.ref
    if loaded is not None and key not in loaded:
        raise EsphomeError(
            "Quelle nicht als ESPHome-Paket geladen. URL (inklusive .git) "
            "und ref müssen exakt mit dem Eintrag unter packages übereinstimmen."
        )
    return key


def _repository_sensor_name(url):
    """Keep the full remote namespace without exposing credentials or local directories."""
    parsed = urlsplit(url)
    path = unquote(parsed.path).strip("/")
    if parsed.scheme == "file":
        path = path.rsplit("/", 1)[-1]
    # ESPHome reserves ASCII "/" for URLs and uses U+2044 in entity names.
    repo = path.removesuffix(".git").replace("/", "\u2044")
    if not repo:
        return "Git-Commit"
    limit = getattr(cv, "NAME_MAX_LENGTH", 120)
    if len(repo.encode("utf-8")) > limit:
        raise cv.Invalid(
            f"Vollständiger Repository-Name länger als {limit} UTF-8-Bytes. "
            "Bitte einen kürzeren Namen über 'name' angeben."
        )
    label = f"{repo} Git-Commit"
    return label if len(label.encode("utf-8")) <= limit else repo


def _default_name(config):
    """Supply a name before ESPHome handles missing names and ID-only entities."""
    if not isinstance(config, dict) or CONF_NAME in config:
        return config
    source = SOURCE_SCHEMA(config[CONF_SOURCE]) if CONF_SOURCE in config else None
    try:
        url, _ = resolve_source(source)
    except EsphomeError as exc:
        raise cv.Invalid(str(exc)) from exc
    result = config.copy()
    result[CONF_NAME] = _repository_sensor_name(url)
    return result


CONFIG_SCHEMA = cv.All(
    _default_name,
    text_sensor.text_sensor_schema(
        PackageCommitSensor, icon="mdi:git", entity_category=ENTITY_CATEGORY_DIAGNOSTIC
    )
    .extend({cv.Optional(CONF_SOURCE): SOURCE_SCHEMA})
    .extend(cv.COMPONENT_SCHEMA),
)


def read_commit(url, ref):
    # Use the same key as the package loader, including an omitted ref.
    key_fn = getattr(git, "_cache_key", None)
    key = key_fn(url, ref) if key_fn else f"{url}@{ref}"
    repo = Path(git._compute_destination_path(key, "packages")).resolve()
    if not (repo / ".git").is_dir():
        raise EsphomeError("Paket-Checkout fehlt. Quelle und ESPHome-Version prüfen.")
    return _head(repo)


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


@coroutine_with_priority(CoroPriority.FINAL)
async def _log_versions(versions, reporter_id):
    """Share the same summary between the build log and ESPHome's config dump."""
    statements = []

    def report(fmt, *args):
        _LOGGER.info(fmt, *args)
        # Keep names and refs as string arguments, never part of a printf format.
        statement = cg.statement(cg.global_ns.ESP_LOGI("package_commit", fmt, *args))
        statements.append(str(statement))

    revision = component_revision()
    if revision:
        sha, tag, source = revision
        version = f" {tag}" if tag else ""
        report("Package Commit: package_commit%s = %s  [%s]", version, sha, source)
    else:
        report("Package Commit: package_commit (Git metadata unavailable)")
    # The component already has its own line, including when exposed as a sensor.
    report("Package Commit: tracked Git sources (%d)", len(versions) - int(None in versions))
    for key, (sha, names) in versions.items():
        if key is None:
            continue
        url, ref = key
        report(
            "Package Commit (%s) = %s  [%s@%s]",
            ", ".join(names), sha, _log_repository(url), ref or "HEAD",
        )
    if CONF_LOGGER in CORE.config:
        # Only the first sensor reports the complete list, once per config dump.
        reporter = await cg.get_variable(reporter_id)
        callback = LambdaExpression(["\n".join(statements)], [], capture="")
        cg.add(reporter.set_log_versions(callback))


async def to_code(config):
    await register_sensor(config, resolve_source(config.get(CONF_SOURCE)))


async def register_sensor(config, key):
    # CORE.data is reset per build. Duplicate sensors share the same HEAD snapshot.
    versions = CORE.data.setdefault("package_commit", {})
    if not versions:
        CORE.add_job(_log_versions, versions, config[CONF_ID])
    if key not in versions:
        sha = component_revision()[0] if key is None else read_commit(*key)
        versions[key] = (sha, [])
    sha, names = versions[key]
    names.append(config[CONF_NAME] or str(config[CONF_ID]))
    var = await text_sensor.new_text_sensor(config)
    await cg.register_component(var, config)
    cg.add(var.set_commit(sha))
