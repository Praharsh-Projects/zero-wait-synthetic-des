"""Tests for deterministic, compact browser-bundle export."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from export_frontend_bundle import export_bundle
from run_study import run
from verify_package import main as verify_main


class FrontendBundleExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        run()
        verify_main([])

    def test_bundle_is_deterministic_and_traceable(self) -> None:
        with tempfile.TemporaryDirectory() as first_directory, tempfile.TemporaryDirectory() as second_directory:
            first = Path(first_directory)
            second = Path(second_directory)
            export_bundle(first)
            export_bundle(second)
            first_files = sorted(path.relative_to(first).as_posix() for path in first.rglob("*.json"))
            second_files = sorted(path.relative_to(second).as_posix() for path in second.rglob("*.json"))
            self.assertEqual(first_files, second_files)
            for relative in first_files:
                self.assertEqual((first / relative).read_bytes(), (second / relative).read_bytes())

            summary = json.loads((first / "summary.json").read_text())
            self.assertEqual(summary["artifact_label"], "SYNTHETIC_OFFLINE_NOT_CHESSCON")
            self.assertEqual(summary["study"]["completed_runs"], 180)
            self.assertLessEqual((first / "summary.json").stat().st_size, 40 * 1024)
            self.assertLessEqual((first / "runs.json").stat().st_size, 200 * 1024)

            manifest = json.loads((first / "bundle_manifest.json").read_text())
            for entry in manifest["files"]:
                actual = hashlib.sha256((first / entry["path"]).read_bytes()).hexdigest()
                self.assertEqual(actual, entry["sha256"])

    def test_trace_preserves_dwell_denominator(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            export_bundle(output)
            trace = json.loads((output / "traces" / "nominal_seed01.json").read_text())
            for policy in ("R0_REACTIVE", "R1_ZERO_WAIT"):
                moves = trace["policies"][policy]["moves"]
                self.assertEqual(len(moves), 120)
                included = [move["dwell"] for move in moves if move["in_dwell"]]
                self.assertEqual(len(included), 119)
                recomputed = sum(included) / len(included)
                self.assertAlmostEqual(recomputed, trace["policies"][policy]["run"]["inter_cycle_dwell_s_per_move"], places=2)


if __name__ == "__main__":
    unittest.main()
