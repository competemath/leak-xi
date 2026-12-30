"""Switchable Tengai Mode & Tengoku slice router for Leak XI (stdlib only)."""

from __future__ import annotations

import json
import os
import re

MOD_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_']*(\.[A-Za-z_][A-Za-z0-9_']*)*$")

TENGAI_MODE_MAP: dict[str, str] = {
    "": "Tengai",
    "full": "Tengai",
    "all": "Tengai",
    "omnibus": "Tengai",
    "surgical-robotics": "Tengai.Modes.SurgicalRobotics",
    "robotics": "Tengai.Modes.SurgicalRobotics",
    "surgical": "Tengai.Modes.SurgicalRobotics",
    "physics": "Tengai.Modes.Physics",
    "control-optimization": "Tengai.Modes.ControlOptimization",
    "control": "Tengai.Modes.ControlOptimization",
    "optimization": "Tengai.Modes.ControlOptimization",
    "kalman": "Tengai.Modes.ControlOptimization",
    "mpc": "Tengai.Modes.ControlOptimization",
    "discrete-algebra": "Tengai.Modes.DiscreteAlgebra",
    "algebra": "Tengai.Modes.DiscreteAlgebra",
    "number-theory": "Tengai.Modes.DiscreteAlgebra",
    "combinatorics": "Tengai.Modes.DiscreteAlgebra",
    "core": "Tengai.Modes.Core",
}

MODE_ROUTE_NOUNS: dict[str, tuple[str, ...]] = {
    "surgical-robotics": (
        "TrocarSafeClearance",
        "rcmShaftPoint",
        "SeparatingPlane",
        "AnatomicalKeepOut",
        "wristManipGram",
        "GimbalLocked",
        "tendonPlus",
        "tendonMinus",
        "NoSlackTendonPair",
        "skewSepProj",
        "TissueStiffness3",
        "ValidTissue3",
        "twiceStrainEnergy3",
        "palpationForce3",
        "Pose3",
        "ValidPose3",
        "trocar",
        "surgical",
        "tendon",
        "palpation",
    ),
    "physics": (
        "verletShadowEnergy",
        "leapfrogStep",
        "harmEnergy",
        "ScaledLorentzParams",
        "Event4",
        "Timelike",
        "Spacelike",
        "Nullcone",
        "minkowskiSq",
        "EMField",
        "poyntingVec",
        "ValidBloch3",
        "blochPurityDeficit",
        "dephaseBloch",
        "ValidUncertainty2",
        "schrodingerDet2",
        "DetailedBalance2",
        "markovFlux2",
        "entropyProdProxy2",
        "symplectic",
        "lorentz",
        "minkowski",
        "poynting",
        "bloch",
        "qubit",
        "schnakenberg",
    ),
    "control-optimization": (
        "DiscreteCBF",
        "DiscreteLyapunov",
        "Hurwitz2",
        "Hurwitz3",
        "PassivePort",
        "bregmanSq",
        "clampInt",
        "FirmlyNonExpansive1D",
        "softThresh",
        "twiceHuber",
        "gdQuadStep",
        "josephCov1D",
        "kalmanInnovVar1D",
        "MPCLyapunovCert",
        "mpcStageSum",
        "SaddlePoint1D",
        "fenchelQuadGap",
        "kalman",
        "joseph",
        "mpc",
        "lyapunov",
        "hurwitz",
        "bregman",
    ),
    "discrete-algebra": (
        "IsPrime",
        "ModEq",
        "Coprime",
        "SumTwoSq",
        "DiffTwoSq",
        "SumFourSq",
        "PellSol",
        "ScaledRotorQ",
        "fib",
        "choose",
        "cubeSum",
        "InvolFixedMod2",
        "prime",
        "pell",
        "fibonacci",
    ),
    "core": ("SecantBound", "cauchy_schwarz", "chebyshev", "rearrangement", "bernoulli"),
}


def resolve_mode_module(mode: str = "full") -> str:
    key = (mode or "full").strip().lower().replace("_", "-")
    if key not in TENGAI_MODE_MAP:
        raise ValueError(f"unknown TENGAI_MODE {mode!r}; valid modes: {sorted(k for k in TENGAI_MODE_MAP if k)}")
    return TENGAI_MODE_MAP[key]


def route_statement_to_mode(query: str, snapshot_dir: str = "") -> dict:
    q_low = (query or "").lower()
    scores: dict[str, int] = {}
    for mkey, nouns in MODE_ROUTE_NOUNS.items():
        sc = sum(3 if n in query else (1 if n.lower() in q_low else 0) for n in nouns)
        if sc > 0:
            scores[mkey] = sc
    spec = [m for m in ("surgical-robotics", "physics") if scores.get(m, 0) >= 3]
    if len(spec) >= 2:
        chosen = "full"
    elif scores:
        chosen = max(scores.items(), key=lambda kv: (kv[1], kv[0] != "core"))[0]
    else:
        chosen = "core"
    mode_mod = resolve_mode_module(chosen)
    slices: list[str] = []
    if snapshot_dir:
        mpath = os.path.join(snapshot_dir, "manifest.json")
        if os.path.isfile(mpath):
            try:
                with open(mpath, encoding="utf-8") as f:
                    manifest = json.load(f)
                for layer in manifest.get("layers", []):
                    mod = layer.get("module", "")
                    if mod and mod != "TengaiData.Foundation" and MOD_NAME_RE.fullmatch(mod):
                        kws = [layer.get("topic") or "", *(layer.get("keywords") or [])]
                        if any(kw and kw.lower() in q_low for kw in kws):
                            slices.append(mod)
            except Exception:
                pass
    imports = [mode_mod, *slices, "TengaiSolver"]
    return {
        "recommended_mode": chosen,
        "mode_module": mode_mod,
        "recommended_slices": slices,
        "scores": scores,
        "header": "".join(f"import {m}\n" for m in imports),
    }
