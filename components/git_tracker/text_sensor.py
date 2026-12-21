"""Git-Commit eines bereits geladenen ESPHome-Checkouts, ohne Fetch oder Pull."""

import logging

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

from . import get_plan
from .catalog import get_catalog
from .model import SourceKind
from .tracking import sensor_name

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


def _default_name(config):
    """Supply a name before ESPHome handles missing names and ID-only entities."""
    if not isinstance(config, dict) or CONF_NAME in config:
        return config
    source = SOURCE_SCHEMA(config[CONF_SOURCE]) if CONF_SOURCE in config else None
    try:
        resolved = get_catalog().resolve(source)
        name = sensor_name(resolved, cv.NAME_MAX_LENGTH)
    except (EsphomeError, ValueError) as exc:
        raise cv.Invalid(str(exc)) from exc
    result = config.copy()
    result[CONF_NAME] = name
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
async def _log_versions(plan, reporter_id):
    """Share the same summary between the build log and ESPHome's config dump."""
    statements = []

    def report(fmt, *args):
        _LOGGER.info(fmt, *args)
        # Keep names and refs as string arguments, never part of a printf format.
        statement = cg.statement(cg.global_ns.ESP_LOGI("git_tracker", fmt, *args))
        statements.append(str(statement))

    tracker = plan.tracker
    if tracker:
        sha, tag = tracker.revision.sha, tracker.revision.tag
        origin = tracker.source
        source = "local checkout"
        if not origin.local_tracker:
            source = f"{origin.repository.log_name}@{origin.ref or 'HEAD'}"
        version = f" {tag}" if tag else ""
        report("Git Tracker%s = %s  [%s]", version, sha, source)
    else:
        report("Git Tracker (Git metadata unavailable)")
    # The component already has its own line, including when exposed as a sensor.
    entries = [e for e in plan.entries if e.source.kind != SourceKind.SELF]
    report("Git Tracker: tracked Git sources (%d)", len(entries))
    labels = {"packages": "Package", "external_components": "External", "local": "Local"}
    for entry in entries:
        key = entry.source
        group = [s for s in entry.origins if s.source.kind != SourceKind.SELF]
        kinds = " + ".join(dict.fromkeys(labels[s.source.kind] for s in group))
        details = []
        snapshots = [item.revision for item in group]
        tag = next((snap.tag for snap in snapshots if snap.tag), None)
        if tag:
            details.append(f"tag {tag}")
        if any(snap.dirty for snap in snapshots):
            details.append("dirty")
        label = f"{key.repository.log_name}@{key.ref or 'HEAD'}"
        report(
            "Git Tracker [%s] (%s) = %s  [%s]",
            kinds, ", ".join(entry.names), entry.revision.sha, ", ".join([label, *details]),
        )
    if CONF_LOGGER in CORE.config:
        # Only the first sensor reports the complete list, once per config dump.
        reporter = await cg.get_variable(reporter_id)
        callback = LambdaExpression(["\n".join(statements)], [], capture="")
        cg.add(reporter.set_log_versions(callback))


async def to_code(config):
    try:
        source = get_catalog().resolve(config.get(CONF_SOURCE))
        entry = get_plan().for_source(source)
    except ValueError as exc:
        raise EsphomeError(str(exc)) from exc
    await register_sensor(config, entry)


async def register_sensor(config, entry):
    if "git_tracker_reporter" not in CORE.data:
        CORE.data["git_tracker_reporter"] = config[CONF_ID]
        CORE.add_job(_log_versions, get_plan(), config[CONF_ID])
    var = await text_sensor.new_text_sensor(config)
    await cg.register_component(var, config)
    cg.add(var.set_commit(entry.revision.sha))
