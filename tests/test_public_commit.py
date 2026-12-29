"""Exercise publication guards against real Git indexes and histories."""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


GUARD = Path(__file__).resolve().parents[1] / "tools/check_public_commit.py"


class PublicCommitTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.write(".public-files", ".public-files\n.gitignore\napp.py\n")
        self.write("app.py", "print('public example')\n")
        self.git("add", ".public-files", "app.py")

    def git(self, *arguments):
        return subprocess.run(["git", *arguments], cwd=self.repo, check=True, capture_output=True, text=True)

    def write(self, name, text):
        target = self.repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def commit_fixture(self):
        self.git("-c", "core.hooksPath=/dev/null", "-c", "user.name=Test Fixture",
                 "-c", "user.email=fixture@example.invalid", "commit", "-qm", "Synthetic fixture")

    def secret_fixture(self):
        # Generated at runtime. This is not an issued or usable credential.
        return "AI" + "za" + hashlib.sha256(b"synthetic publication guard fixture").hexdigest()[:35]

    def run_guard(self, *arguments, env=None):
        return subprocess.run([sys.executable, str(GUARD), *(arguments or ("--staged",))],
                              cwd=self.repo, env=env, capture_output=True, text=True, timeout=90)

    def test_approved_public_snapshot_passes(self):
        result = self.run_guard()
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_force_added_ignored_configuration_is_blocked(self):
        self.write(".gitignore", "config.json\n")
        self.write("config.json", '{"local_setting": "private"}\n')
        self.git("add", ".gitignore")
        self.git("add", "-f", "config.json")
        result = self.run_guard()
        self.assertEqual(result.returncode, 1)
        self.assertIn("unapproved or sensitive", result.stderr)

    def test_unstaged_policy_edit_cannot_approve_staged_notes(self):
        self.write("client-notes.md", "Synthetic private project notes\n")
        self.git("add", "client-notes.md")
        self.write(".public-files", ".public-files\napp.py\nclient-notes.md\n")
        result = self.run_guard()
        self.assertEqual(result.returncode, 1)
        self.assertIn("unapproved or sensitive", result.stderr)

    def test_staged_secret_is_found_after_working_copy_is_cleaned(self):
        secret = self.secret_fixture()
        self.write("app.py", f'api_key = "{secret}"\n')
        self.git("add", "app.py")
        self.write("app.py", "print('clean working copy')\n")
        result = self.run_guard()
        self.assertEqual(result.returncode, 1)
        self.assertTrue(secret not in result.stdout + result.stderr, "Scanner output must redact values")

    def test_complete_index_is_scanned_without_staged_changes(self):
        self.write("app.py", f'api_key = "{self.secret_fixture()}"\n')
        self.git("add", "app.py")
        self.commit_fixture()
        self.assertEqual(self.run_guard().returncode, 1)

    def test_inline_suppression_cannot_hide_a_secret(self):
        self.write("app.py", f'api_key = "{self.secret_fixture()}"  # gitleaks:allow\n')
        self.git("add", "app.py")
        self.assertEqual(self.run_guard().returncode, 1)

    def test_untracked_scanner_configuration_cannot_hide_a_secret(self):
        self.write(".gitleaks.toml", '[allowlist]\ndescription="Synthetic ignore-all rule"\npaths=[".*"]\n')
        self.write("app.py", f'api_key = "{self.secret_fixture()}"\n')
        self.git("add", "app.py")
        result = self.run_guard()
        self.assertEqual(result.returncode, 1)
        self.assertIn("leaks found", result.stderr)

    def test_changed_media_needs_a_new_review(self):
        self.write("demo.png", "synthetic media fixture")
        fingerprint = self.git("hash-object", "demo.png").stdout.strip()
        self.write(".public-files", f'.public-files\napp.py\ndemo.png\t{fingerprint}\n')
        self.git("add", "demo.png", ".public-files")
        self.assertEqual(self.run_guard().returncode, 0)
        self.write("demo.png", "changed synthetic media fixture")
        self.git("add", "demo.png")
        result = self.run_guard()
        self.assertEqual(result.returncode, 1)
        self.assertIn("Media changed after review", result.stderr)

    def test_removed_secret_still_blocks_reachable_history(self):
        self.write("app.py", f'api_key = "{self.secret_fixture()}"\n')
        self.git("add", "app.py")
        self.commit_fixture()
        self.write("app.py", "print('clean current tree')\n")
        self.git("add", "app.py")
        self.commit_fixture()
        self.assertEqual(self.run_guard("--revision", "HEAD").returncode, 1)

    def test_missing_scanner_blocks_committing(self):
        binaries = self.root / "bin"
        binaries.mkdir()
        (binaries / "git").symlink_to(shutil.which("git"))
        environment = dict(os.environ, PATH=str(binaries))
        result = self.run_guard(env=environment)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Install gitleaks", result.stderr)

    def test_removing_the_approved_file_list_blocks_committing(self):
        self.commit_fixture()
        self.git("rm", ".public-files")
        self.assertEqual(self.run_guard().returncode, 1)

    def test_symlink_cannot_be_published_as_an_approved_file(self):
        (self.repo / "app.py").unlink()
        (self.repo / "app.py").symlink_to("../local-file")
        self.git("add", "app.py")
        self.assertEqual(self.run_guard().returncode, 1)


if __name__ == "__main__":
    unittest.main()
