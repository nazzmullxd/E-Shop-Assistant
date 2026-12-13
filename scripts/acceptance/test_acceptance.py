"""Unit tests for fail-closed acceptance checks; no npm install, network or DB calls."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from acceptance import (
    backend_checks,
    build_checks,
    dependency_checks,
    integration_checks,
    integration_execution_result,
    integration_target,
    lockfile_check,
    record,
    run,
    runtime_checks,
    summarize,
)


class AcceptanceTests(unittest.TestCase):
    def test_missing_lockfile_is_blocked(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            (p / "package.json").write_text(
                '{"name":"test","version":"1","dependencies":{"react":"19.3.1"}}'
            )
            ok, why = lockfile_check(p / "package.json", p / "package-lock.json")
            self.assertFalse(ok)
            self.assertIn("Missing", why)

    def test_unresolved_lockfile_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            manifest = {"name": "test", "version": "1", "dependencies": {"react": "19.3.1"}}
            lock = {
                "lockfileVersion": 3,
                "packages": {"": manifest, "node_modules/react": {"version": "19.3.1"}},
            }
            for name, content in (("package.json", manifest), ("package-lock.json", lock)):
                (p / name).write_text(json.dumps(content))
            ok, why = lockfile_check(p / "package.json", p / "package-lock.json")
            self.assertFalse(ok)
            self.assertIn("fully resolved", why)

    def test_lock_must_match_manifest(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            manifest = {"name": "test", "version": "1", "dependencies": {"react": "19.3.1"}}
            lock = {
                "lockfileVersion": 3,
                "packages": {
                    "": {"name": "test", "version": "1", "dependencies": {"react": "18"}},
                    "node_modules/react": {
                        "version": "18",
                        "resolved": "https://registry.npmjs.org/react/-/react-18.tgz",
                        "integrity": "sha512-test",
                    },
                },
            }
            for name, content in (("package.json", manifest), ("package-lock.json", lock)):
                (p / name).write_text(json.dumps(content))
            ok, why = lockfile_check(p / "package.json", p / "package-lock.json")
            self.assertFalse(ok)
            self.assertIn("disagrees", why)

    def test_malformed_json_shapes_fail_closed(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            manifest = {"name": "test", "version": "1", "dependencies": {"react": "19.3.1"}}
            for package, lock in (
                (manifest, []),
                (None, {}),
                ({**manifest, "dependencies": []}, {}),
            ):
                (p / "package.json").write_text(json.dumps(package))
                (p / "package-lock.json").write_text(json.dumps(lock))
                self.assertFalse(lockfile_check(p / "package.json", p / "package-lock.json")[0])

    def test_exact_pin_must_match_resolved_version(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            manifest = {"name": "test", "version": "1", "dependencies": {"react": "19.3.1"}}
            item = {
                "version": "19.3.0",
                "resolved": "https://registry.npmjs.org/react/-/react.tgz",
                "integrity": "sha512-test",
            }
            lock = {"lockfileVersion": 3, "packages": {"": manifest, "node_modules/react": item}}
            (p / "package.json").write_text(json.dumps(manifest))
            for version, valid in (("19.3.0", False), ("19.3.1", True)):
                item["version"] = version
                (p / "package-lock.json").write_text(json.dumps(lock))
                self.assertEqual(
                    lockfile_check(p / "package.json", p / "package-lock.json")[0], valid
                )
            item["integrity"] = True
            (p / "package-lock.json").write_text(json.dumps(lock))
            self.assertFalse(lockfile_check(p / "package.json", p / "package-lock.json")[0])

    def test_missing_lockfile_blocks_install_and_build_without_running(self):
        with patch("acceptance.lockfile_check", return_value=(False, "Offline")):
            with patch("acceptance.run") as caller:
                steps = build_checks()
                caller.assert_not_called()
            self.assertEqual([step["status"] for step in steps], ["BLOCKED"] * 6)

    def test_independent_lint_and_types_collect_both_failures(self):
        with patch("acceptance.lockfile_check", return_value=(True, "Resolved")):
            with patch(
                "acceptance.run",
                side_effect=[
                    record("install", "PASS"),
                    record("formatting", "PASS"),
                    record("lint", "FAIL"),
                    record("types", "FAIL"),
                ],
            ) as caller:
                checks = build_checks()
        self.assertEqual(caller.call_count, 4)
        self.assertEqual(
            [step["status"] for step in checks], ["PASS", "PASS", "PASS", "FAIL", "FAIL", "BLOCKED"]
        )

    def test_formatting_failure_blocks_build_while_collecting_lint_and_types(self):
        with patch("acceptance.lockfile_check", return_value=(True, "Resolved")):
            with patch(
                "acceptance.run",
                side_effect=[
                    record("install", "PASS"),
                    record("formatting", "FAIL"),
                    record("lint", "PASS"),
                    record("types", "PASS"),
                ],
            ) as caller:
                checks = build_checks()
        self.assertEqual(caller.call_count, 4)
        self.assertEqual(checks[-1]["status"], "BLOCKED")
        self.assertIn("Formatting", checks[-1]["detail"])

    def test_dependency_preflight_never_installs_or_changes_pins(self):
        with patch("acceptance.lockfile_check", return_value=(False, "Missing")):
            with patch("acceptance.run", return_value=record("registry", "FAIL")) as caller:
                checks = dependency_checks()
        self.assertEqual(caller.call_args.args[1][:2], ["npm", "ping"])
        self.assertEqual([step["status"] for step in checks], ["FAIL", "BLOCKED"])

    def test_runtime_smoke_does_not_invoke_database_or_deployment_commands(self):
        with patch("acceptance.run", return_value=record("runtime", "PASS")) as caller:
            self.assertEqual(runtime_checks()[0]["status"], "PASS")
        self.assertEqual(caller.call_args.args[1][1:], ["-m", "scripts.smoke_runtime"])

    def test_automated_pass_never_becomes_production_go(self):
        report = summarize("build", [record("npm ci", "PASS"), record("ESLint", "PASS")])
        self.assertTrue(report["automated_checks_passed"])
        self.assertEqual(report["production_decision"], "NO_GO")
        self.assertIn("Actual rollback rehearsal", report["not_automated"])

    def test_failed_check_not_counted_as_pass(self):
        report = summarize("source", [record("a", "PASS"), record("b", "FAIL")])
        self.assertEqual((report["passed"], report["failed"], report["blocked"]), (1, 1, 0))
        self.assertFalse(report["automated_checks_passed"])

    def test_backend_suite_does_not_inherit_database_targets(self):
        with patch.dict(
            "acceptance.os.environ",
            {
                "DATABASE_URL": "private",
                "TEST_DATABASE_URL": "private",
                "CONFIRM_DISPOSABLE_TEST_DATABASE": "YES",
            },
        ):
            with patch("acceptance.run", return_value=record("mock", "PASS")) as caller:
                backend_checks()
        self.assertEqual(caller.call_count, 4)
        for call in caller.call_args_list:
            for key in ("DATABASE_URL", "TEST_DATABASE_URL", "CONFIRM_DISPOSABLE_TEST_DATABASE"):
                self.assertNotIn(key, call.kwargs["env"])
        self.assertIn("not integration", caller.call_args_list[0].args[1])

    def test_integration_guard_rejects_unsafe_or_unconfirmed_targets(self):
        for url in (
            "postgresql://localhost/production",
            "sqlite:///test",
            "postgresql://localhost/test?dbname=prod",
            "postgresql://localhost/test%2Fprod",
            "",
        ):
            self.assertFalse(
                integration_target(
                    {"TEST_DATABASE_URL": url, "CONFIRM_DISPOSABLE_TEST_DATABASE": "YES"}
                )
            )
        self.assertFalse(
            integration_target({"TEST_DATABASE_URL": "postgresql://localhost/test_db"})
        )
        self.assertTrue(
            integration_target(
                {
                    "TEST_DATABASE_URL": "postgresql+psycopg://localhost/test_db",
                    "CONFIRM_DISPOSABLE_TEST_DATABASE": "YES",
                }
            )
        )

    def test_integration_is_blocked_without_confirmation(self):
        with patch.dict("acceptance.os.environ", {}, clear=True), patch("acceptance.run") as caller:
            checks = integration_checks()
        caller.assert_not_called()
        self.assertEqual(checks[0]["status"], "BLOCKED")

    def test_integration_uses_only_confirmed_test_target(self):
        url = "postgresql+psycopg://localhost/test_db"
        with (
            patch.dict(
                "acceptance.os.environ",
                {
                    "TEST_DATABASE_URL": url,
                    "DATABASE_URL": "production",
                    "CONFIRM_DISPOSABLE_TEST_DATABASE": "YES",
                },
                clear=True,
            ),
            patch("acceptance.run", return_value=record("mock", "PASS")) as caller,
        ):
            integration_checks()
        self.assertEqual(caller.call_args.kwargs["env"]["DATABASE_URL"], url)
        self.assertIn("integration", caller.call_args.args[1])

    def test_integration_execution_requires_non_skipped_tests(self):
        with tempfile.TemporaryDirectory() as root:
            report = Path(root) / "pytest.xml"
            self.assertEqual(integration_execution_result(report)["status"], "FAIL")
            for count, skipped, failures, expected in (
                (16, 0, 0, "PASS"),
                (16, 16, 0, "BLOCKED"),
                (16, 1, 0, "BLOCKED"),
                (0, 0, 0, "BLOCKED"),
                (16, 0, 1, "FAIL"),
            ):
                report.write_text(
                    f'<testsuites><testsuite tests="{count}" skipped="{skipped}" '
                    f'errors="0" failures="{failures}" /></testsuites>'
                )
                self.assertEqual(integration_execution_result(report)["status"], expected)

    def test_integration_zero_exit_without_report_cannot_pass(self):
        url = "postgresql+psycopg://localhost/test_db"
        with (
            patch.dict(
                "acceptance.os.environ",
                {"TEST_DATABASE_URL": url, "CONFIRM_DISPOSABLE_TEST_DATABASE": "YES"},
                clear=True,
            ),
            patch("acceptance.run", return_value=record("mock", "PASS")),
        ):
            self.assertEqual(integration_checks()[0]["status"], "FAIL")

    def test_command_not_found_is_blocked(self):
        with patch("acceptance.shutil.which", return_value=None):
            result = run("missing", ["no-such-command"])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertNotIn("stdout", result)


if __name__ == "__main__":
    unittest.main()
