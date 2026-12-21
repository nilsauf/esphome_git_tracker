"""Public names must never expose credentials, queries or local parent paths."""

import unittest

from tracker_core.model import RepositoryIdentity, Source


class IdentityTest(unittest.TestCase):
    def test_namespace_and_credentials(self):
        url = "https://user:token@Git.Example:8080/a/b/c.git?key=private"
        source = Source(url, "main")
        repo = source.repository
        self.assertEqual(source.url, url)
        self.assertEqual(repo.log_name, "git.example:8080/a/b/c")
        self.assertEqual(repo.display_name, "a⁄b⁄c")
        self.assertNotIn("token", repr(source))
        self.assertNotIn("private", repr(repo))
        self.assertTrue(repo.matches("a/b/c.git"))
        self.assertFalse(repo.matches("b/c"))
        self.assertTrue(repo.matches("https://git.example:8080/a/b/c?key=private"))
        self.assertFalse(repo.matches("https://git.example:8080/a/b/c?key=other"))

    def test_local_identity_retains_parent_but_hides_it_in_output(self):
        repo = RepositoryIdentity.from_url("file:///private/project")
        self.assertTrue(repo.matches("project"))
        self.assertFalse(repo.matches("file:///other/project"))
        self.assertEqual(repo.log_name, "project")
        self.assertEqual(repo.display_name, "project")
