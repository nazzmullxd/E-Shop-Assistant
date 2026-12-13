"""A protected login page or an empty successful API must never pass the hosting gate."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "release"))
from smoke_vercel import check


class VercelSmokeTest(unittest.TestCase):
    def test_protection_page_is_a_failure(self):
        checks = check(
            "https://shop.vercel.app",
            lambda base, path: (401, "Sign in to Vercel", {}),
            backend_unavailable=True,
        )
        self.assertTrue(all(not row["pass"] for row in checks))

    def test_successful_but_empty_api_is_not_an_unavailable_preview(self):
        checks = check(
            "https://shop.vercel.app", lambda base, path: (200, "{}", {}), backend_unavailable=True
        )
        api = [row for row in checks if row.get("path", "").startswith("/api/v1/")]
        self.assertTrue(api)
        self.assertTrue(all(not row["pass"] for row in api))

    def test_readiness_unavailable_does_not_pass_connected_api_gate(self):
        checks = check(
            "https://shop.vercel.app",
            lambda base, path: (
                503,
                '{"error":{"code":"SERVICE_UNAVAILABLE"}}',
                {"Cache-Control": "private, no-store"},
            ),
        )
        health = [row for row in checks if row["check"] == "backend health"]
        self.assertEqual(len(health), 2)
        self.assertTrue(all(not row["pass"] for row in health))


if __name__ == "__main__":
    unittest.main()
