"""Contracts between ESPHome's separate caches and manual selectors."""

from pathlib import Path
import unittest
from unittest.mock import patch

from esphome.components.external_components import ExternalSource
from esphome.components.packages import RemotePackageSource

from components.git_tracker import catalog
from components.git_tracker.model import Source, SourceKind
from components.git_tracker.tracking import TrackOptions
from support import PROJECT, git


class CatalogTest(unittest.TestCase):
    def test_local_tracker_before_device_config_is_loaded(self):
        with patch.object(catalog.CORE, "config_path", None):
            tracker = catalog.SourceCatalog().tracker
        self.assertIsNotNone(tracker)
        self.assertEqual(tracker.revision.sha, git(PROJECT, "rev-parse", "HEAD"))

    def test_selectors_prefer_the_expected_checkout(self):
        url = "https://github.com/user/repo.git"
        package = RemotePackageSource(url, "main")
        external = ExternalSource(Path("other/components"), url, "main", Path("other"))
        with (
            patch.object(catalog.CORE, "config_path", Path.cwd() / "device.yaml"),
            patch.object(catalog.packages, "get_remote_package_sources", return_value=(package,)),
            patch.object(catalog.external_components, "get_sources", return_value=[external]),
        ):
            sources = catalog.SourceCatalog()
            self.assertEqual(len(sources.discover(TrackOptions())), 2)
            self.assertEqual(sources.resolve(None).kind, SourceKind.PACKAGE)
            for selector in ({"url": url, "ref": "main"}, "github://user/repo/file.yaml@main"):
                self.assertEqual(sources.resolve(selector).kind, SourceKind.PACKAGE)
            for selector in ({"type": "git", "url": url, "ref": "main"}, "github://user/repo@main"):
                self.assertEqual(sources.resolve(selector).kind, SourceKind.EXTERNAL)

    def test_cache_uses_original_url_and_omitted_ref(self):
        source = Source("https://Git.Example/team/repo.git", None)
        with (
            patch.object(catalog.git, "_cache_key", return_value="key") as key,
            patch.object(catalog.git, "_compute_destination_path", return_value=Path.cwd()) as path,
            patch.object(catalog.GitRepository, "snapshot"),
        ):
            catalog.SourceCatalog().revision(source)
            key.assert_called_once_with(source.url, None)
            path.assert_called_once_with("key", "packages")


class ContextTest(unittest.TestCase):
    def test_context_is_scoped_to_one_build(self):
        from components.git_tracker.context import get_context

        with patch.object(catalog.CORE, "data", {}):
            first = get_context()
            self.assertIs(get_context(), first)
            self.assertEqual(list(catalog.CORE.data), ["git_tracker"])
        with patch.object(catalog.CORE, "data", {}):
            self.assertIsNot(get_context().catalog, first.catalog)
