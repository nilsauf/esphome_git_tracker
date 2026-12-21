"""Read-only Git operations. One instance represents a checkout during one build."""

from collections.abc import Callable
from functools import cached_property
from pathlib import Path
import re

from .model import Revision


class RepositoryError(Exception):
    """The checkout cannot provide the requested Git metadata."""


class GitRepository:
    def __init__(self, root: Path, run: Callable[[Path, list[str]], str]):
        self.root = root
        self._run = run

    def _git(self, *args):
        if not (self.root / ".git").exists():
            raise RepositoryError("Git-Checkout fehlt.")
        return self._run(self.root, list(args))

    @cached_property
    def _head(self):
        sha = self._git("rev-parse", "--verify", "HEAD").strip()
        if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", sha):
            raise RepositoryError("Ungültige Git-Commit-ID.")
        return sha

    @cached_property
    def _short_head(self):
        # Abbreviate the captured commit even if HEAD moves during the build.
        short = self._git("rev-parse", "--short", self._head).strip()
        if not short or not self._head.startswith(short):
            raise RepositoryError("Invalid abbreviated Git commit ID.")
        return short

    @cached_property
    def branch(self) -> str | None:
        ref = self._git("rev-parse", "--abbrev-ref", "HEAD").strip()
        return None if ref == "HEAD" else ref

    def contains(self, *paths: str) -> bool:
        """Check committed paths relative to this checkout, including non-ASCII names."""
        files = self._git(
            "--literal-pathspecs", "ls-tree", "-z", "--name-only", self._head, "--", *paths
        )
        return set(paths).issubset(files.split("\0"))

    @cached_property
    def _dirty(self):
        return bool(self._git(
            "--no-optional-locks", "status", "--porcelain", "--untracked-files=no"
        ).strip())

    @cached_property
    def _tags(self):
        return self._git("tag", "--points-at", self._head, "--sort=-version:refname").splitlines()

    def _exact_tag(self, ref):
        if ref:
            requested = ref.removeprefix("refs/tags/")
            if requested in self._tags:
                return requested
            # A shallow fetch can leave only FETCH_HEAD. Verify the peeled
            # commit of the named tag, including for annotated tags.
            path = self.root / self._git("rev-parse", "--git-path", "FETCH_HEAD").strip()
            if path.is_file():
                with path.open(encoding="utf-8", errors="replace") as stream:
                    record = stream.readline()
                if record.partition("\t\t")[2].startswith(f"tag '{requested}' of "):
                    if self._git("rev-parse", "--verify", "FETCH_HEAD^{commit}").strip() == self._head:
                        return requested
        return self._tags[0] if self._tags else None

    def snapshot(self, ref=None, *, tags=True, dirty=False) -> Revision:
        sha = self._head
        try:
            tag = self._exact_tag(ref) if tags else None
        except (RepositoryError, OSError, UnicodeError):
            # Tags are optional, but never silently guess a missing commit.
            tag = None
        return Revision(sha, self._short_head, tag, self._dirty if dirty else False)
