"""Strict redirect verification must not follow external URLs or accept a final 200."""

import importlib.util
import unittest
from pathlib import Path

path = Path(__file__).resolve().parents[1] / "release" / "smoke_next.py"
spec = importlib.util.spec_from_file_location("n14_gateway_smoke", path)
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)


class GatewayRedirectSafetyTests(unittest.TestCase):
    def test_expected_local_redirect(self):
        self.assertTrue(
            smoke.verification_redirect_ok(
                302, {"Location": "/verify-email?token=read-only"}, "http://127.0.0.1:8080"
            )
        )

    def test_external_or_wrong_location_rejected(self):
        for location in (
            "https://example.com/verify-email?token=read-only",
            "//example.com/verify-email?token=read-only",
            "/login?token=read-only",
            "/verify-email?token=other",
        ):
            self.assertFalse(
                smoke.verification_redirect_ok(302, {"Location": location}, "http://127.0.0.1:8080")
            )

    def test_same_origin_absolute_redirect_accepted(self):
        self.assertTrue(
            smoke.verification_redirect_ok(
                302,
                {"Location": "http://127.0.0.1:8080/verify-email?token=read-only"},
                "http://127.0.0.1:8080",
            )
        )

    def test_no_final_200_accepted(self):
        self.assertFalse(smoke.verification_redirect_ok(200, {}, "http://127.0.0.1:8080"))

    def test_no_redirect_to_other_origin(self):
        handler = smoke.BlockRedirects()
        self.assertIsNone(
            handler.redirect_request(None, None, 302, "found", {}, "https://example.com/")
        )


if __name__ == "__main__":
    unittest.main()
