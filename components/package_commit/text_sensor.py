"""Git-Commit eines bereits geladenen ESPHome-Pakets, ohne Fetch oder Pull."""

import logging
from pathlib import Path
import re

import esphome.codegen as cg
import esphome.config_validation as cv
from esphome import git
from esphome.components import packages, text_sensor
from esphome.const import CONF_REF, CONF_SOURCE, CONF_URL, ENTITY_CATEGORY_DIAGNOSTIC
from esphome.core import EsphomeError

_LOGGER = logging.getLogger(__name__)
PackageCommitSensor = cg.esphome_ns.namespace("package_commit").class_(
    "PackageCommitSensor", text_sensor.TextSensor, cg.Component
)

# Keeping the explicit schema limited to URL and ref avoids copying credentials.
SOURCE_SCHEMA = cv.Schema({
    cv.Required(CONF_URL): cv.url,
    cv.Optional(CONF_REF): cv.string_strict,
})
CONFIG_SCHEMA = (
    text_sensor.text_sensor_schema(
        PackageCommitSensor, icon="mdi:git", entity_category=ENTITY_CATEGORY_DIAGNOSTIC
    )
    .extend({cv.Optional(CONF_SOURCE): cv.Any(cv.string_strict, SOURCE_SCHEMA)})
    .extend(cv.COMPONENT_SCHEMA)
)


def resolve_source(source):
    loaded = None
    if hasattr(packages, "get_remote_package_sources"):
        loaded = {(p.url, p.ref) for p in packages.get_remote_package_sources()}
    if source is None:
        if loaded is None:
            raise EsphomeError("Diese ESPHome-Version benötigt eine explizite Angabe von source.")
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


def read_commit(source):
    url, ref = resolve_source(source)
    # Use the same key as the package loader, including an omitted ref.
    key_fn = getattr(git, "_cache_key", None)
    key = key_fn(url, ref) if key_fn else f"{url}@{ref}"
    repo = Path(git._compute_destination_path(key, "packages")).resolve()
    if not (repo / ".git").is_dir():
        raise EsphomeError("Paket-Checkout fehlt. Quelle und ESPHome-Version prüfen.")
    sha = git.run_git_command(["git", "rev-parse", "--verify", "HEAD"], git_dir=repo).strip()
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", sha):
        raise EsphomeError("Ungültige Git-Commit-ID im Paket-Checkout.")
    return sha


async def to_code(config):
    sha = read_commit(config.get(CONF_SOURCE))
    _LOGGER.info("Package Commit (%s) = %s", config.get("name", "Git"), sha)
    var = await text_sensor.new_text_sensor(config)
    await cg.register_component(var, config)
    cg.add(var.set_commit(sha))
