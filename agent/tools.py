"""
tools.py
========
WHAT A "TOOL" IS, CONCEPTUALLY
---------------------------------
An LLM can only generate text -- it cannot fetch a live price or search
a database by itself. "Tool calling" (also called "function calling") is
a protocol where we tell the model, up front, "here are some functions
you're allowed to ask me to run, and here's what each one does and what
arguments it needs." The model then generates a structured request like
{"name": "get_live_price", "arguments": {"coin_id": "bitcoin"}} instead
of plain text, WE (the Python code) actually execute that function, and
we feed the result back to the model so it can continue reasoning with
real data instead of guessing.

This file has two halves:
  1. TOOL_SCHEMAS -- the JSON descriptions of each tool, in the exact
     format Groq's API expects. This is what we send to the model so it
     knows what's available.
  2. TOOL_FUNCTIONS -- the actual Python functions that run when the
     model asks for a tool by name. The agent loop (agent_loop.py) looks
     up the requested tool name in this dict and calls it.

Keeping the schema and the implementation in the same file makes it much
harder for them to drift out of sync with each other.
"""

import statistics

from agent.vectorstore import query as knowledge_query
from api import coingecko


# ---------------------------------------------------------------------------
# 1. Tool implementations -- plain Python functions, nothing LLM-specific.
#    Each one takes simple arguments and returns a string (tool results
#    get fed back to the model as text, so we format them here).
# ---------------------------------------------------------------------------

def search_knowledge_base(query: str) -> str:
    """
    THE KNOWLEDGE RETRIEVAL TOOL. Searches the local crypto knowledge
    corpus with a lightweight BM25-style ranker for the chunks most
    relevant to `query`, and returns them as grounded context. This is what makes the agent's explanations
    grounded in specific written material instead of the model's own
    (sometimes fuzzy) training knowledge.
    """
    hits = knowledge_query(query, n_results=4)
    if not hits:
        return "No relevant knowledge base entries found."

    formatted = []
    for h in hits:
        formatted.append(f"[from {h['source']}]\n{h['text']}")
    return "\n\n".join(formatted)


def get_live_price(coin_id: str) -> str:
    """
    Look up a coin's current price and 24h change from the same
    CoinGecko data the dashboard uses (see api/coingecko.py). `coin_id`
    should be the CoinGecko slug, e.g. "bitcoin", "ethereum", "solana".
    """
    coins = coingecko.get_coins()
    match = next((c for c in coins if c["id"] == coin_id.lower()), None)
    if not match:
        return (f"No coin found with id '{coin_id}'. Try the CoinGecko slug, "
                f"e.g. 'bitcoin' not 'BTC' or 'Bitcoin'.")

    return (
        f"{match['name']} ({match['symbol']}): ${match['price']:,.2f}, "
        f"{match['change_24h']:+.2f}% in the last 24h. "
        f"Market cap rank #{match['market_cap_rank']}."
    )


def calculate_volatility(coin_id: str) -> str:
    """
    Compute a simple volatility estimate from the coin's 7-day sparkline
    data. This is a REAL calculation, not a canned number: we take the
    percentage change between each consecutive pair of price points,
    then compute the standard deviation of those percentage changes.
    A higher number means the price has been swinging more widely.
    """
    coins = coingecko.get_coins()
    match = next((c for c in coins if c["id"] == coin_id.lower()), None)
    if not match:
        return f"No coin found with id '{coin_id}'."

    prices = match.get("sparkline_7d", [])
    if len(prices) < 2:
        return f"Not enough price history for {match['name']} to compute volatility."

    # Percentage change between each consecutive pair of price points.
    pct_changes = [
        (prices[i] - prices[i - 1]) / prices[i - 1] * 100
        for i in range(1, len(prices))
        if prices[i - 1] != 0
    ]
    if len(pct_changes) < 2:
        return f"Not enough valid price points for {match['name']} to compute volatility."

    vol = statistics.stdev(pct_changes)
    return (
        f"{match['name']} 7-day volatility (std dev of hourly % changes): "
        f"{vol:.2f}%. For reference, under ~1% is considered calm for crypto, "
        f"1-3% is normal, and above ~4% indicates a notably choppy week."
    )


def get_trending_coins() -> str:
    """
    Returns CoinGecko's currently trending (most-searched) coins.
    A cheap, real proxy for "what's getting attention right now" --
    used when the user asks about market sentiment or what's hot.
    """
    trending = coingecko.get_trending()
    if not trending:
        return "No trending data available right now."

    lines = [f"{t['name']} ({t['symbol']})" for t in trending]
    return "Currently trending on CoinGecko: " + ", ".join(lines)


# Lookup table the agent loop uses to actually execute a requested tool.
TOOL_FUNCTIONS = {
    "search_knowledge_base": search_knowledge_base,
    "get_live_price": get_live_price,
    "calculate_volatility": calculate_volatility,
    "get_trending_coins": get_trending_coins,
}


# ---------------------------------------------------------------------------
# 2. Tool schemas -- JSON Schema descriptions in Groq/OpenAI's expected
#    "tools" format. This is literally what gets sent to the model so it
#    knows these functions exist and what arguments each one needs.
# ---------------------------------------------------------------------------

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "search_knowledge_base",
            "description": (
                "Search a broad local crypto knowledge base covering blockchain, Bitcoin, "
                "Ethereum, DeFi, tokenomics, volatility, market cycles, security, "
                "stablecoins, exchanges, risk, scaling, NFTs, DAOs and more. Use "
                "this when the user asks a conceptual/explanatory question, "
                "not for live prices."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The concept or question to search for.",
                    }
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_live_price",
            "description": "Get a coin's current live price and 24h change.",
            "parameters": {
                "type": "object",
                "properties": {
                    "coin_id": {
                        "type": "string",
                        "description": "CoinGecko coin id/slug, e.g. 'bitcoin', 'ethereum', 'solana'.",
                    }
                },
                "required": ["coin_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_volatility",
            "description": (
                "Calculate a coin's recent price volatility (standard "
                "deviation of % price changes) from its 7-day price history."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "coin_id": {
                        "type": "string",
                        "description": "CoinGecko coin id/slug, e.g. 'bitcoin'.",
                    }
                },
                "required": ["coin_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_trending_coins",
            "description": "Get the coins currently trending (most-searched) on CoinGecko right now.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]
