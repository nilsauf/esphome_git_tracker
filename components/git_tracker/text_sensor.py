"""Read the Git commit from an existing ESPHome checkout without fetching or pulling."""

import logging

import esphome.codegen as cg
import esphome.config_validation as cv
from esphome.components import text_sensor
from esphome.const import (
    CONF_ID,
    CONF_LOGGER,
    CONF_NAME,
    CONF_SOURCE,
    ENTITY_CATEGORY_DIAGNOSTIC,
)
from esphome.core import CORE, EsphomeError, coroutine_with_priority
from esphome.coroutine import CoroPriority
from esphome.cpp_generator import LambdaExpression

from .context import SOURCE_SCHEMA, get_context
from .reporting import build_report
from .tracking import sensor_name

_LOGGER = logging.getLogger(__name__)
GitCommitSensor = cg.esphome_ns.namespace("git_tracker").class_(
    "GitCommitSensor", text_sensor.TextSensor, cg.Component
)


def _default_name(config):
    """Supply a name before ESPHome handles missing names and ID-only entities."""
    if not isinstance(config, dict) or CONF_NAME in config:
        return config
    source = SOURCE_SCHEMA(config[CONF_SOURCE]) if CONF_SOURCE in config else None
    try:
        resolved = get_context().catalog.resolve(source)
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
async def _log_versions(context, reporter_id):
    """Share the same summary between the build log and ESPHome's config dump."""
    lines = build_report(context.report_plan())
    for line in lines:
        _LOGGER.info("%s", line)
    if CONF_LOGGER in CORE.config:
        # Only the first sensor reports the complete list, once per config dump.
        reporter = await cg.get_variable(reporter_id)
        # Treat user-defined names as data even when they contain printf directives.
        statements = [
            str(cg.statement(cg.global_ns.ESP_LOGI("git_tracker", "%s", line)))
            for line in lines
        ]
        callback = LambdaExpression(["\n".join(statements)], [], capture="")
        cg.add(reporter.set_log_versions(callback))


async def to_code(config):
    try:
        source = get_context().catalog.resolve(config.get(CONF_SOURCE))
        entry = get_context().plan().for_source(source)
    except ValueError as exc:
        raise EsphomeError(str(exc)) from exc
    await register_sensor(config, entry)


async def register_sensor(config, entry):
    context = get_context()
    if context.register(entry, config[CONF_NAME] or str(config[CONF_ID])):
        CORE.add_job(_log_versions, context, config[CONF_ID])
    var = await text_sensor.new_text_sensor(config)
    await cg.register_component(var, config)
    cg.add(var.set_commit(entry.revision.short_sha))
