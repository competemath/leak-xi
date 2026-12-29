"""Leak XI — Semantic Moogle index builder for Tengai + Lean Core (v4.37.1).

Runs at Docker build time in ~12 seconds (zero 220 MB LFS blob required):
  1. Indexes ALL `Tengai` declarations (across Arithmetic, Combinatorics, Algebra, Bounds,
     Geometry, Robotics, Physics, and `Tengai.Negative` sharpness counterexamples), enriching
     each theorem with its cone, Tawatur status (`gold_pillar 3/3` / `verified_tawatur 2/3`),
     and docstring or synthesized signature prose.
  2. Indexes all documented Lean Core (`Init` + `Std`) declarations from the active `v4.37.1`
     elan toolchain so core `Nat`/`Int`/`List`/`Array` lemmas remain semantically discoverable.
"""

from __future__ import annotations

import glob
import json
import os
import re
import sys
from pathlib import Path

DECL_RE = re.compile(
    r"(?P<doc>/--(?:[^-]|-(?!/))*?-/\s*)?"
    r"^(?P<mods>(?:@\[[^\]]*\]\s*)*(?:protected\s+|private\s+|noncomputable\s+|scoped\s+)*)"
    r"(?P<kind>theorem|lemma|def|abbrev|instance|structure|inductive|class)\s+"
    r"(?P<name>[A-Za-z_«][A-Za-z0-9_'.«»]*)"
    r"(?P<sig>[\s\S]{0,600}?)(?::=|\bwhere\b|\n\s*\|)",
    re.M,
)

NS_OPEN = re.compile(r"^\s*namespace\s+([A-Za-z_][A-Za-z0-9_'.]*)", re.M)
NS_END = re.compile(r"^\s*end\s*([A-Za-z_][A-Za-z0-9_'.]*)?\s*$", re.M)


def namespace_spans(src: str) -> list[tuple[int, str]]:
    events = []
    for m in NS_OPEN.finditer(src):
        events.append((m.start(), "open", m.group(1)))
    for m in NS_END.finditer(src):
        events.append((m.start(), "end", m.group(1)))
    events.sort()
    stack: list[str] = []
    spans: list[tuple[int, str]] = [(0, "")]
    for pos, kind, nm in events:
        if kind == "open":
            stack.append(nm)
        elif stack and nm and (stack[-1] == nm or ".".join(stack).endswith(nm)):
            stack.pop()
        spans.append((pos, ".".join(stack)))
    return spans


def namespace_at(spans: list[tuple[int, str]], pos: int) -> str:
    lo, hi = 0, len(spans) - 1
    best = ""
    while lo <= hi:
        mid = (lo + hi) // 2
        if spans[mid][0] <= pos:
            best = spans[mid][1]
            lo = mid + 1
        else:
            hi = mid - 1
    return best


def qualify(prefix: str, name: str) -> str:
    if not prefix:
        return name
    if name.startswith(prefix + "."):
        return name
    parts = prefix.split(".")
    while parts and name.startswith(parts[-1] + "."):
        parts.pop()
    return ".".join(parts + [name]) if parts else name


def clean_sig(sig: str) -> str:
    s = re.sub(r"\s+", " ", sig or "").strip()
    return re.sub(r"^:\s*", "", s) if s.startswith(":") and not s.startswith(":=") else s


def load_tawatur_badges(tengai_pkg: Path) -> dict[str, str]:
    """Map full theorem name -> Tawatur badge (`gold_pillar (3/3)` or `verified_tawatur (2/3)`)."""
    badges: dict[str, str] = {}
    data_dir = tengai_pkg / "data"
    taw_dir = tengai_pkg / "tawatur"
    if not data_dir.is_dir():
        return badges
    for f in sorted(data_dir.glob("*.json")):
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        sid = rec.get("id", "")
        name = rec.get("name", "")
        routes = sorted((taw_dir / sid).glob("route-*.lean")) if (taw_dir / sid).is_dir() else []
        total = 1 + len(routes)
        if total >= 3:
            badges[name] = "gold_pillar (3/3 independent proofs)"
        elif total == 2:
            badges[name] = "verified_tawatur (2/3 independent proofs)"
    return badges


def iter_decls(roots: list[tuple[str, str, bool]], badges: dict[str, str]):
    """roots = [(base_dir, subdir, include_undocumented)]."""
    for base, sub, include_undoc in roots:
        top = os.path.join(base, sub)
        if not os.path.isdir(top):
            print(f"  ! missing source root, skipping: {top}", flush=True)
            continue
        n = 0
        for dirpath, _dirs, files in os.walk(top):
            for f in sorted(files):
                if not f.endswith(".lean"):
                    continue
                path = os.path.join(dirpath, f)
                module = os.path.relpath(path, base)[:-5].replace(os.sep, ".")
                try:
                    src = Path(path).read_text(encoding="utf-8")
                except OSError:
                    continue
                spans = namespace_spans(src)
                for m in DECL_RE.finditer(src):
                    if "private" in (m.group("mods") or ""):
                        continue
                    raw_name = m.group("name")
                    if raw_name.startswith("_"):
                        continue
                    qname = qualify(namespace_at(spans, m.start("name")), raw_name)
                    sig = clean_sig(m.group("sig"))[:600]
                    raw_doc = (m.group("doc") or "").strip()
                    doc = re.sub(r"^/--\s*|\s*-/$", "", raw_doc)
                    doc = re.sub(r"\s+", " ", doc).strip()[:600]
                    if not doc and not include_undoc:
                        continue
                    if not doc:
                        human = raw_name.replace("_", " ")
                        doc = f"[{module}] {m.group('kind')} {human} : {sig}"
                    badge = badges.get(qname, "")
                    if module.startswith("Tengai.Negative"):
                        doc = f"[SHARPNESS / COUNTEREXAMPLE] {doc}"
                    elif badge:
                        doc = f"[{badge}] {doc}"
                    yield {
                        "name": qname,
                        "kind": m.group("kind"),
                        "signature": sig,
                        "docstring": doc[:650],
                        "module": module,
                        "tawatur": badge,
                    }
                    n += 1
        print(f"  {sub}: {n} declarations indexed", flush=True)


def source_roots(packages_dir: str) -> tuple[list[tuple[str, str, bool]], dict[str, str]]:
    tengai_dir = Path(packages_dir) / "Tengai"
    if not tengai_dir.is_dir() and (Path(packages_dir) / "tengai").is_dir():
        tengai_dir = Path(packages_dir) / "tengai"
    badges = load_tawatur_badges(tengai_dir) if tengai_dir.is_dir() else {}
    roots: list[tuple[str, str, bool]] = [(str(tengai_dir), "Tengai", True)]
    cores = (
        [os.environ["LEAN_CORE_SRC"]]
        if os.environ.get("LEAN_CORE_SRC")
        else sorted(glob.glob(os.path.expanduser("~/.elan/toolchains/*v4.37*/src/lean")))
        or sorted(glob.glob(os.path.expanduser("~/.elan/toolchains/*/src/lean")))
    )
    for core in cores[:1]:
        roots.append((core, "Init", False))
        roots.append((core, "Std", False))
    return roots, badges


def extract_corpus(packages_dir: str) -> list[dict]:
    roots, badges = source_roots(packages_dir)
    seen: set[str] = set()
    uniq: list[dict] = []
    for d in iter_decls(roots, badges):
        if d["name"] in seen:
            continue
        seen.add(d["name"])
        uniq.append(d)
    return uniq


def main() -> None:
    packages_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/indexer/.lake/packages")
    out_dir = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(__file__), "chroma_db")
    model_name = os.environ.get("MOOGLE_MODEL", "all-MiniLM-L6-v2")

    import chromadb
    from sentence_transformers import SentenceTransformer

    print(f"Extracting Tengai + Lean Core declarations from {packages_dir} …", flush=True)
    uniq = extract_corpus(packages_dir)
    print(f"{len(uniq)} unique declarations to embed.", flush=True)
    if not uniq:
        raise SystemExit("refusing to build an empty moogle index — check source roots")

    os.makedirs(out_dir, exist_ok=True)
    client = chromadb.PersistentClient(path=out_dir)
    try:
        client.delete_collection("moogle")
    except Exception:
        pass
    coll = client.create_collection(name="moogle")

    model = SentenceTransformer(model_name)
    batch_size = 512
    for i in range(0, len(uniq), batch_size):
        chunk = uniq[i : i + batch_size]
        texts = [
            f"{d['name'].replace('.', ' ').replace('_', ' ')}. {d['signature']}. {d['docstring']}"
            for d in chunk
        ]
        coll.add(
            ids=[f"{i + j}" for j in range(len(chunk))],
            embeddings=model.encode(texts, batch_size=64, show_progress_bar=False).tolist(),
            documents=[d["docstring"] for d in chunk],
            metadatas=[
                {
                    "name": d["name"],
                    "kind": d["kind"],
                    "signature": d["signature"],
                    "module": d["module"],
                    "tawatur": d.get("tawatur", ""),
                }
                for d in chunk
            ],
        )
        print(f"  embedded {min(i + batch_size, len(uniq))}/{len(uniq)}", flush=True)

    print(f"Tengai moogle index built at {out_dir} ({coll.count()} entries)", flush=True)


if __name__ == "__main__":
    main()
