"""
Lightweight knowledge retrieval for Pulse AI.

This module replaces the original ChromaDB + Sentence Transformers runtime
pipeline. It keeps the same query() interface used by agent/tools.py, but
indexes Markdown knowledge files in memory using a compact BM25-style lexical
ranker with crypto-aware query expansion.

Why:
- Vercel's Python function bundle limit made the original local embedding stack
  impractical because sentence-transformers pulls in PyTorch/Transformers.
- The knowledge corpus is small enough that an in-memory index is fast.
- No generated vector database is required; Markdown files are the source of truth.

The original vector-RAG design is documented in README.md for architectural history.
"""

from __future__ import annotations

import math
import os
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

KNOWLEDGE_DIR = Path(__file__).resolve().parent / "knowledge"

# Domain-aware expansion improves lexical retrieval for common crypto synonyms.
SYNONYMS = {
    "btc": ["bitcoin"],
    "eth": ["ethereum"],
    "defi": ["decentralized finance", "lending", "liquidity"],
    "dex": ["decentralized exchange", "amm", "liquidity"],
    "cex": ["centralized exchange"],
    "nft": ["non fungible token", "digital collectible"],
    "pow": ["proof of work", "mining"],
    "pos": ["proof of stake", "staking", "validator"],
    "l2": ["layer 2", "rollup", "scaling"],
    "tvl": ["total value locked", "defi"],
    "mcap": ["market cap", "market capitalization"],
    "stablecoin": ["stablecoins", "peg", "usdt", "usdc"],
    "volatility": ["risk", "price swings", "standard deviation"],
    "tokenomics": ["supply", "emissions", "vesting", "token"],
    "bull": ["bull market", "market cycle"],
    "bear": ["bear market", "market cycle"],
    "wallet": ["private key", "seed phrase", "custody"],
    "gas": ["transaction fee", "ethereum fee"],
}

TOKEN_RE = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")

def _tokens(text: str) -> list[str]:
    return TOKEN_RE.findall(text.lower())

def _expand_query(query: str) -> str:
    lower = query.lower()
    additions = []
    query_tokens = set(_tokens(lower))
    for key, values in SYNONYMS.items():
        if key in query_tokens or key in lower:
            additions.extend(values)
    return query + " " + " ".join(additions)

def chunk_text(text: str, chunk_size: int = 1100) -> list[str]:
    """Split Markdown on headings/paragraphs while keeping chunks readable."""
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
    chunks, current = [], []
    length = 0
    for block in blocks:
        if current and length + len(block) > chunk_size:
            chunks.append("\n\n".join(current))
            current, length = [], 0
        current.append(block)
        length += len(block) + 2
    if current:
        chunks.append("\n\n".join(current))
    return chunks

@lru_cache(maxsize=1)
def _index():
    docs = []
    for path in sorted(KNOWLEDGE_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        for i, chunk in enumerate(chunk_text(text)):
            toks = _tokens(chunk)
            if toks:
                docs.append({
                    "text": chunk,
                    "source": path.stem,
                    "filename": path.name,
                    "tokens": toks,
                    "tf": Counter(toks),
                    "length": len(toks),
                    "chunk": i,
                })

    if not docs:
        return [], {}, 0.0

    df = Counter()
    for doc in docs:
        df.update(set(doc["tokens"]))
    avgdl = sum(d["length"] for d in docs) / len(docs)
    return docs, df, avgdl

def query(question: str, n_results: int = 4) -> list[dict]:
    """Return the best matching knowledge chunks using BM25-style ranking."""
    docs, df, avgdl = _index()
    if not docs:
        return []

    q_tokens = _tokens(_expand_query(question))
    if not q_tokens:
        return []

    N = len(docs)
    k1, b = 1.5, 0.75
    scored = []

    for doc in docs:
        score = 0.0
        for term in q_tokens:
            freq = doc["tf"].get(term, 0)
            if not freq:
                continue
            term_df = df.get(term, 0)
            idf = math.log(1 + (N - term_df + 0.5) / (term_df + 0.5))
            denom = freq + k1 * (1 - b + b * doc["length"] / max(avgdl, 1))
            score += idf * (freq * (k1 + 1) / denom)

        # Small phrase bonus for exact multiword matches.
        q_lower = question.lower().strip()
        if len(q_lower) > 3 and q_lower in doc["text"].lower():
            score += 5.0

        if score > 0:
            scored.append((score, doc))

    scored.sort(key=lambda x: x[0], reverse=True)
    hits = []
    for score, doc in scored[:n_results]:
        hits.append({
            "text": doc["text"],
            "source": doc["source"],
            "score": round(score, 4),
        })
    return hits

def collection_count() -> int:
    return len(_index()[0])

def reset_collection():
    """Compatibility helper: clear the in-memory cached index."""
    _index.cache_clear()

def ingest_document(*args, **kwargs):
    raise RuntimeError(
        "No build step is required. Add/edit Markdown files in agent/knowledge; "
        "the lightweight index is built automatically at runtime."
    )
