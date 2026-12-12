"""Northpier — grounded token due-diligence agent.

Data layer: CoinGecko public API (free, no key) plus CoinGecko onchain
endpoints (key-gated, Analyst plan) plus Solana public JSON-RPC.
No key is ever committed; without a key the onchain calls are reported
as unavailable and the agent falls back to `--mock` fixtures.
Every figure the agent returns carries its source endpoint + fetch time.
"""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

PUBLIC_BASE = "https://api.coingecko.com/api/v3"
PRO_BASE = "https://pro-api.coingecko.com/api/v3"
USER_AGENT = "Northpier/0.1 (Superteam CoinGecko AI Agents track; hackathon demo)"


class CoinGeckoError(Exception):
    """Raised when a CoinGecko call fails after retries."""


class CoinGeckoClient:
    """Minimal CoinGecko client. Stdlib only.

    Key handling:
    - No key: free public endpoints only (/coins, /simple/price,
      /coins/{id}/market_chart, /coins/categories, /search).
      Onchain endpoints return 401 without a key and are reported
      as unavailable, never faked.
    - COINGECKO_API_KEY set: sent as x-cg-demo-api-key (default) or
      x-cg-pro-api-key with COINGECKO_API_KEY_TYPE=pro (uses PRO_BASE).
    """

    def __init__(self, api_key=None, key_type=None, timeout=20):
        self.api_key = api_key or os.environ.get("COINGECKO_API_KEY") or None
        self.key_type = (key_type or os.environ.get("COINGECKO_API_KEY_TYPE") or "demo").lower()
        self.timeout = timeout
        self.base = PRO_BASE if (self.api_key and self.key_type == "pro") else PUBLIC_BASE
        self.calls = []  # audit log: (endpoint, status, fetched_at)

    def _headers(self):
        h = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if self.api_key:
            if self.key_type == "pro":
                h["x-cg-pro-api-key"] = self.api_key
            else:
                h["x-cg-demo-api-key"] = self.api_key
        return h

    def get(self, path, params=None):
        url = self.base + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        last_err = None
        for attempt in range(3):
            try:
                req = urllib.request.Request(url, headers=self._headers())
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    body = json.load(resp)
                self.calls.append((url, resp.status, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
                return body
            except urllib.error.HTTPError as e:
                self.calls.append((url, e.code, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
                if e.code in (401, 403):
                    raise CoinGeckoError("CoinGecko %s requires an API key (HTTP %s)" % (path, e.code))
                if e.code == 429 and attempt < 2:
                    time.sleep(5 * (attempt + 1))
                    continue
                last_err = CoinGeckoError("CoinGecko %s failed: HTTP %s" % (path, e.code))
            except (urllib.error.URLError, TimeoutError) as e:
                last_err = CoinGeckoError("CoinGecko %s unreachable: %s" % (path, e))
                time.sleep(2 * (attempt + 1))
        raise last_err

    # -- free endpoints -------------------------------------------------
    def search(self, query):
        return self.get("/search", {"query": query})

    def coin(self, coin_id):
        return self.get("/coins/%s" % coin_id, {
            "localization": "false", "tickers": "false",
            "community_data": "false", "developer_data": "false", "sparkline": "false",
        })

    def simple_price(self, coin_ids, vs="usd"):
        return self.get("/simple/price", {
            "ids": ",".join(coin_ids), "vs_currencies": vs, "include_24hr_change": "true",
        })

    def market_chart(self, coin_id, days=30, vs="usd"):
        return self.get("/coins/%s/market_chart" % coin_id, {
            "vs_currency": vs, "days": days, "interval": "daily",
        })

    def markets_by_category(self, category, per_page=5):
        return self.get("/coins/markets", {
            "vs_currency": "usd", "category": category,
            "order": "market_cap_desc", "per_page": per_page, "page": 1,
            "sparkline": "false", "price_change_percentage": "24h",
        })

    def categories_list(self):
        """All categories as [{category_id, name}]. Free endpoint."""
        return self.get("/coins/categories/list")

    # -- key-gated onchain endpoints ------------------------------------
    def onchain_token(self, network, mint):
        return self.get("/onchain/networks/%s/tokens/%s" % (network, mint))

    def onchain_token_pools(self, network, mint, page=1):
        return self.get("/onchain/networks/%s/tokens/%s/pools" % (network, mint), {"page": page})

    def onchain_pool(self, network, pool_address):
        return self.get("/onchain/networks/%s/pools/%s" % (network, pool_address))


def resolve_coin_id(client, query):
    """Resolve a ticker/symbol/name to a CoinGecko coin id via /search.

    Prefers an exact symbol match, then an exact name match, then the
    first result. Raises CoinGeckoError when nothing matches.
    """
    q = query.strip().lower()
    data = client.search(q)
    coins = data.get("coins", [])
    for c in coins:
        if c.get("symbol", "").lower() == q:
            return c["id"]
    for c in coins:
        if c.get("name", "").lower() == q:
            return c["id"]
    if coins:
        return coins[0]["id"]
    raise CoinGeckoError("no CoinGecko coin matches %r" % query)
