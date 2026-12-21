"""Read a real local repository through the same command adapter as ESPHome."""

from pathlib import Path
import subprocess
import tempfile
import unittest

from components.git_tracker.git_repository import GitRepository, RepositoryError
from components.git_tracker.catalog import _run_git


class GitRepositoryTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.git("init", "-qb", "main")
        self.file = self.root / "ä.txt"
        self.file.write_text("first")
        self.git("add", ".")
        self.git("commit", "-qm", "Initial")
        self.repo = GitRepository(self.root, _run_git)

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
             "-c", "commit.gpgsign=false", *args], cwd=self.root, text=True,
        ).strip()

    def test_short_hash_uses_git_abbreviation_of_captured_head(self):
        self.git("config", "core.abbrev", "10")
        sha = self.git("rev-parse", "HEAD")
        short = self.git("rev-parse", "--short", "HEAD")
        self.assertTrue(self.repo.contains("ä.txt"))
        self.git("commit", "-qm", "Another", "--allow-empty")
        revision = self.repo.snapshot()
        self.assertEqual(revision.sha, sha)
        self.assertEqual(revision.short_sha, short)

    def test_exact_tags_and_snapshot_lifetime(self):
        self.git("tag", "-a", "v1", "-m", "Annotated")
        self.git("tag", "v2")
        first = self.repo.snapshot("v1")
        self.assertEqual(first.tag, "v1")
        self.assertEqual(self.repo.snapshot().tag, "v2")
        self.git("commit", "-qm", "Another", "--allow-empty")
        self.assertEqual(self.repo.snapshot("v1"), first)
        later = GitRepository(self.root, _run_git).snapshot("v1")
        self.assertNotEqual(first.sha, later.sha)
        self.assertIsNone(later.tag)

    def test_dirty_and_membership(self):
        self.assertTrue(self.repo.contains("ä.txt"))
        self.assertFalse(self.repo.contains("ä.txt", "absent"))
        (self.root / "untracked").touch()
        self.assertFalse(self.repo.snapshot(dirty=True).dirty)
        self.file.write_text("modified")
        self.assertTrue(GitRepository(self.root, _run_git).snapshot(dirty=True).dirty)

    def test_detached_linked_worktree(self):
        worktree = self.root / "linked"
        self.git("worktree", "add", "-q", "--detach", str(worktree))
        other = GitRepository(worktree, _run_git)
        self.assertIsNone(other.branch)
        self.assertEqual(other.snapshot(), self.repo.snapshot())

    def test_no_parent_fallback(self):
        missing = self.root / "missing"
        missing.mkdir()
        with self.assertRaises(RepositoryError):
            GitRepository(missing, _run_git).snapshot()
