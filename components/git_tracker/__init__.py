"""Generate one diagnostic text sensor per selected Git checkout at validation time."""

import logging

import esphome.config_validation as cv
from esphome.const import CONF_NAME, CONF_PLATFORM, CONF_SOURCE
from esphome.core import CORE, EsphomeError

from . import sources
from .tracking import TrackOptions, create_tracking_plan, sensor_name

AUTO_LOAD = ["text_sensor"]
_LOGGER = logging.getLogger(__name__)


def _manual_sensors():
    from .text_sensor import SOURCE_SCHEMA

    # The merged YAML is available before validation, regardless of section order.
    entries = CORE.raw_config.get("text_sensor", [])
    if not isinstance(entries, list):
        entries = [entries]
    for entry in entries:
        if not isinstance(entry, dict) or entry.get(CONF_PLATFORM) != "git_tracker":
            continue
        selector = SOURCE_SCHEMA(entry[CONF_SOURCE]) if CONF_SOURCE in entry else None
        source = sources.resolve_source(selector)
        name = entry.get(CONF_NAME)
        if CONF_NAME not in entry:
            name = sensor_name(source.url, cv.NAME_MAX_LENGTH)
        yield source, name or str(entry.get("id") or "")


def _automatic_sources(options):
    if options.packages:
        packages = sources.package_sources()
        if packages is None:
            raise cv.Invalid("Diese ESPHome-Version unterstützt track.packages nicht.")
        yield from packages
    if options.external_components or options.local_repositories:
        yield from sources.external_sources(
            managed=options.external_components, local=options.local_repositories
        )


def get_plan(options=None):
    if "git_tracker_plan" not in CORE.data:
        # A standalone text_sensor platform has no automatic sources.
        options = options or TrackOptions(packages=False, external_components=False)
        plan = create_tracking_plan(
            options, tuple(_automatic_sources(options)), tuple(_manual_sensors()),
            sources.tracker_snapshot(), sources.revision, limit=cv.NAME_MAX_LENGTH,
        )
        for message in plan.warnings:
            _LOGGER.warning("git_tracker: %s", message)
        CORE.data["git_tracker_plan"] = plan
    return CORE.data["git_tracker_plan"]


def _expand(config):
    from . import text_sensor

    try:
        options = TrackOptions(**config["track"], exclude=tuple(config["exclude"]))
        plan = get_plan(options)
    except (EsphomeError, ValueError) as exc:
        raise cv.Invalid(str(exc)) from exc

    # The plan holds checkout metadata outside generated YAML and C++ comments.
    config["sensors"] = [
        text_sensor.CONFIG_SCHEMA({CONF_NAME: entry.names[0]}) for entry in plan.automatic
    ]
    return config


TRACK_SCHEMA = cv.Schema(
    {
        cv.Optional("packages", default=True): cv.boolean,
        cv.Optional("external_components", default=True): cv.boolean,
        cv.Optional("local_repositories", default=False): cv.boolean,
        cv.Optional("self", default=False): cv.boolean,
    }
)


CONFIG_SCHEMA = cv.All(
    cv.Schema(
        {
            cv.Optional("track", default=dict): TRACK_SCHEMA,
            cv.Optional("exclude", default=list): cv.ensure_list(cv.string_strict),
        }
    ),
    _expand,
)


async def to_code(config):
    from . import text_sensor

    for entity, entry in zip(config["sensors"], get_plan().automatic, strict=True):
        await text_sensor.register_sensor(entity, entry)
