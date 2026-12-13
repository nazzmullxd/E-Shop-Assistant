"""Publication boundaries must not depend on local historical source archives."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "release"))
from source_audit import publication_violations


class PublicationTests(unittest.TestCase):
    def test_archives_credentials_and_generated_files_are_rejected(self):
        files = [
            "history.zip",
            "backups/old.tar.gz",
            "legacy/source.sha256",
            "docs/history/report.json",
            "backend/.env",
            "web/.env.local",
            "web/.next/server/page.js",
            "web/node_modules/pkg/index.js",
            "backend/media-store/private.png",
            "tls/private.key",
            ".vercel/project.json",
            "web/.vercel/.env.preview.local",
            "reports/result.json",
            "reports/screenshot.png",
            "web/.cache/state.json",
            "web/coverage/index.html",
            ".coverage",
            ".coverage.worker",
        ]
        self.assertEqual(publication_violations(files), sorted(files))

    def test_current_assets_templates_migrations_and_report_are_allowed(self):
        files = [
            "web/public/vendor/bootstrap-5.3.3.min.css",
            "backend/.env.example",
            "deploy/local/.env.example",
            "docs/academic/SmartStock-Requirements-Design.pdf",
            "backend/alembic/versions/0012_customer_ai_conversations.py",
            "web/public/legacy-route-bridge.mjs",
            "web/tests/fixtures/routes.json",
        ]
        self.assertEqual(publication_violations(files), [])

    def test_unsafe_repository_paths_are_rejected(self):
        self.assertEqual(
            publication_violations(["../private.txt", "/absolute/file", "a\\b"]),
            ["../private.txt", "/absolute/file", "a\\b"],
        )


if __name__ == "__main__":
    unittest.main()
