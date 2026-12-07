"""Regression tests for the publication gate (all inputs are synthetic)."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PublicationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.env = {
            **os.environ, "GIT_AUTHOR_NAME": "Test", "GIT_COMMITTER_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.invalid", "GIT_COMMITTER_EMAIL": "test@example.invalid",
        }
        self.git("init", "-q")
        for name in ("tools/check_data.py", "tools/check_publication_secrets.py", "config/sources.json"):
            path = self.repo / name
            path.parent.mkdir(exist_ok=True)
            shutil.copyfile(ROOT / name, path)
        self.put("old.json", self.signed_url())
        self.commit()
        self.git("branch", "published")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, env=self.env,
                              capture_output=True, text=True, check=True).stdout

    def put(self, name, contents):
        (self.repo / name).write_text(contents + "\n", encoding="utf-8")

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "Test fixture")

    @staticmethod
    def signed_url():
        return "https://files.example.invalid/object?" + "X-Amz-" + "Signature=syntheticabcdef"

    def check(self, base="published"):
        return subprocess.run([sys.executable, "tools/check_data.py", "--publication-base", base],
                              cwd=self.repo, capture_output=True, text=True)

    def test_clean_commit_does_not_rescan_published_history(self):
        (self.repo / "old.json").write_text(self.signed_url() + "\nclean new line\n", encoding="utf-8")
        self.put("new.json", "https://www.example.invalid/report?utm_source=geo")
        self.commit()
        self.assertEqual(self.check().returncode, 0)

    def test_blocks_signed_url_without_echoing_value(self):
        self.put("run.json", "clean first line\n" + self.signed_url())
        self.commit()
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("run.json:2", result.stderr)
        self.assertNotIn("syntheticabcdef", result.stderr)

    def test_intermediate_commit_counts_even_after_deletion(self):
        sample = "AS" + "IA" + "1" * 16
        self.put("run.json", sample)
        self.commit()
        (self.repo / "run.json").unlink()
        self.commit()
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("run.json:1", result.stderr)
        self.assertNotIn(sample, result.stderr)

    def test_missing_base_fails_closed(self):
        self.assertEqual(self.check("not-a-ref").returncode, 1)


if __name__ == "__main__":
    unittest.main()
