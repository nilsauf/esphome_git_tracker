"""Generate one diagnostic text sensor per selected Git package at validation time."""

from collections import Counter
import logging
from pathlib import Path
from urllib.parse import unquote, urlsplit

from esphome.components import packages
import esphome.config_validation as cv
from esphome.const import CONF_NAME, CONF_PLATFORM, CONF_SOURCE
from esphome.core import CORE, EsphomeError

from . import text_sensor as sensor

AUTO_LOAD = ["text_sensor"]
_LOGGER = logging.getLogger(__name__)


def _manual_sensors():
    # The merged YAML is available before validation, regardless of section order.
    entries = CORE.raw_config.get("text_sensor", [])
    if not isinstance(entries, list):
        entries = [entries]
    for entry in entries:
        if not isinstance(entry, dict) or entry.get(CONF_PLATFORM) != "package_commit":
            continue
        source = sensor.SOURCE_SCHEMA(entry[CONF_SOURCE]) if CONF_SOURCE in entry else None
        try:
            key = sensor.resolve_source(source)
        except EsphomeError as exc:
            raise cv.Invalid(str(exc)) from exc
        name = entry[CONF_NAME] if CONF_NAME in entry else sensor._repository_sensor_name(key[0])
        yield key, name


def _excluded(url, rules):
    parsed = urlsplit(url)
    path = unquote(parsed.path).strip("/").removesuffix(".git")
    if parsed.scheme == "file":
        path = path.rsplit("/", 1)[-1]
    return any(
        sensor._repository_id(rule) == sensor._repository_id(url)
        if "://" in rule
        else rule.strip("/").removesuffix(".git") == path
        for rule in rules
    )


def _auto_names(selected, origin, manual_names):
    """Disambiguate branches, tags and identically named repos on different hosts."""
    counts = Counter(selected.values())
    counts.update(manual_names)
    names = {}
    for key, name in selected.items():
        if counts[name] > 1:
            ref = (key[1] if key else getattr(origin, "ref", None)) or "HEAD"
            name += " (" + ref.replace("/", "⁄") + ")"
        names[key] = name
    counts = Counter(names.values())
    counts.update(manual_names)
    for key, name in names.items():
        if counts[name] > 1:
            url = key[0] if key else getattr(origin, "url", None)
            host = urlsplit(url or "").netloc.rpartition("@")[2]
            name += f" [{host or 'local'}]"
        yield name


def _expand(config):
    overrides = list(_manual_sensors())
    manual = {key for key, _ in overrides}
    manual_names = [name for _, name in overrides if isinstance(name, str)]
    origin = sensor._component_origin()
    own = origin.url if origin else None
    own_id = sensor._repository_id(own) if own else None
    if not own and sensor.component_revision():
        # A local checkout may also be the source of a file:// package.
        own_id = sensor._repository_id(Path(__file__).resolve().parents[2].as_uri())
    selected = {}
    if config["track_all"]:
        if not hasattr(packages, "get_remote_package_sources"):
            raise cv.Invalid("Diese ESPHome-Version unterstützt track_all nicht.")
        sources = packages.get_remote_package_sources()
        if not sources and not config["include_self"]:
            raise cv.Invalid("Keine Git-Pakete unter packages gefunden.")
        for item in sources:
            key = (item.url, item.ref)
            if key in manual or sensor._repository_id(item.url) == own_id:
                continue
            if not _excluded(item.url, config["exclude"]):
                selected[key] = sensor._repository_sensor_name(item.url)

    # The component code can come from a different ref than its optional YAML.
    # None denotes the actual component checkout, never the package cache.
    if config["include_self"] and not (own and _excluded(own, config["exclude"])):
        if not own or (own, origin.ref) not in manual:
            if sensor.component_revision() is None:
                raise cv.Invalid("include_self benötigt die Komponente als Git-Checkout.")
            selected[None] = (
                sensor._repository_sensor_name(own) if own else "package_commit Git-Commit"
            )

    if config["track_all"] and not selected and not manual:
        _LOGGER.warning("package_commit: Keine Git-Quellen für die automatische Auswahl.")

    # Keep raw URLs out of the expanded YAML and generated C++ comments.
    CORE.data["package_commit_auto_sources"] = list(selected)
    config["sensors"] = [
        sensor.CONFIG_SCHEMA({CONF_NAME: name})
        for name in _auto_names(selected, origin, manual_names)
    ]
    return config


CONFIG_SCHEMA = cv.All(
    cv.Schema(
        {
            cv.Optional("track_all", default=True): cv.boolean,
            cv.Optional("include_self", default=False): cv.boolean,
            cv.Optional("exclude", default=list): cv.ensure_list(cv.string_strict),
        }
    ),
    _expand,
)


async def to_code(config):
    keys = CORE.data["package_commit_auto_sources"]
    for entry, key in zip(config["sensors"], keys, strict=True):
        await sensor.register_sensor(entry, key)
