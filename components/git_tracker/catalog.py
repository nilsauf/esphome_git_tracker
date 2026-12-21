"""Adapter for ESPHome's source registries, selectors and cache layout."""

from functools import cached_property
from pathlib import Path

from esphome import git
from esphome.components import external_components, packages
import esphome.config_validation as cv
from esphome.const import (
    CONF_COMPONENTS,
    CONF_EXTERNAL_COMPONENTS,
    CONF_PATH,
    CONF_REF,
    CONF_TYPE,
    CONF_URL,
)
from esphome.core import CORE, EsphomeError

from .git_repository import GitRepository, RepositoryError
from .model import RepositoryIdentity, Revision, Snapshot, Source, SourceKind
from .tracking import TrackOptions


def _run_git(root, args):
    """Keep ESPHome's repository isolation and suppress raw paths in errors."""
    try:
        return git.run_git_command(["git", *args], git_dir=root)
    except (git.GitException, OSError) as exc:
        raise RepositoryError("Git-Metadaten nicht lesbar.") from exc


def _package_path(source):
    # The cache key uses the original URL and ref, including an omitted ref.
    key_fn = getattr(git, "_cache_key", None)
    key = key_fn(source.url, source.ref) if key_fn else f"{source.url}@{source.ref}"
    return Path(git._compute_destination_path(key, "packages")).resolve()


def _parse_selector(value):
    if not isinstance(value, str):
        return value
    try:
        src = git.GitFile.from_shorthand(value)
    except ValueError:
        try:
            return cv.SOURCE_SCHEMA(value)
        except cv.Invalid as exc:
            raise EsphomeError(
                "Ungültige Git-Kurzform. Für andere Git-Server source als Block "
                "mit url und ggf. ref angeben."
            ) from exc
    return {CONF_URL: src.git_url, CONF_REF: src.ref}


class SourceCatalog:
    """Resolve sources against the checkouts loaded in this build only."""

    def __init__(self):
        self._repos: dict[Path, GitRepository] = {}
        self._local: dict[Path, Source | None] = {}
        self._component = Path(__file__).resolve().parent

    def _checkout(self, root):
        if root not in self._repos:
            self._repos[root] = GitRepository(root, _run_git)
        return self._repos[root]

    @cached_property
    def _packages(self):
        if not hasattr(packages, "get_remote_package_sources"):
            return None
        return tuple(Source(p.url, p.ref) for p in packages.get_remote_package_sources())

    @cached_property
    def _external(self):
        if not hasattr(external_components, "get_sources"):
            return None
        return tuple(external_components.get_sources())

    @cached_property
    def _origin(self):
        for item in self._external or ():
            if (Path(item.components_dir) / "git_tracker").resolve() == self._component:
                return item
        return None

    @cached_property
    def tracker(self) -> Snapshot | None:
        """Read the tracker code independently of any package from the same repo."""
        origin = self._origin
        managed = getattr(origin, "repo_dir", None)
        root = Path(managed).resolve() if managed else self._component.parents[1]
        checkout = self._checkout(root)
        ref = origin.ref if origin else None
        url = origin.url if origin and origin.url else root.as_uri()
        try:
            # Do not attribute a copied component to an unrelated configuration repo.
            if not managed and not checkout.contains(
                "components/git_tracker/text_sensor.py", "sensor.yaml"
            ):
                return None
            return Snapshot(Source(url, ref, SourceKind.SELF, root), checkout.snapshot(ref))
        except RepositoryError:
            return None

    def _local_source(self, directory):
        for root in (directory, *directory.parents):
            if not (root / ".git").exists():
                continue
            path = (directory / "__init__.py").relative_to(root).as_posix()
            checkout = self._checkout(root)
            try:
                if not checkout.contains(path):
                    return None
                return Source(root.as_uri(), checkout.branch, SourceKind.LOCAL, root)
            except RepositoryError:
                return None
        return None

    def _local_modules(self, directory, index):
        # get_sources() follows the configuration order. Only check allowed modules.
        entries = CORE.raw_config.get(CONF_EXTERNAL_COMPONENTS, [])
        if not isinstance(entries, list):
            entries = [entries]
        allowed = entries[index].get(CONF_COMPONENTS, "all")
        if allowed == "all":
            paths = (p.parent for p in sorted(directory.glob("*/__init__.py")))
        else:
            if isinstance(allowed, str):
                allowed = [allowed]
            paths = (directory / name for name in allowed)
        for path in paths:
            module = path.resolve()
            if module == self._component:
                continue
            if module not in self._local:
                self._local[module] = self._local_source(module)
            if self._local[module]:
                yield module, self._local[module]

    def _components(self, *, managed, local, path=None):
        if self._external is None:
            raise EsphomeError("Diese ESPHome-Version unterstützt keine externen Git-Quellen.")
        for index, item in enumerate(self._external):
            directory = Path(item.components_dir).resolve()
            if item.url and managed and item != self._origin:
                if not item.repo_dir:
                    raise EsphomeError("Git-Checkout der externen Komponente fehlt.")
                yield Source(item.url, item.ref, SourceKind.EXTERNAL, Path(item.repo_dir))
            elif not item.url and local:
                for module, source in self._local_modules(directory, index):
                    if path is None or path in (directory, module):
                        yield source

    def discover(self, options: TrackOptions) -> tuple[Source, ...]:
        available = []
        if options.packages:
            if self._packages is None:
                raise EsphomeError("Diese ESPHome-Version unterstützt track.packages nicht.")
            available.extend(self._packages)
        if options.external_components or options.local_repositories:
            available.extend(self._components(
                managed=options.external_components, local=options.local_repositories
            ))
        return tuple(dict.fromkeys(available))

    def _single_package(self):
        if self._packages is None:
            raise EsphomeError("Diese ESPHome-Version benötigt eine explizite Angabe von source.")
        candidates = set(self._packages)
        if len(candidates) > 1 and self._origin and self._origin.url:
            own = RepositoryIdentity.from_url(self._origin.url)
            candidates = {s for s in candidates if s.repository != own} or candidates
        if len(candidates) != 1:
            raise EsphomeError(
                f"git_tracker erkennt {len(candidates)} Git-Paketquellen. "
                "Genau eine Quelle erforderlich oder source mit url und ggf. ref angeben."
            )
        return candidates.pop()

    def resolve(self, selector) -> Source:
        """Manual selectors bypass automatic inclusion and exclusion switches."""
        if selector is None:
            return self._single_package()
        source = _parse_selector(selector)
        if source.get(CONF_TYPE) == "local":
            path = Path(CORE.relative_config_path(source[CONF_PATH])).resolve()
            matches = set(self._components(managed=False, local=True, path=path))
            if len(matches) == 1:
                return matches.pop()
            if matches:
                raise EsphomeError("Mehrere lokale Git-Quellen. Pfad zum Komponentenordner angeben.")
            raise EsphomeError("Keine externe Komponente mit Git-Checkout unter diesem Pfad.")

        requested = Source(source[CONF_URL], source.get(CONF_REF))
        if CONF_TYPE not in source and (self._packages is None or requested in self._packages):
            return requested
        for item in self._components(managed=True, local=False):
            if (item.url, item.ref) == (requested.url, requested.ref):
                return item
        raise EsphomeError(
            "Quelle nicht als ESPHome-Paket oder externe Komponente geladen. "
            "URL (inklusive .git) und ref müssen exakt übereinstimmen."
        )

    def revision(self, source: Source) -> Revision:
        root = source.repo or _package_path(source)
        try:
            return self._checkout(root).snapshot(
                source.ref, tags=source.kind != SourceKind.PACKAGE,
                dirty=source.kind == SourceKind.LOCAL,
            )
        except RepositoryError as exc:
            raise EsphomeError(
                f"Git-Version für {source.repository.log_name} nicht lesbar."
            ) from exc


def get_catalog():
    if "git_tracker_catalog" not in CORE.data:
        CORE.data["git_tracker_catalog"] = SourceCatalog()
    return CORE.data["git_tracker_catalog"]
