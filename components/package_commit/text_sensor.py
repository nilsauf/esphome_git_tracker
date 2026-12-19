"""Liest nur den bereits vorhandenen Paket-Checkout. Kein Fetch oder Pull."""

import logging
from pathlib import Path
import re

import esphome.codegen as cg
import esphome.config_validation as cv
from esphome import git
from esphome.components import packages, text_sensor
from esphome.const import CONF_SOURCE, ENTITY_CATEGORY_DIAGNOSTIC
from esphome.core import EsphomeError

_LOGGER = logging.getLogger(__name__)

PackageCommitSensor = cg.esphome_ns.namespace("package_commit").class_(
    "PackageCommitSensor", text_sensor.TextSensor, cg.Component
)
CONFIG_SCHEMA = (
    text_sensor.text_sensor_schema(
        PackageCommitSensor, icon="mdi:git", entity_category=ENTITY_CATEGORY_DIAGNOSTIC
    )
    .extend({cv.Required(CONF_SOURCE): cv.string_strict})
    .extend(cv.COMPONENT_SCHEMA)
)


def read_commit(source):
    try:
        src = git.GitFile.from_shorthand(source)
    except ValueError as exc:
        raise EsphomeError("Erwartet wird github://user/repo/datei.yaml@main") from exc

    # ESPHome verwendet URL inklusive .git und Ref als gemeinsamen Cache-Schlüssel.
    url, ref = src.git_url, src.ref
    if hasattr(packages, "get_remote_package_sources"):
        if not any(
            (item.url, item.ref) == (url, ref)
            for item in packages.get_remote_package_sources()
        ):
            raise EsphomeError("Diese Git-Quelle wurde nicht als Paket geladen. YAML-Anker prüfen.")
    key = f"{url}@{ref}"
    repo = Path(git._compute_destination_path(key, "packages")).resolve()
    if not (repo / ".git").is_dir() or not (repo / src.filename).is_file():
        raise EsphomeError("Lokaler ESPHome-Paket-Checkout fehlt. Quelle und ESPHome-Version prüfen.")
    sha = git.run_git_command(["git", "rev-parse", "--verify", "HEAD"], git_dir=repo).strip()
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", sha):
        raise EsphomeError("Ungültige Git-Commit-ID im Paket-Checkout.")
    return sha


async def to_code(config):
    sha = read_commit(config[CONF_SOURCE])
    _LOGGER.info("Package Commit %s = %s", config[CONF_SOURCE], sha)
    var = await text_sensor.new_text_sensor(config)
    await cg.register_component(var, config)
    cg.add(var.set_commit(sha))
