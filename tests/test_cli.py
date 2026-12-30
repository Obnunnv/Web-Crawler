import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PASSWORD = "correct horse battery staple"


class CLITests(unittest.TestCase):
    def test_authenticated_create_status_and_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "db.sqlite")
            def run(*args, auth=True):
                flags = ["--user", "admin", "--password-stdin"] if auth else ["--password-stdin"]
                return subprocess.run([sys.executable, "-m", "bassoon", "--db", db, *flags, *args],
                                      input=PASSWORD + "\n", capture_output=True, text=True,
                                      check=True).stdout
            run("init-admin", "admin", auth=False)
            job = run("create", "https://example.com/").strip()
            self.assertEqual(len(job), 32)
            self.assertIn(job, run("status"))
            self.assertEqual(run("export", job, "--format", "json"), "[]")

    def test_unauthenticated_cli_cannot_read_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = subprocess.run([sys.executable, "-m", "bassoon", "--db",
                                str(Path(tmp) / "db.sqlite"), "status"],
                               capture_output=True, text=True)
            self.assertNotEqual(p.returncode, 0)

