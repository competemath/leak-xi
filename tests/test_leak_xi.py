"""Unit tests for Leak XI (Tengai v4.37.1 Loogle/Moogle indexer & Ring-2 layer config)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import build_moogle as bm  # noqa: E402
import mode_router as mr  # noqa: E402


class LeakXITests(unittest.TestCase):
    def test_mode_router_and_allowlist(self):
        self.assertEqual(mr.resolve_mode_module("surgical-robotics"), "Tengai.Modes.SurgicalRobotics")
        self.assertEqual(mr.resolve_mode_module("physics"), "Tengai.Modes.Physics")
        self.assertEqual(mr.resolve_mode_module("control"), "Tengai.Modes.ControlOptimization")
        self.assertEqual(mr.resolve_mode_module("full"), "Tengai")
        with self.assertRaises(ValueError):
            mr.resolve_mode_module("bad-mode; rm -rf /")
        routed = mr.route_statement_to_mode("TrocarSafeClearance and skewSepProj")
        self.assertEqual(routed["recommended_mode"], "surgical-robotics")
        self.assertEqual(routed["mode_module"], "Tengai.Modes.SurgicalRobotics")
    def test_toolchain_and_lakefile_target_tengai_v437(self):
        tc = (ROOT / "indexer" / "lean-toolchain").read_text(encoding="utf-8").strip()
        self.assertEqual(tc, "leanprover/lean4:v4.37.1")
        lf = (ROOT / "indexer" / "lakefile.toml").read_text(encoding="utf-8")
        self.assertIn("https://github.com/competemath/tengai", lf)
        loogle_src = (ROOT / "indexer" / "TengaiLoogle.lean").read_text(encoding="utf-8")
        self.assertIn("TENGAI_EXTRA_IMPORTS", loogle_src)

    def test_build_moogle_extracts_tengai_declarations_and_gold_pillar_badges(self):
        with tempfile.TemporaryDirectory() as td:
            pkg = Path(td)
            (pkg / "data").mkdir()
            (pkg / "tawatur" / "eq.0h1v.s7.a1b2c3d4e505").mkdir(parents=True)
            (pkg / "data" / "eq.0h1v.s7.a1b2c3d4e505.json").write_text(
                '{"id":"eq.0h1v.s7.a1b2c3d4e505","name":"Tengai.Robotics.demo_pillar"}\n',
                encoding="utf-8",
            )
            (pkg / "tawatur" / "eq.0h1v.s7.a1b2c3d4e505" / "route-1.lean").write_text("-- r1\n", encoding="utf-8")
            (pkg / "tawatur" / "eq.0h1v.s7.a1b2c3d4e505" / "route-2.lean").write_text("-- r2\n", encoding="utf-8")
            (pkg / "Tengai" / "Robotics").mkdir(parents=True)
            (pkg / "Tengai" / "Robotics" / "Demo.lean").write_text(
                "namespace Tengai.Robotics\n/-- Trocar safety pillar. -/\ntheorem demo_pillar (x : Int) : x = x := rfl\nend Tengai.Robotics\n",
                encoding="utf-8",
            )
            badges = bm.load_tawatur_badges(pkg)
            self.assertIn("gold_pillar", badges["Tengai.Robotics.demo_pillar"])
            decls = list(bm.iter_decls([(str(pkg), "Tengai", True)], badges))
            self.assertEqual(len(decls), 1)
            self.assertEqual(decls[0]["name"], "Tengai.Robotics.demo_pillar")
            self.assertIn("gold_pillar", decls[0]["docstring"])


if __name__ == "__main__":
    unittest.main()
