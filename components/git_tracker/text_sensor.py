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
from .model import SourceKind

_LOGGER = logging.getLogger(__name__)
GitCommitSensor = cg.esphome_ns.namespace("git_tracker").class_(
    "GitCommitSensor", text_sensor.TextSensor, cg.Component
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
        GitCommitSensor, icon="mdi:git", entity_category=ENTITY_CATEGORY_DIAGNOSTIC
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
        statement = cg.statement(cg.global_ns.ESP_LOGI("git_tracker", fmt, *args))
        statements.append(str(statement))

    tracker = sources.tracker_snapshot()
    if tracker:
        sha, tag = tracker.revision.sha, tracker.revision.tag
        origin = tracker.source
        source = "local checkout"
        if not origin.local_tracker:
            source = f"{sources._log_repository(origin.url)}@{origin.ref or 'HEAD'}"
        version = f" {tag}" if tag else ""
        report("Git Tracker%s = %s  [%s]", version, sha, source)
    else:
        report("Git Tracker (Git metadata unavailable)")
    # The component already has its own line, including when exposed as a sensor.
    report("Git Tracker: tracked Git sources (%d)", sum(key.kind != SourceKind.SELF for key in versions))
    labels = {"packages": "Package", "external_components": "External", "local": "Local"}
    for key, (sha, names) in versions.items():
        if key.kind == SourceKind.SELF:
            continue
        group = CORE.data.get("git_tracker_groups", {}).get(key, [key])
        # The tracker already has its own line, including on a shared commit.
        group = [item for item in group if item.kind != SourceKind.SELF]
        kinds = " + ".join(dict.fromkeys(labels[item.kind] for item in group))
        details = []
        snapshots = [sources.revision(item) for item in group]
        tag = next((snap.tag for snap in snapshots if snap.tag), None)
        if tag:
            details.append(f"tag {tag}")
        if any(snap.dirty for snap in snapshots):
            details.append("dirty")
        label = f"{sources._log_repository(key.url)}@{key.ref or 'HEAD'}"
        report(
            "Git Tracker [%s] (%s) = %s  [%s]",
            kinds, ", ".join(names), sha, ", ".join([label, *details]),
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
    versions = CORE.data.setdefault("git_tracker", {})
    if not versions:
        CORE.add_job(_log_versions, versions, config[CONF_ID])
    if key not in versions:
        sha = sources.revision(key).sha
        versions[key] = (sha, [])
    sha, names = versions[key]
    names.append(config[CONF_NAME] or str(config[CONF_ID]))
    var = await text_sensor.new_text_sensor(config)
    await cg.register_component(var, config)
    cg.add(var.set_commit(sha))
