<p align="center"><img src="logo.png" alt="Leak" width="180"></p>

---
title: Leak XI
emoji: 🔍
colorFrom: indigo
colorTo: blue
sdk: docker
pinned: false
short_description: Tengai + Lean Core retrieval (loogle + moogle + noun search) @ v4.37.1
---

# Leak XI — Tengai + Lean Core Retrieval @ v4.37.1

Retrieval service for the Goedel-Architect stack, repurposed from Mathlib `v4.32.0`
onto **[Tengai](https://github.com/competemath/tengai)** (`leanprover/lean4:v4.37.1`)
to match **Leak XII** (`lean_compile`) and **Leak XIV** (`verify_full_script`).

## Tools

| Tool | Question it answers | Can it say "no"? |
|---|---|---|
| `loogle_search` | Exact name / Noun / conclusion search over elaborated `Tengai + Init + Std` | **Yes** — zero hits is proof of absence |
| `moogle_search` | Semantic concept search across all 7 mature `Tengai` cones + `Tengai.Negative` + Lean Core | No — returns ranked semantic suggestions |
| `tengai_noun_search` | Noun-first briefing: positive facts **and** `Tengai.Negative` sharpness counterexamples | **Yes** — verifies the Noun exists |

## Why `Tengai` @ `v4.37.1`

- **Sub-second warm boot (`< 0.5s`, `< 150 MB` RAM)** vs Mathlib Loogle's 3–5 minute cold load and 4+ GB RAM.
- **Zero 220 MB Git LFS drift**: `build_moogle.py` embeds all `Tengai` cones (including Tawatur `3/3` Gold Pillar badges and `Tengai.Negative` counterexamples) + Lean Core at Docker build time in ~12 seconds.
- **First-class Negative Math**: surfaces `Tengai.Negative` counterexamples directly alongside positive domain theorems so proving agents never chase false subgoals.
