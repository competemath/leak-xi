# Leak XI — Tengai + Lean Core retrieval for the Architect stack (@ v4.37.1).
#
# Upgraded from Mathlib v4.32.0 (4+ GB RAM, 3-5 min cold index load, 220 MB LFS
# Chroma blob) onto `competemath/tengai` @ `leanprover/lean4:v4.37.1`:
#   * Exact elaborated-environment daemon (`TengaiLoogle.lean` compiled as
#     `loogle -i --json`), booting in < 0.5s with < 150 MB RAM while preserving
#     falsifiable negative answers for absent declarations.
#   * Build-time semantic Chroma/MiniLM index (`build_moogle.py`) built directly
#     from the resolved `Tengai` cones (including Tawatur 3/3 Gold Pillar badges
#     and `Tengai.Negative` sharpness counterexamples) + Lean Core (`Init`/`Std`)
#     in ~12 seconds — zero stale LFS blobs, zero library drift with Leak XII/XIV.

FROM ubuntu:24.04

RUN useradd -m -u 1000 user

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl git build-essential python3 python3-pip python3-venv ca-certificates && \
    rm -rf /var/lib/apt/lists/*

USER user
ENV HOME=/home/user
ENV PATH="${HOME}/.local/bin:${HOME}/.elan/bin:${PATH}"

ARG TOOLCHAIN=leanprover/lean4:v4.37.1

RUN curl -fsSL https://elan.lean-lang.org/elan-init.sh | sh -s -- -y --default-toolchain ${TOOLCHAIN}
RUN curl -LsSf https://astral.sh/uv/install.sh | sh

# --- Lean side: Tengai + native elaborated-environment loogle daemon ---------
COPY --chown=user indexer/ ${HOME}/indexer/
WORKDIR ${HOME}/indexer
RUN grep -q "^${TOOLCHAIN}$" lean-toolchain \
      || { echo "FATAL: toolchain not pinned to ${TOOLCHAIN}"; cat lean-toolchain; exit 1; }
RUN lake update && lake build && test -x .lake/build/bin/loogle

# --- Python side: FastMCP server + build-time Tengai semantic index ----------
WORKDIR ${HOME}/app

RUN uv python install 3.11
RUN uv venv --python 3.11 ${HOME}/app/.venv
ENV PATH="${HOME}/app/.venv/bin:${PATH}"

# CPU-only PyTorch wheel first so sentence-transformers never pulls 2.5 GB CUDA runtime
RUN uv pip install --index-url https://download.pytorch.org/whl/cpu torch
RUN uv pip install fastmcp nest_asyncio "uvicorn[standard]" chromadb sentence-transformers

ENV HF_HOME=/home/user/app/.hfcache
ENV SENTENCE_TRANSFORMERS_HOME=/home/user/app/.hfcache

RUN python3 -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')"

COPY --chown=user build_moogle.py ${HOME}/app/build_moogle.py
RUN python3 ${HOME}/app/build_moogle.py ${HOME}/indexer/.lake/packages ${HOME}/app/chroma_db

COPY --chown=user . ${HOME}/app

ENV HF_HUB_OFFLINE=1
ENV TRANSFORMERS_OFFLINE=1

ENV LOOGLE_DIR=${HOME}/indexer
ENV CHROMA_DIR=${HOME}/app/chroma_db
ENV LEAN_TOOLCHAIN=v4.37.1

EXPOSE 7860
CMD ["python3", "server.py"]
