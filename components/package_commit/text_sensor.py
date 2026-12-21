"""Git-Commit eines bereits geladenen ESPHome-Checkouts, ohne Fetch oder Pull."""

import logging
from urllib.parse import unquote, urlsplit

import esphome.codegen as cg
import esphome.config_validation as cv
from esphome.components import text_sensor
from esphome.const import (
    CONF_ID,
    CONF_LOGGER,
    CONF_NAME,
    CONF_PATH,
    CONF_REF,
    CONF_SOURCE,
    CONF_TYPE,
    CONF_URL,
    ENTITY_CATEGORY_DIAGNOSTIC,
)
from esphome.core import CORE, EsphomeError, coroutine_with_priority
from esphome.coroutine import CoroPriority
from esphome.cpp_generator import LambdaExpression

from . import sources

_LOGGER = logging.getLogger(__name__)
PackageCommitSensor = cg.esphome_ns.namespace("package_commit").class_(
    "PackageCommitSensor", text_sensor.TextSensor, cg.Component
)

# Keep Git credentials out of manual sensor declarations.
SOURCE_SCHEMA = cv.Any(
    cv.string_strict,
    cv.Schema({
        cv.Optional(CONF_TYPE): cv.one_of("git"),
        cv.Required(CONF_URL): cv.url,
        cv.Optional(CONF_REF): cv.string_strict,
    }),
    cv.Schema({
        cv.Required(CONF_TYPE): cv.one_of("local"),
        cv.Required(CONF_PATH): cv.string_strict,
    }),
)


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
        url = sources.resolve_source(source).url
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


@coroutine_with_priority(CoroPriority.FINAL)
async def _log_versions(versions, reporter_id):
    """Share the same summary between the build log and ESPHome's config dump."""
    statements = []

    def report(fmt, *args):
        _LOGGER.info(fmt, *args)
        # Keep names and refs as string arguments, never part of a printf format.
        statement = cg.statement(cg.global_ns.ESP_LOGI("package_commit", fmt, *args))
        statements.append(str(statement))

    revision = sources.component_revision()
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
        group = CORE.data.get("package_commit_groups", {}).get(key, [key])
        kinds = list(dict.fromkeys(item.kind for item in group))
        details = [] if kinds == ["packages"] else [" + ".join(kinds)]
        snapshots = [sources.revision(item) for item in group]
        tag = next((snap.tag for snap in snapshots if snap.tag), None)
        if tag:
            details.append(f"tag {tag}")
        if any(snap.dirty for snap in snapshots):
            details.append("dirty")
        label = f"{sources._log_repository(key.url)}@{key.ref or 'HEAD'}"
        report(
            "Package Commit (%s) = %s  [%s]",
            ", ".join(names), sha, ", ".join([label, *details]),
        )
    if CONF_LOGGER in CORE.config:
        # Only the first sensor reports the complete list, once per config dump.
        reporter = await cg.get_variable(reporter_id)
        callback = LambdaExpression(["\n".join(statements)], [], capture="")
        cg.add(reporter.set_log_versions(callback))


async def to_code(config):
    await register_sensor(config, sources.resolve_source(config.get(CONF_SOURCE)))


async def register_sensor(config, key):
    # CORE.data is reset per build. Duplicate sensors share the same HEAD snapshot.
    versions = CORE.data.setdefault("package_commit", {})
    if not versions:
        CORE.add_job(_log_versions, versions, config[CONF_ID])
    if key not in versions:
        sha = sources.component_revision()[0] if key is None else sources.revision(key).sha
        versions[key] = (sha, [])
    sha, names = versions[key]
    names.append(config[CONF_NAME] or str(config[CONF_ID]))
    var = await text_sensor.new_text_sensor(config)
    await cg.register_component(var, config)
    cg.add(var.set_commit(sha))
