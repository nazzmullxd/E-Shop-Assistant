"""Cleanup preserves source/private state and cannot archive inside the project."""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clean_workspace import archive_generated, generated_paths


class CleanupTests(unittest.TestCase):
    def test_only_generated_paths_are_selected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            for relative in (
                "backend/__pycache__/old.pyc",
                "web/.next/server.js",
                "web/tsconfig.tsbuildinfo",
                "reports/result.json",
                "backend/app/main.py",
                "web/public/_compat/bridge.html",
                "web/public/legacy-route-bridge.mjs",
                ".env.local",
                ".vercel/project.json",
                "node_modules/vendor/.cache/keep",
                "web/node_modules/.cache/build",
                "backend/media-store/private.png",
            ):
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("preserve", encoding="utf-8")
            self.assertEqual(
                {path.relative_to(root).as_posix() for path in generated_paths(root)},
                {
                    "backend/__pycache__",
                    "web/.next",
                    "web/tsconfig.tsbuildinfo",
                    "reports",
                    "web/node_modules/.cache",
                },
            )

    def test_archive_preserves_bytes_and_hashes_and_removes_empty_old_packages(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve() / "project"
            cache = root / "backend/retired/__pycache__/old.pyc"
            cache.parent.mkdir(parents=True)
            cache.write_bytes(b"original artifact")
            destination = Path(directory).resolve() / "archive"
            result = archive_generated(root, destination)
            self.assertEqual(result["files"], 1)
            self.assertEqual(
                (destination / cache.relative_to(root)).read_bytes(),
                b"original artifact",
            )
            self.assertFalse((root / "backend/retired").exists())
            manifest = json.loads((destination / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["status"], "complete")
            self.assertEqual(
                manifest["files"][0]["sha256"],
                hashlib.sha256(b"original artifact").hexdigest(),
            )

    def test_archive_cannot_be_inside_or_contain_the_project(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve() / "project"
            root.mkdir()
            for target in (root, root / "archive", root.parent):
                with self.assertRaises(ValueError):
                    archive_generated(root, target)

    def test_existing_archive_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            root, destination = (
                Path(directory).resolve() / "project",
                Path(directory).resolve() / "archive",
            )
            root.mkdir()
            destination.mkdir()
            with self.assertRaises(FileExistsError):
                archive_generated(root, destination)


if __name__ == "__main__":
    unittest.main()
