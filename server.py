"""Leak XI — Tengai + Lean Core retrieval for the Architect stack (@ v4.37.1).

Repurposed from Mathlib v4.32.0 onto `competemath/tengai` (`leanprover/lean4:v4.37.1`),
matching Leak XII (`lean_compile`) and Leak XIV (`verify_full_script`):

  1. `loogle_search`: exact, falsifiable search over the live elaborated
     `Tengai + Init + Std` kernel environment (`TengaiLoogle`). Zero hits for a
     name is definitive proof that the declaration does not exist.
  2. `moogle_search`: fuzzy semantic concept discovery across all 7 mature
     `Tengai` cones (Arithmetic, Combinatorics, Algebra, Bounds, Geometry,
     Robotics, Physics), `Tengai.Negative` sharpness counterexamples, and Lean
     Core (`Init`/`Std`), annotated with Tawatur 3/3 Gold Pillar status.
  3. `tengai_noun_search`: Noun-first discovery returning both positive
     `Tengai` theorems and `Tengai.Negative` counterexample/sharpness bounds
     for any domain Noun (e.g. `TrocarSafeClearance`, `DiscreteCBF`,
     `verletShadowEnergy`, `ScaledLorentzParams`, `SumTwoSq`).
"""

import asyncio
import json
import logging
import os
import re
import subprocess

import nest_asyncio
import uvicorn
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.middleware.cors import CORSMiddleware

nest_asyncio.apply()

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("leak-xi")

HOME = os.environ.get("HOME", "/home/user")
LOOGLE_DIR = os.environ.get("LOOGLE_DIR", os.path.join(HOME, "indexer"))
CHROMA_DIR = os.environ.get("CHROMA_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "chroma_db"))
from mode_router import MOD_NAME_RE, resolve_mode_module, route_statement_to_mode

TOOLCHAIN = os.environ.get("LEAN_TOOLCHAIN", "v4.37.1")
TENGAI_MODE = os.environ.get("TENGAI_MODE", "full").strip()
TENGAI_SNAPSHOT_DIR = os.environ.get("TENGAI_SNAPSHOT_DIR", "").strip()
TENGAI_EXTRA_IMPORTS = os.environ.get("TENGAI_EXTRA_IMPORTS", "").strip()


def sanitize_extra_imports(raw_csv: str) -> list[str]:
    out: list[str] = []
    for part in raw_csv.split(","):
        m = part.strip()
        if not m:
            continue
        if not MOD_NAME_RE.fullmatch(m):
            raise ValueError(f"invalid Lean module name in TENGAI_EXTRA_IMPORTS: {m!r}")
        if m not in out:
            out.append(m)
    return out


def build_loogle_subprocess_env(loogle_dir: str = LOOGLE_DIR, snapshot_dir: str = TENGAI_SNAPSHOT_DIR) -> dict[str, str]:
    env = dict(os.environ)
    env["TENGAI_MODE_MODULE"] = resolve_mode_module(env.get("TENGAI_MODE", TENGAI_MODE))
    clean_extra = sanitize_extra_imports(env.get("TENGAI_EXTRA_IMPORTS", ""))
    if clean_extra:
        env["TENGAI_EXTRA_IMPORTS"] = ",".join(clean_extra)
    if snapshot_dir:
        base_lp = subprocess.run(
            ["lake", "env", "printenv", "LEAN_PATH"],
            cwd=loogle_dir,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        env["LEAN_PATH"] = f"{snapshot_dir}:{base_lp}" if base_lp else snapshot_dir
    return env

QUERY_TIMEOUT = 20.0
INDEX_LOAD_TIMEOUT = 60.0

mcp = FastMCP(
    "Leak-XI",
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=False,
    ),
)


class LoogleDaemon:
    def __init__(self):
        self.process: asyncio.subprocess.Process | None = None
        self.lock = asyncio.Lock()
        self.is_ready = False
        self.last_error = ""
        self._pending_abandoned = 0

    async def boot(self):
        if self.process and self.process.returncode is None:
            return
        logger.info("🚨 [LOOGLE] starting Tengai `loogle -i --json` (< 1s boot)…")
        self.is_ready = False
        sub_env = build_loogle_subprocess_env()
        loogle_cmd = ["./.lake/build/bin/loogle", "-i", "--json"] if TENGAI_SNAPSHOT_DIR else ["lake", "env", "./.lake/build/bin/loogle", "-i", "--json"]
        self.process = await asyncio.create_subprocess_exec(
            *loogle_cmd,
            cwd=LOOGLE_DIR,
            env=sub_env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        asyncio.create_task(self._log_stderr(self.process))

    async def _log_stderr(self, proc):
        if not proc or not proc.stderr:
            return
        while True:
            try:
                line = await proc.stderr.readline()
                if not line:
                    break
                logger.info(f"[LOOGLE-STDERR] {line.decode('utf-8', 'replace').rstrip()}")
            except Exception:
                break

    async def _drain(self):
        if not self.process or not self.process.stdout:
            return
        while True:
            try:
                line = await asyncio.wait_for(self.process.stdout.readline(), timeout=0.05)
                if not line:
                    break
            except asyncio.TimeoutError:
                break

    async def _read_result(self, timeout: float) -> dict:
        loop = asyncio.get_event_loop()
        deadline = loop.time() + timeout
        pending = ""
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                raise asyncio.TimeoutError()
            line = await asyncio.wait_for(self.process.stdout.readline(), timeout=remaining)
            if not line:
                raise EOFError("loogle closed stdout")
            s = line.decode("utf-8", "replace").strip()
            if not s:
                continue
            candidate = (pending + s) if pending else s
            try:
                obj = json.loads(candidate)
                pending = ""
            except json.JSONDecodeError:
                if candidate.lstrip()[:1] in ("{", "["):
                    pending = candidate
                else:
                    pending = ""
                continue
            if isinstance(obj, dict) and ("hits" in obj or "error" in obj):
                if self._pending_abandoned > 0:
                    self._pending_abandoned -= 1
                    continue
                return obj

    async def _ensure_ready(self):
        if self.is_ready and self.process and self.process.returncode is None:
            return
        await self.boot()
        await self._drain()
        self.process.stdin.write(b"Tengai.Arithmetic.exists_prime_gt\n")
        await self.process.stdin.drain()
        await self._read_result(INDEX_LOAD_TIMEOUT)
        self.is_ready = True
        self.last_error = ""
        logger.info("✅ [LOOGLE] Tengai + Lean Core index resident.")

    async def warmup(self):
        async with self.lock:
            try:
                await self._ensure_ready()
            except Exception as e:
                self.last_error = str(e)
                logger.error(f"⚠️ [LOOGLE] warmup failed: {e}")

    def _reset(self):
        self.is_ready = False
        self._pending_abandoned = 0
        try:
            if self.process:
                self.process.kill()
        except Exception:
            pass

    @staticmethod
    def _reject_reason(query: str) -> str | None:
        q = query.strip()
        if re.fullmatch(r"[+-]?\d+", q):
            return (
                "Bare numbers aren't searchable — pass a constant/Noun (e.g. `TrocarSafeClearance`, "
                '`DiscreteCBF`, `Nat.gcd`), a quoted substring (`"trocar"`), or a conclusion (`|- Timelike _`).'
            )
        return None

    async def search(self, query: str, timeout: float = QUERY_TIMEOUT) -> dict:
        if not query or not query.strip():
            return {"error": 'Empty query. Pass a constant/Noun, a quoted substring ("lagrange"), or `|- Head _`.'}
        reject = self._reject_reason(query)
        if reject:
            return {"error": reject}
        async with self.lock:
            try:
                await self._ensure_ready()
            except Exception as e:
                self.last_error = str(e)
                self._reset()
                return {"error": f"loogle backend failed to start: {e}"}

            if self._pending_abandoned == 0:
                await self._drain()
            try:
                self.process.stdin.write((query + "\n").encode("utf-8"))
                await self.process.stdin.drain()
                return await self._read_result(timeout)
            except asyncio.TimeoutError:
                self._pending_abandoned += 1
                if self._pending_abandoned >= 3:
                    self._reset()
                return {"error": "Query timed out. Anchor it with a Tengai Noun or Lean Core constant."}
            except EOFError:
                self._reset()
                return {"error": "loogle backend restarted — retry the query."}
            except Exception as e:
                self.last_error = str(e)
                self._reset()
                return {"error": f"loogle I/O error: {e}"}


loogle_engine = LoogleDaemon()


class Moogle:
    def __init__(self):
        self._ready = False
        self._error = ""
        self._model = None
        self._coll = None
        self._lock = asyncio.Lock()

    def _load(self):
        import chromadb
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(os.environ.get("MOOGLE_MODEL", "all-MiniLM-L6-v2"))
        client = chromadb.PersistentClient(path=CHROMA_DIR)
        self._coll = client.get_collection(name="moogle")
        self._ready = True
        logger.info(f"✅ [MOOGLE] Tengai semantic index online ({self._coll.count()} entries).")

    async def ensure(self) -> bool:
        if self._ready:
            return True
        async with self._lock:
            if self._ready:
                return True
            try:
                await asyncio.to_thread(self._load)
            except Exception as e:
                self._error = str(e)
                logger.error(f"⚠️ [MOOGLE] unavailable: {e}")
                return False
        return True

    async def query(self, concept: str, k: int = 10) -> list[dict]:
        if not await self.ensure():
            raise RuntimeError(self._error or "moogle index unavailable")

        def run():
            vec = self._model.encode([concept]).tolist()
            return self._coll.query(
                query_embeddings=vec,
                n_results=max(1, min(k, 30)),
                include=["documents", "metadatas"],
            )

        res = await asyncio.to_thread(run)
        docs = (res.get("documents") or [[]])[0]
        metas = (res.get("metadatas") or [[]])[0]
        return [{"doc": docs[i], **(metas[i] or {})} for i in range(len(docs))]


moogle_engine = Moogle()

NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_'!?]*(?:\.[A-Za-z0-9_'!?]+)*$")
UNKNOWN_NAME_ERR = re.compile(
    r"unknown (?:identifier|constant)\s*(?:([`'\"])(.+?)\1|([A-Za-z_][A-Za-z0-9_'.!?]*))", re.I
)
PARSE_ERR = re.compile(r"expected|unexpected|<input>:\d+:\d+", re.I)

LOOGLE_SYNTAX = (
    "loogle takes LEAN constants/patterns, not prose. Valid shapes:\n"
    "  TrocarSafeClearance              a Tengai Noun or theorem name\n"
    "  Nat.mul_div_assoc                a Lean Core constant\n"
    '  "leapfrog"                       a name/signature substring, in quotes\n'
    "  |- Timelike _                    a conclusion head filter\n"
    '  TrocarSafeClearance, "se3"       several filters, comma-separated (AND)\n'
    "Tip: in Leak XII (`import Tengai` + `import TengaiSolver`), you can also close steps "
    "namelessly with `by tengai` / `by tengai?` without memorizing theorem names!"
)


def is_name_query(q: str) -> bool:
    return bool(NAME_RE.fullmatch(q.strip()))


def _absent(name: str) -> str:
    return (
        f"NO DECLARATION NAMED `{name}` EXISTS in Tengai + Lean Core @ {TOOLCHAIN}.\n"
        f"This is a definitive negative: loogle searches the elaborated kernel environment "
        f"(Tengai + Init + Std), not a fuzzy text index.\n"
        f"Do NOT retry near-variants of this name. Instead:\n"
        f"  1. Query the domain Noun via `tengai_noun_search` (or `by tengai` in Leak XII), or\n"
        f"  2. Call `moogle_search` with the mathematical concept in English."
    )


def render_loogle_error(err: str, query: str) -> str:
    q = query.strip().strip("`'\" ")
    m = UNKNOWN_NAME_ERR.search(err)
    if m:
        name = (m.group(2) or m.group(3) or "").strip()
        if name == q:
            return _absent(name)
        return f"`{name}` does not exist in Tengai + Lean Core @ {TOOLCHAIN}, so the query never ran.\n\n{LOOGLE_SYNTAX}"
    if PARSE_ERR.search(err):
        return f"Query was not valid syntax — nothing was searched.\n{err}\n\n{LOOGLE_SYNTAX}"
    return f"loogle backend error: {err}"


def render_loogle(result: dict, query: str) -> str:
    if not isinstance(result, dict):
        return "loogle backend error: unexpected response."
    if result.get("error"):
        return render_loogle_error(str(result["error"]), query)

    hits = result.get("hits", [])
    if not hits:
        if is_name_query(query):
            return _absent(query.strip())
        return (
            f"NO RESULTS for `{query}` in Tengai + Lean Core @ {TOOLCHAIN}. "
            f"Loosen one filter or call `moogle_search` with the concept in English."
        )

    count = result.get("count", len(hits))
    shown = hits[:15]
    out = [
        f"{count} result(s) in Tengai + Lean Core @ {TOOLCHAIN}"
        + (f" (showing {len(shown)})" if count > len(shown) else "")
        + ":\n"
    ]
    for hit in shown:
        mod = hit.get("module", "")
        tag = " [SHARPNESS COUNTEREXAMPLE]" if mod.startswith("Tengai.Negative") else ""
        line = f"{hit.get('name')} : {hit.get('type')}{tag}"
        doc = hit.get("doc", "")
        out.append(line + (f"\n    [{mod}]" if mod else "") + (f"\n    -- {doc[:220]}" if doc else ""))
    return "\n".join(out)


def render_moogle(rows: list[dict], concept: str) -> str:
    if not rows:
        return f"No semantic matches for '{concept}'."
    out = [
        f"{len(rows)} semantically related declaration(s) for '{concept}' in Tengai + Lean Core @ {TOOLCHAIN}:",
        "(Suggestions ranked by meaning — confirm exact signatures with `loogle_search` or synthesize namelessly via `by tengai`.)\n",
    ]
    for r in rows:
        badge = f" [{r['tawatur']}]" if r.get("tawatur") else ""
        out.append(f"{r.get('kind', 'decl')} {r.get('name')} : {r.get('signature', '')}{badge}".rstrip())
        if r.get("module"):
            out.append(f"    [{r['module']}]")
        if r.get("doc"):
            out.append(f"    -- {r['doc'][:300]}")
    return "\n".join(out)


@mcp.tool()
async def loogle_search(query: str) -> str:
    """
    EXACT, falsifiable search of the Lean 4 `Tengai + Lean Core` environment (@ v4.37.1)
    by declaration name, domain Noun, quoted substring, or conclusion head.

    Zero results for an identifier is definitive proof that the name does NOT exist.

    SYNTAX:
    1. By Noun / constant:   TrocarSafeClearance
    2. By substring:         "leapfrog"
    3. By conclusion head:   |- Timelike _
    4. Comma = AND:          TrocarSafeClearance, "se3"
    """
    logger.info(f"loogle_search: {query!r}")
    return render_loogle(await loogle_engine.search(query), query)


@mcp.tool()
async def moogle_search(concept: str, k: int = 10) -> str:
    """
    SEMANTIC search of `Tengai` (Arithmetic, Combinatorics, Algebra, Bounds/Optimization,
    3D SO(3)/SE(3) Geometry, Surgical Robotics & Control Barriers, Symplectic/Relativistic/EM
    Physics, and `Tengai.Negative` counterexamples) + Lean Core (`Init`/`Std`) by plain English.
    """
    logger.info(f"moogle_search: {concept!r}")
    if not concept or not concept.strip():
        return "Empty concept. Describe the mathematics or physics/robotics domain in English."
    try:
        return render_moogle(await moogle_engine.query(concept, k), concept)
    except Exception as e:
        return (
            f"moogle (semantic search) is unavailable: {e}\n"
            f'Use loogle_search with a quoted substring (e.g. `"trocar"`) or `tengai_noun_search` instead.'
        )


@mcp.tool()
async def tengai_noun_search(noun: str) -> str:
    """
    NOUN-FIRST Tengai discovery: pass a domain Noun (e.g. `TrocarSafeClearance`,
    `DiscreteCBF`, `Hurwitz3`, `PassivePort`, `verletShadowEnergy`, `ScaledLorentzParams`,
    `EMField`, `ScaledSO3`, `bregmanSq`, `SumTwoSq`) to retrieve BOTH its positive
    theorems AND any `Tengai.Negative` sharpness counterexamples that bound false generalizations.
    """
    logger.info(f"tengai_noun_search: {noun!r}")
    q = (noun or "").strip()
    if not q or not is_name_query(q):
        return "Pass a single Tengai Noun identifier (e.g. `TrocarSafeClearance`, `DiscreteCBF`, `Hurwitz3`)."
    res = await loogle_engine.search(q)
    if res.get("error"):
        return render_loogle_error(str(res["error"]), q)
    hits = res.get("hits", [])
    if not hits:
        return _absent(q)
    pos = [h for h in hits if not str(h.get("module", "")).startswith("Tengai.Negative")]
    neg = [h for h in hits if str(h.get("module", "")).startswith("Tengai.Negative")]
    out = [f"Tengai Noun Briefing for `{q}` (@ {TOOLCHAIN}):\n"]
    out.append(f"Positive Theorems & Definitions ({len(pos)}):")
    for h in pos[:15]:
        out.append(f"  + {h.get('name')} : {h.get('type')}  [{h.get('module')}]")
    out.append(f"\nSharpness / Domain Counterexamples ({len(neg)}):")
    if neg:
        for h in neg[:8]:
            doc = f"\n      -- {h['doc'][:200]}" if h.get("doc") else ""
            out.append(f"  ! {h.get('name')} : {h.get('type')}{doc}")
    else:
        out.append("  (none registered on this Noun)")
    return "\n".join(out)


@mcp.tool()
async def tengai_route_mode(statement_or_goal: str) -> str:
    """
    SUB-2MS ZERO-LLM TENGAI MODE & TENGOKU SLICE ROUTER: pass a Lean 4 theorem statement
    or natural-language problem description to select the leanest, fastest isolated
    `Tengai.Modes.*` specialism (`surgical-robotics`, `physics`, `control-optimization`,
    `discrete-algebra`, `core`, or `full`) plus any matching mounted `TengaiData.Topic.*`
    general-mathematics slices.
    """
    return json.dumps(route_statement_to_mode(statement_or_goal), indent=2, sort_keys=True)


async def main_serve():
    logger.info(f"Booting Leak XI (Tengai + Lean Core loogle/moogle) @ {TOOLCHAIN}…")
    asyncio.create_task(loogle_engine.warmup())

    http_app = mcp.sse_app()
    http_app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*", "mcp-protocol-version", "mcp-session-id"],
        expose_headers=["mcp-session-id"],
    )

    logger.info("🌐 Serving Leak XI MCP (SSE) on 0.0.0.0:7860")
    config = uvicorn.Config(
        http_app,
        host="0.0.0.0",
        port=7860,
        proxy_headers=True,
        forwarded_allow_ips="*",
        log_level="info",
    )
    server = uvicorn.Server(config)
    await server.serve()


if __name__ == "__main__":
    asyncio.run(main_serve())
