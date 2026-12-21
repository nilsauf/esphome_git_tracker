"""Generate one diagnostic text sensor per selected Git checkout at validation time."""

from collections import Counter
import logging
from pathlib import Path
from urllib.parse import unquote, urlsplit

import esphome.config_validation as cv
from esphome.const import CONF_NAME, CONF_PLATFORM, CONF_SOURCE
from esphome.core import CORE, EsphomeError

from . import sources, text_sensor as sensor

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
            key = sources.resolve_source(source)
        except EsphomeError as exc:
            raise cv.Invalid(str(exc)) from exc
        name = entry[CONF_NAME] if CONF_NAME in entry else sensor._repository_sensor_name(key.url)
        yield key, name


def _excluded(url, rules):
    parsed = urlsplit(url)
    path = unquote(parsed.path).strip("/").removesuffix(".git")
    if parsed.scheme == "file":
        path = path.rsplit("/", 1)[-1]
    return any(
        sources._repository_id(rule) == sources._repository_id(url)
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
            ref = (key.ref if key else getattr(origin, "ref", None)) or "HEAD"
            name += " (" + ref.replace("/", "⁄") + ")"
        names[key] = name
    counts = Counter(names.values())
    counts.update(manual_names)
    used = set(manual_names)
    for key, name in names.items():
        if counts[name] > 1:
            url = key.url if key else getattr(origin, "url", None)
            host = urlsplit(url or "").netloc.rpartition("@")[2]
            name += f" [{host or 'local'}]"
        base = name
        number = 2
        while name in used:
            name = f"{base} ({number})"
            number += 1
        used.add(name)
        yield name


def _automatic_sources(config):
    if config["track_all"]:
        packages = sources.package_sources()
        if packages is None:
            raise cv.Invalid("Diese ESPHome-Version unterstützt track_all nicht.")
        yield from packages

    managed = config.get("track_external_components", config["track_all"])
    local = config["track_local_repositories"]
    if managed or local:
        yield from sources.external_sources(managed=managed, local=local)


def _select(manual, candidates):
    """Match across ESPHome's separate caches by repository, ref and actual HEAD."""
    groups = {}
    selected = {}
    for item in dict.fromkeys([*manual, *candidates]):
        commits = groups.setdefault(item.identity, {})
        sha = sources.revision(item).sha
        commits.setdefault(sha, []).append(item)

    aliases = CORE.data["package_commit_groups"] = {}
    for commits in groups.values():
        conflict = len(commits) > 1
        if conflict:
            example = next(iter(commits.values()))[0]
            _LOGGER.warning(
                "package_commit: Unterschiedliche Commits für %s@%s: %s",
                sources._log_repository(example.url), example.ref or "HEAD",
                ", ".join(f"{items[0].kind}={sha}" for sha, items in commits.items()),
            )
        for items in commits.values():
            # Manual entries are inserted first and keep all their custom options.
            key = items[0]
            aliases[key] = items
            if key not in manual:
                name = sensor._repository_sensor_name(key.url)
                if conflict:
                    name += f" [{key.kind}]"
                selected[key] = name
    return selected


def _expand(config):
    overrides = list(_manual_sensors())
    manual = [key for key, _ in overrides]
    manual_names = [name for _, name in overrides if isinstance(name, str)]
    origin = sources._component_origin()
    own = origin.url if origin else None
    own_id = sources._repository_id(own) if own else None
    if not own and sources.component_revision():
        own_id = sources._repository_id(Path(__file__).resolve().parents[2].as_uri())

    try:
        available = list(_automatic_sources(config))
        candidates = [
            item for item in available
            if sources._repository_id(item.url) != own_id
            and not _excluded(item.url, config["exclude"])
        ]
        selected = _select(manual, candidates)
    except EsphomeError as exc:
        raise cv.Invalid(str(exc)) from exc

    # None denotes the actual component checkout, never the package cache.
    if config["include_self"] and not (own and _excluded(own, config["exclude"])):
        if not any(item.url == own and item.ref == origin.ref for item in manual):
            if sources.component_revision() is None:
                raise cv.Invalid("include_self benötigt die Komponente als Git-Checkout.")
            selected[None] = (
                sensor._repository_sensor_name(own) if own else "package_commit Git-Commit"
            )

    if config["track_all"] and not selected and not manual:
        if not available and not config["include_self"]:
            raise cv.Invalid("Keine Git-Pakete oder externen Git-Quellen gefunden.")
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
            cv.Optional("track_external_components"): cv.boolean,
            cv.Optional("track_local_repositories", default=False): cv.boolean,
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
