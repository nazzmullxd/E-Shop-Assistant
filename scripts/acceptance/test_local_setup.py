"""Local setup and bootstrap guard regression checks (no live containers)."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from local_setup import prepare_compose_env

ROOT = Path(__file__).resolve().parents[2]


class LocalSetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        shutil.copy(ROOT / "deploy/local/.env.example", self.directory / ".env.example")

    def test_new_private_env_matches_database_password(self):
        self.assertTrue(prepare_compose_env(self.directory))
        target = self.directory / ".env"
        values = dict(
            line.split("=", 1)
            for line in target.read_text().splitlines()
            if line and not line.startswith("#")
        )
        self.assertIn(":" + values["POSTGRES_PASSWORD"] + "@db:", values["DATABASE_URL"])
        self.assertEqual(len(values["AUTH_JWT_SECRET_KEY"]), 64)
        self.assertNotEqual(values["POSTGRES_PASSWORD"], values["AUTH_JWT_SECRET_KEY"])
        self.assertNotIn("CHANGE_ME", target.read_text())
        if os.name == "posix":
            self.assertEqual(target.stat().st_mode & 0o077, 0)

    def test_existing_configuration_never_overwritten(self):
        target = self.directory / ".env"
        target.write_text("existing configuration")
        self.assertFalse(prepare_compose_env(self.directory))
        self.assertEqual(target.read_text(), "existing configuration")

    def test_email_links_use_the_gateway_and_existing_next_routes(self):
        from urllib.parse import urlsplit

        self.assertTrue(prepare_compose_env(self.directory))
        values = dict(
            line.split("=", 1)
            for line in (self.directory / ".env").read_text().splitlines()
            if line and not line.startswith("#")
        )
        for setting in (
            "EMAIL_VERIFICATION_URL",
            "PASSWORD_RESET_URL",
            "STAFF_INVITATION_URL",
            "CUSTOMER_EMAIL_CHANGE_URL",
        ):
            target = urlsplit(values[setting])
            self.assertEqual(f"{target.scheme}://{target.netloc}", "http://127.0.0.1:8080")
            self.assertTrue(
                (ROOT / "web/src/app/(customer)" / target.path.lstrip("/") / "page.tsx").is_file()
            )

    def test_unknown_placeholder_rejected_before_file_creation(self):
        example = self.directory / ".env.example"
        with example.open("a") as stream:
            stream.write("\nOTHER=CHANGE_ME_UNKNOWN\n")
        with self.assertRaises(ValueError):
            prepare_compose_env(self.directory)
        self.assertFalse((self.directory / ".env").exists())

    def test_api_startup_health_requires_database_readiness(self):
        source = (ROOT / "deploy/local/compose.yaml").read_text()
        api = source.split("\n  api:\n", 1)[1].split("\n  frontend:\n", 1)[0]
        health = api.split("    healthcheck:\n", 1)[1]
        self.assertIn("/api/v1/health/ready", health)
        self.assertNotIn("/api/v1/health/live", health)
        self.assertIn("timeout=7", health)
        self.assertIn("timeout: 9s", health)

    @unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "POSIX shell required")
    def test_bootstrap_waits_and_refuses_nonempty_schema(self):
        prepare_compose_env(self.directory)
        shutil.copy(ROOT / "deploy/local/bootstrap-empty-db.sh", self.directory)
        fake = self.directory / "docker"
        fake.write_text(
            '#!/bin/sh\nprintf "%s\\n" "$*" >> "$CALL_LOG"\ncase "$*" in *"exec -T db '
            'psql"*) echo 3;; esac\n'
        )
        fake.chmod(0o700)
        log = self.directory / "calls"
        result = subprocess.run(
            ["bash", str(self.directory / "bootstrap-empty-db.sh")],
            env={
                **os.environ,
                "PATH": str(self.directory) + os.pathsep + os.environ["PATH"],
                "CALL_LOG": str(log),
            },
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 3)
        calls = log.read_text().splitlines()
        self.assertEqual(len(calls), 2)
        self.assertIn("up -d --wait --wait-timeout 120 db", calls[0])
        self.assertIn("exec -T db psql", calls[1])
        self.assertIn("Refusing to bootstrap", result.stderr)
