import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class CLITests(unittest.TestCase):
    def test_create_status_and_export_without_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "db.sqlite")
            def run(*args):
                return subprocess.run([sys.executable, "-m", "bassoon", "--db", db, *args],
                                      capture_output=True, text=True, check=True).stdout
            job = run("create", "https://example.com/").strip()
            self.assertEqual(len(job), 32)
            self.assertIn(job, run("status"))
            self.assertEqual(run("export", job, "--format", "json"), "[]")

    def test_invalid_seed_returns_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = subprocess.run([sys.executable, "-m", "bassoon", "--db",
                                str(Path(tmp) / "db.sqlite"), "create", "file:///etc/passwd"],
                               capture_output=True, text=True)
            self.assertNotEqual(p.returncode, 0)

