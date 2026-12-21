"""Single ESPHome build boundary for validation, entity binding and code generation."""

from dataclasses import replace
import logging

import esphome.config_validation as cv
from esphome.const import (
    CONF_NAME, CONF_PATH, CONF_PLATFORM, CONF_REF, CONF_SOURCE, CONF_TYPE, CONF_URL,
)
from esphome.core import CORE, core_data_accessor

from .catalog import SourceCatalog
from .tracking import TrackedSource, TrackingPlan, TrackOptions, create_tracking_plan, sensor_name

_LOGGER = logging.getLogger(__name__)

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


def _manual_sensors(catalog):
    # The merged YAML is available before validation, regardless of section order.
    entries = CORE.raw_config.get("text_sensor", [])
    if not isinstance(entries, list):
        entries = [entries]
    for entry in entries:
        if not isinstance(entry, dict) or entry.get(CONF_PLATFORM) != "git_tracker":
            continue
        selector = SOURCE_SCHEMA(entry[CONF_SOURCE]) if CONF_SOURCE in entry else None
        source = catalog.resolve(selector)
        name = entry.get(CONF_NAME)
        if CONF_NAME not in entry:
            name = sensor_name(source, cv.NAME_MAX_LENGTH)
        yield source, name or ""


class TrackerContext:
    def __init__(self):
        self.catalog = SourceCatalog()
        self._plan: TrackingPlan | None = None
        self._registered: dict[TrackedSource, list[str]] = {}

    def plan(self, options: TrackOptions | None = None) -> TrackingPlan:
        if self._plan is None:
            # Standalone text_sensor platforms have no automatic sources.
            options = options or TrackOptions(packages=False, external_components=False, self=False)
            self._plan = create_tracking_plan(
                options, self.catalog.discover(options), tuple(_manual_sensors(self.catalog)),
                self.catalog.tracker, self.catalog.revision, limit=cv.NAME_MAX_LENGTH,
            )
            for message in self._plan.warnings:
                _LOGGER.warning("git_tracker: %s", message)
        return self._plan

    def register(self, entry: TrackedSource, name: str) -> bool:
        """Bind final entity names and select one reporter per build."""
        first = not self._registered
        self._registered.setdefault(entry, []).append(name)
        return first

    def report_plan(self) -> TrackingPlan:
        # ESPHome only assigns generated IDs to unnamed sensors after validation.
        plan = self.plan()
        entries = tuple(
            replace(entry, names=tuple(self._registered[entry])) for entry in plan.entries
        )
        return plan if entries == plan.entries else replace(plan, entries=entries)


get_context = core_data_accessor("git_tracker", TrackerContext)
