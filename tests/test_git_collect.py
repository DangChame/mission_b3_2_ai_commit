"""임시 git 저장소를 실제로 만들어서 수집 로직을 확인한다."""

import os
import subprocess
import tempfile
import unittest

from aicommit import git_collect
from aicommit.errors import NoChanges, NotAGitRepo


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


class TestCollect(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = self.tmp.name
        git(self.path, "init", "-q", "-b", "main")
        git(self.path, "config", "user.email", "test@example.com")
        git(self.path, "config", "user.name", "test")
        with open(os.path.join(self.path, "a.py"), "w") as handle:
            handle.write("print(1)\n")
        git(self.path, "add", "a.py")
        git(self.path, "commit", "-q", "-m", "init")

    def tearDown(self):
        self.tmp.cleanup()

    def test_no_changes_raises(self):
        with self.assertRaises(NoChanges):
            git_collect.collect(cwd=self.path)

    def test_collects_modification(self):
        with open(os.path.join(self.path, "a.py"), "w") as handle:
            handle.write("print(2)\n")
        changes = git_collect.collect(cwd=self.path)
        self.assertEqual(["a.py"], changes.files)
        self.assertIn("print(2)", changes.diff_raw)
        self.assertEqual("main", changes.branch)
        self.assertGreater(changes.diff_line_count, 0)

    def test_untracked_file_counted(self):
        with open(os.path.join(self.path, "new.md"), "w") as handle:
            handle.write("hi\n")
        changes = git_collect.collect(cwd=self.path)
        self.assertIn("new.md", changes.files)

    def test_staged_only(self):
        with open(os.path.join(self.path, "a.py"), "w") as handle:
            handle.write("print(3)\n")
        with open(os.path.join(self.path, "b.py"), "w") as handle:
            handle.write("print(4)\n")
        git(self.path, "add", "a.py")
        changes = git_collect.collect(staged_only=True, cwd=self.path)
        self.assertIn("print(3)", changes.diff_raw)
        self.assertNotIn("print(4)", changes.diff_raw)

    def test_subdirectory_rejected(self):
        sub = os.path.join(self.path, "deep")
        os.makedirs(sub)
        with self.assertRaises(NotAGitRepo):
            git_collect.collect(cwd=sub)

    def test_non_repo_rejected(self):
        with tempfile.TemporaryDirectory() as plain:
            with self.assertRaises(NotAGitRepo):
                git_collect.collect(cwd=plain)


if __name__ == "__main__":
    unittest.main()
