"""Generate one diagnostic text sensor per selected Git checkout at validation time."""

import esphome.config_validation as cv
from esphome.const import CONF_NAME
from esphome.core import EsphomeError

from . import text_sensor
from .context import get_context
from .tracking import TrackOptions

AUTO_LOAD = ["text_sensor"]


def _expand(config):
    try:
        options = TrackOptions(**config["track"], exclude=tuple(config["exclude"]))
        plan = get_context().plan(options)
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
    for entity, entry in zip(config["sensors"], get_context().plan().automatic, strict=True):
        await text_sensor.register_sensor(entity, entry)
