"""
index.py
========
WHAT THIS FILE DOES
--------------------
This is the FastAPI web server -- the entry point Vercel runs. It defines
every HTTP route (URL) the frontend can call.

WHAT CHANGED FROM THE ORIGINAL PULSE
--------------------------------------
1. The CoinGecko fetching logic moved out to api/coingecko.py (see that
   file's docstring for why). This file now just calls those functions
   and wraps errors as proper HTTP responses.
2. Added ONE new route: POST /api/agent/ask -- this is the new AI agent.
   Unlike /api/insights (which just does a single LLM call), this route
   runs a full agent loop: the LLM can call tools (search notes, check
   live prices, check volatility, check trending coins) across multiple
   turns before giving a final answer. See agent/agent_loop.py for the
   actual loop logic -- this file just exposes it over HTTP.
"""

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from dotenv import load_dotenv
import os
import time

from groq import Groq

from api import coingecko
from agent.agent_loop import run_agent

load_dotenv()

app = FastAPI(title="Pulse AI -- Crypto Dashboard + Research Agent")

GROQ_KEY = os.getenv("GROQ_API_KEY")

MODEL= os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

# --- Insights cache (unchanged from original Pulse) ---
_insights_cache = {"insight": None, "time": 0}
INSIGHTS_TTL = 300


@app.get("/api/coins")
def get_coins():
    try:
        return coingecko.get_coins()
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))


@app.get("/api/coin/{coin_id}")
def get_coin_detail(coin_id: str):
    try:
        return coingecko.get_coin_detail(coin_id)
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))


@app.get("/api/insights")
def get_insights():
    """Original single-shot LLM insight -- one prompt, one response, no tools."""
    now = time.time()
    if _insights_cache["insight"] and now - _insights_cache["time"] < INSIGHTS_TTL:
        return {"insight": _insights_cache["insight"]}

    coins = coingecko.get_coins()
    top = coins[:8]
    summary_lines = [
        f"{c['name']} ({c['symbol']}): ${c['price']:.2f}, {c['change_24h']:.2f}% (24h)"
        for c in top
    ]

    client = Groq(api_key=GROQ_KEY)
    prompt = (
        "You are a crypto market analyst. Based on this 24h data, write a punchy 3-4 sentence "
        "market summary highlighting the biggest movers and overall sentiment. Be concise, no fluff:\n\n"
        + "\n".join(summary_lines)
    )
    response = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
    )
    insight = response.choices[0].message.content
    _insights_cache["insight"] = insight
    _insights_cache["time"] = now
    return {"insight": insight}


# ---------------------------------------------------------------------------
# NEW: the agent endpoint
# ---------------------------------------------------------------------------

class AgentRequest(BaseModel):
    question: str


@app.post("/api/agent/ask")
def agent_ask(body: AgentRequest):
    """
    Runs the full RAG + tool-calling agent on a user's question.
    See agent/agent_loop.py for what actually happens here -- this route
    is deliberately thin, it just validates input and forwards it.

    Returns both the final answer AND the step-by-step trace of which
    tools the agent called and why, so the frontend can render a
    "thinking log" panel.
    """
    if not body.question or not body.question.strip():
        raise HTTPException(status_code=400, detail="question must not be empty")

    try:
        result = run_agent(body.question.strip())
        return result
    except Exception as e:
        # Keep the server alive and return a useful error to the frontend.
        # In production, replace print() with structured logging.
        print(f"Agent error: {type(e).__name__}: {e}")
        raise HTTPException(
            status_code=503,
            detail=f"Agent service error: {type(e).__name__}: {e}",
        )


# --- Serve the static frontend last, so /api/* routes above take priority ---
static_dir = os.path.join(os.path.dirname(__file__), "..", "static")
if os.path.isdir(static_dir):
    app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")
