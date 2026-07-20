"""
coingecko.py
============
WHAT THIS FILE DOES
--------------------
Talks to the free CoinGecko API and returns plain Python dicts/lists.
It knows NOTHING about FastAPI, HTTP requests, or the agent. It is a
"pure" data layer — you give it a coin id, it gives you data back.

WHY THIS FILE EXISTS (the refactor)
------------------------------------
Originally all of this logic lived directly inside api/index.py. We pulled
it out into its own file for one reason: the new AI agent (in agent/tools.py)
also needs to fetch live prices. If the agent imported straight from
index.py, and index.py later imported the agent to expose a chat endpoint,
we'd get a circular import (A needs B, B needs A -> crash).

By putting the actual fetching logic here, in a file with NO FastAPI
dependency, both index.py (the web server) and agent/tools.py (the AI
agent) can import from it safely. This is a common pattern in real
backends: separate "business logic" from "web framework glue".

CACHING
-------
CoinGecko's free tier rate-limits aggressively, so we keep a simple
in-memory cache with a time-to-live (TTL). This is NOT persistent (it
resets every time the server restarts) but it's enough to stop us from
hammering the API on every page refresh or every agent tool call.
"""

import time
import requests

# Simple in-memory cache: {"coins": [...], "coins_time": 1234567.0, ...}
# In a bigger production system this would be Redis or similar, but for
# a single-instance deployment a module-level dict works fine.
_cache = {"coins": None, "coins_time": 0, "details": {}}
COINS_TTL = 30      # seconds — price list is refreshed often
DETAILS_TTL = 60    # seconds — per-coin detail page changes less often


def get_coins() -> list[dict]:
    """
    Fetch the top 100 coins by market cap, with 24h price change and a
    7-day sparkline (trimmed to the last 24 points for the frontend chart).

    Returns a list of dicts, one per coin. Cached for COINS_TTL seconds.
    """
    now = time.time()
    if _cache["coins"] and now - _cache["coins_time"] < COINS_TTL:
        return _cache["coins"]

    url = (
        "https://api.coingecko.com/api/v3/coins/markets"
        "?vs_currency=usd&order=market_cap_desc&per_page=100&page=1"
        "&sparkline=true&price_change_percentage=24h"
    )
    r = requests.get(url, timeout=10)
    if r.status_code != 200:
        # Bubble the failure up as a plain exception. The FastAPI layer
        # (index.py) turns this into an HTTP 502; the agent layer
        # (tools.py) turns it into an error string the LLM can react to.
        raise RuntimeError(f"CoinGecko error: {r.status_code}")

    data = r.json()
    coins = [
        {
            "id": c["id"],
            "symbol": c["symbol"].upper(),
            "name": c["name"],
            "image": c["image"],
            "price": c["current_price"],
            "change_24h": c.get("price_change_percentage_24h") or 0,
            "market_cap": c["market_cap"],
            "market_cap_rank": c.get("market_cap_rank"),
            "circulating_supply": c.get("circulating_supply"),
            "total_supply": c.get("total_supply"),
            "high_24h": c.get("high_24h"),
            "low_24h": c.get("low_24h"),
            "ath": c.get("ath"),
            "ath_change_percentage": c.get("ath_change_percentage"),
            "sparkline": c.get("sparkline_in_7d", {}).get("price", [])[-24:],
            # We keep the FULL 7-day sparkline too, under a different key,
            # because the agent's volatility tool wants more data points
            # than the dashboard chart needs.
            "sparkline_7d": c.get("sparkline_in_7d", {}).get("price", []),
        }
        for c in data
    ]
    _cache["coins"] = coins
    _cache["coins_time"] = now
    return coins


def get_coin_detail(coin_id: str) -> dict:
    """
    Fetch full detail for a single coin (description, ATH, supply, etc).
    Cached per-coin for DETAILS_TTL seconds.
    """
    now = time.time()
    cached = _cache["details"].get(coin_id)
    if cached and now - cached["time"] < DETAILS_TTL:
        return cached["data"]

    url = (
        f"https://api.coingecko.com/api/v3/coins/{coin_id}"
        "?localization=false&tickers=false&market_data=true"
        "&community_data=false&developer_data=false&sparkline=false"
    )
    r = requests.get(url, timeout=10)
    if r.status_code != 200:
        raise RuntimeError(f"CoinGecko error: {r.status_code}")

    c = r.json()
    md = c.get("market_data", {})
    detail = {
        "id": c["id"],
        "name": c["name"],
        "symbol": c["symbol"].upper(),
        "image": c.get("image", {}).get("large"),
        "description": (c.get("description", {}).get("en") or "").split(". ")[0] + ".",
        "price": md.get("current_price", {}).get("usd"),
        "market_cap": md.get("market_cap", {}).get("usd"),
        "market_cap_rank": c.get("market_cap_rank"),
        "high_24h": md.get("high_24h", {}).get("usd"),
        "low_24h": md.get("low_24h", {}).get("usd"),
        "circulating_supply": md.get("circulating_supply"),
        "total_supply": md.get("total_supply"),
        "max_supply": md.get("max_supply"),
        "ath": md.get("ath", {}).get("usd"),
        "ath_date": md.get("ath_date", {}).get("usd"),
        "ath_change_percentage": md.get("ath_change_percentage", {}).get("usd"),
        "atl": md.get("atl", {}).get("usd"),
        "change_24h": md.get("price_change_percentage_24h"),
        "change_7d": md.get("price_change_percentage_7d"),
        "homepage": (c.get("links", {}).get("homepage") or [None])[0],
    }
    _cache["details"][coin_id] = {"data": detail, "time": now}
    return detail


def get_trending() -> list[dict]:
    """
    Fetch CoinGecko's "trending" coins (most-searched in the last 24h).
    No caching here — trending changes fast and this endpoint is cheap.
    Used as the agent's "market sentiment" tool.
    """
    url = "https://api.coingecko.com/api/v3/search/trending"
    r = requests.get(url, timeout=10)
    if r.status_code != 200:
        raise RuntimeError(f"CoinGecko error: {r.status_code}")

    data = r.json()
    return [
        {
            "id": item["item"]["id"],
            "name": item["item"]["name"],
            "symbol": item["item"]["symbol"],
            "market_cap_rank": item["item"].get("market_cap_rank"),
        }
        for item in data.get("coins", [])[:7]
    ]
