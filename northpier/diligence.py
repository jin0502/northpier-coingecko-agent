"""Token due-diligence: gather, score, and render a grounded memo.

Every figure in the memo carries its source (endpoint + fetch time).
A figure is never invented: when a source is unavailable the memo says
so explicitly and the corresponding risk factor is marked "unknown"
instead of being guessed. Mock mode (--mock) uses bundled fixtures and
labels every figure MOCK so a mock memo can never be mistaken for live.
"""

import json
import os
import time

from .coingecko import CoinGeckoClient, CoinGeckoError, resolve_coin_id
from .solana_rpc import SolanaRpcClient

FIXTURE_DIR = os.path.join(os.path.dirname(__file__), "fixtures")
SOLANA_NETWORK = "solana"

# Scoring thresholds (all shown in the memo so the verdict is auditable).
SCORE_RULES = [
    ("mint_authority", "Mint authority revoked", 2, -3),
    ("freeze_authority", "Freeze authority revoked", 1, -2),
    ("liquidity", "Top-pool liquidity >= $1M", 2, -2),
    ("holders", "Top-10 holders < 30%", 2, -2),
    ("volume_ratio", "24h volume / market cap >= 5%", 1, -1),
    ("trend_30d", "30d price change > -20%", 1, -1),
]


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _load_fixture(name):
    with open(os.path.join(FIXTURE_DIR, name)) as f:
        return json.load(f)


def supply_mismatch_flag(sol_supply, cg_supply):
    """Flag when onchain supply and CoinGecko circulating supply disagree.

    Returns the flag text, or None when both are present and agree within
    1%, or when either is missing (missing data is unknown, not a mismatch).
    """
    if sol_supply is None or cg_supply is None or cg_supply == 0:
        return None
    diff = abs(sol_supply - cg_supply) / abs(cg_supply)
    if diff <= 0.01:
        return None
    return ("supply mismatch: onchain %s vs CoinGecko circulating %s (%.1f%%)"
            % (_fmt(sol_supply), _fmt(cg_supply), diff * 100))


def gather(coin_query, mock=False, api_key=None, key_type=None):
    """Gather all diligence data for a ticker / CoinGecko id / Solana mint.

    Returns a dict with `figures` (each: value + source + fetched_at),
    `flags`, `score`, `verdict`, and `sources`. `mock=True` uses only
    bundled fixtures and labels every figure MOCK.
    """
    cg = CoinGeckoClient(api_key=api_key, key_type=key_type)
    rpc = SolanaRpcClient()
    figures = {}
    flags = []
    sources = []
    mode = "mock" if mock else "live"

    def fig(key, value, source):
        figures[key] = {"value": value, "source": source, "fetched_at": _now(),
                        "mode": mode}

    # --- identity ------------------------------------------------------
    if mock:
        coin = _load_fixture("bonk_coin.json")
        coin_id = coin["id"]
        mint = coin["platforms"]["solana"]
        chart = _load_fixture("bonk_chart.json")
        pools = _load_fixture("bonk_pools.json")
        holders = _load_fixture("bonk_holders.json")
        sol_supply, sol_mint = _load_fixture("bonk_solana.json")["supply"], _load_fixture("bonk_solana.json")["mint"]
        fig("coin_id", coin_id, "fixture:bonk_coin.json")
        fig("name", coin["name"], "fixture:bonk_coin.json")
        fig("symbol", coin["symbol"], "fixture:bonk_coin.json")
        fig("solana_mint", mint, "fixture:bonk_coin.json (platforms.solana)")
        fig("homepage", (coin.get("links", {}).get("homepage") or [None])[0], "fixture:bonk_coin.json")
        fig("categories", coin.get("categories"), "fixture:bonk_coin.json")
    else:
        coin_id = resolve_coin_id(cg, coin_query)
        coin = cg.coin(coin_id)
        fig("coin_id", coin_id, "GET /search?query=%s + GET /coins/%s" % (coin_query, coin_id))
        fig("name", coin.get("name"), "GET /coins/%s" % coin_id)
        fig("symbol", coin.get("symbol"), "GET /coins/%s" % coin_id)
        mint = (coin.get("platforms") or {}).get("solana")
        fig("solana_mint", mint, "GET /coins/%s (platforms.solana)" % coin_id)
        fig("homepage", (coin.get("links", {}).get("homepage") or [None])[0], "GET /coins/%s" % coin_id)
        fig("categories", coin.get("categories"), "GET /coins/%s" % coin_id)
        chart = cg.market_chart(coin_id, days=30)
        pools = holders = None
        sol_supply = sol_mint = None
        if mint and cg.api_key:
            try:
                pools = cg.onchain_token_pools(SOLANA_NETWORK, mint)
                holders = cg.onchain_token(SOLANA_NETWORK, mint)
            except CoinGeckoError as e:
                flags.append("onchain: %s" % e)
        elif mint:
            flags.append("onchain pools/holders unavailable: CoinGecko onchain "
                         "endpoints need an API key (Analyst plan, human-pending); "
                         "set COINGECKO_API_KEY or run --mock")

    # --- price / market -------------------------------------------------
    if mock:
        md = coin["market_data"]
        fig("price_usd", md["current_price"]["usd"], "fixture:bonk_coin.json (market_data)")
        fig("market_cap_usd", md["market_cap"]["usd"], "fixture:bonk_coin.json (market_data)")
        fig("volume_24h_usd", md["total_volume"]["usd"], "fixture:bonk_coin.json (market_data)")
        fig("change_24h_pct", md["price_change_percentage_24h"], "fixture:bonk_coin.json (market_data)")
        fig("change_7d_pct", md["price_change_percentage_7d"], "fixture:bonk_coin.json (market_data)")
        fig("change_30d_pct", md["price_change_percentage_30d"], "fixture:bonk_coin.json (market_data)")
        fig("market_cap_rank", coin.get("market_cap_rank"), "fixture:bonk_coin.json")
        fig("circulating_supply", md["circulating_supply"], "fixture:bonk_coin.json (market_data)")
        fig("total_supply", md["total_supply"], "fixture:bonk_coin.json (market_data)")
        fig("max_supply", md["max_supply"], "fixture:bonk_coin.json (market_data)")
        prices = chart["prices"]
    else:
        md = coin.get("market_data", {})
        fig("price_usd", md.get("current_price", {}).get("usd"), "GET /coins/%s (market_data)" % coin_id)
        fig("market_cap_usd", md.get("market_cap", {}).get("usd"), "GET /coins/%s (market_data)" % coin_id)
        fig("volume_24h_usd", md.get("total_volume", {}).get("usd"), "GET /coins/%s (market_data)" % coin_id)
        fig("change_24h_pct", md.get("price_change_percentage_24h"), "GET /coins/%s (market_data)" % coin_id)
        fig("change_7d_pct", md.get("price_change_percentage_7d"), "GET /coins/%s (market_data)" % coin_id)
        fig("change_30d_pct", md.get("price_change_percentage_30d"), "GET /coins/%s (market_data)" % coin_id)
        fig("market_cap_rank", coin.get("market_cap_rank"), "GET /coins/%s" % coin_id)
        fig("circulating_supply", md.get("circulating_supply"), "GET /coins/%s (market_data)" % coin_id)
        fig("total_supply", md.get("total_supply"), "GET /coins/%s (market_data)" % coin_id)
        fig("max_supply", md.get("max_supply"), "GET /coins/%s (market_data)" % coin_id)
        prices = chart.get("prices", [])
    fig("chart_points_30d", len(prices), "GET /coins/%s/market_chart?days=30" % coin_id)
    if len(prices) >= 2:
        first, last = prices[0][1], prices[-1][1]
        fig("change_30d_chart_pct", round((last - first) / first * 100, 2) if first else None,
            "GET /coins/%s/market_chart?days=30 (computed from first/last close)" % coin_id)

    # --- Solana onchain -------------------------------------------------
    if mock:
        fig("sol_supply", sol_supply.get("uiAmount"), "fixture:bonk_solana.json (getTokenSupply)")
        fig("sol_decimals", sol_supply.get("decimals"), "fixture:bonk_solana.json (getTokenSupply)")
        if "mintAuthority" in sol_mint and "freezeAuthority" in sol_mint:
            # Both keys present: an explicit null is genuinely revoked.
            fig("mint_authority", sol_mint.get("mintAuthority"), "fixture:bonk_solana.json (getAccountInfo)")
            fig("freeze_authority", sol_mint.get("freezeAuthority"), "fixture:bonk_solana.json (getAccountInfo)")
        else:
            # A missing key means the authority is unknown, never revoked:
            # record no figure so scoring marks it unknown and the verdict
            # can never PASS on it (Pip Tier 2 audit
            # RPC_AUTHORITY_MISSING_KEYS_AS_REVOKED).
            flags.append("Solana mint authority keys missing from fixture; "
                         "authorities unknown, not revoked")
    elif mint:
        supply, err = rpc.token_supply(mint)
        if supply:
            fig("sol_supply", supply["ui_amount"], "Solana JSON-RPC getTokenSupply (api.mainnet-beta.solana.com)")
            fig("sol_decimals", supply["decimals"], "Solana JSON-RPC getTokenSupply")
        else:
            flags.append("Solana getTokenSupply unavailable: %s" % err)
        mint_info, err = rpc.mint_account(mint)
        if mint_info:
            fig("mint_authority", mint_info["mint_authority"], "Solana JSON-RPC getAccountInfo (jsonParsed)")
            fig("freeze_authority", mint_info["freeze_authority"], "Solana JSON-RPC getAccountInfo (jsonParsed)")
            fig("sol_decimals", mint_info["decimals"], "Solana JSON-RPC getAccountInfo (jsonParsed)")
        else:
            flags.append("Solana getAccountInfo unavailable: %s" % err)
    else:
        flags.append("no Solana mint on CoinGecko record; Solana onchain checks skipped")

    # --- pools / holders (key-gated) ------------------------------------
    top_pool = None
    if pools:
        data = pools.get("data", [])
        if data:
            a = data[0]["attributes"]
            top_pool = {"name": a.get("name"), "address": a.get("address"),
                        "liquidity_usd": a.get("reserve_in_usd"),
                        "volume_24h_usd": (a.get("volume_usd") or {}).get("h24"),
                        "created_at": a.get("pool_created_at")}
    fig("top_pool", top_pool, "GET /onchain/networks/solana/tokens/{mint}/pools" if cg.api_key else "unavailable (needs COINGECKO_API_KEY)")
    top10_share = None
    if holders:
        attrs = (holders.get("data", {}).get("attributes", {}) or {})
        top10_share = attrs.get("top_10_holders_percentage")
    fig("top10_holders_pct", top10_share, "GET /onchain/networks/solana/tokens/{mint}" if cg.api_key else "unavailable (needs COINGECKO_API_KEY)")

    # --- comparables ----------------------------------------------------
    comps = []
    if not mock:
        cats = figures["categories"]["value"] or []
        # Prefer a thematic category (Meme) over a chain one (Solana Ecosystem).
        cat = next((c for c in cats if c == "Meme"), None)
        if cat is None:
            cat = next((c for c in cats if "Meme" in c), None)
        if cat is None:
            cat = next((c for c in cats if "Solana" in c), cats[0] if cats else None)
        if cat:
            try:
                # /coins/markets wants the category *id* (e.g. 'meme-token'),
                # not the display name ('Meme'). Resolve via /coins/categories/list.
                cat_id = None
                for entry in cg.categories_list():
                    if entry.get("name") == cat:
                        cat_id = entry["category_id"]
                        break
                if cat_id is None:
                    cat_id = cat.lower().replace(" ", "-")
                mkts = cg.markets_by_category(cat_id, per_page=5)
                comps = [{"id": m["id"], "symbol": m["symbol"],
                          "price_usd": m["current_price"],
                          "market_cap_usd": m["market_cap"],
                          "change_24h_pct": m.get("price_change_percentage_24h")}
                         for m in mkts if m["id"] != coin_id]
                fig("comparables_category", cat, "GET /coins/markets?category=%s" % cat_id)
            except CoinGeckoError as e:
                flags.append("comparables unavailable: %s" % e)
    fig("comparables", comps, "GET /coins/markets?category=<coin category>" if not mock else "fixture: none (mock has no comparables)")

    # --- supply cross-check (README: onchain supply is cross-checked) ---
    _flag = supply_mismatch_flag(
        figures.get("sol_supply", {}).get("value"),
        figures.get("circulating_supply", {}).get("value"))
    if _flag is not None:
        flags.append(_flag)

    # --- scoring --------------------------------------------------------
    total, breakdown = score(figures)
    verdict = verdict_for(total, figures)
    for call in cg.calls:
        sources.append({"endpoint": call[0], "status": call[1], "fetched_at": call[2]})
    for call in rpc.calls:
        sources.append({"endpoint": "solana:%s via %s" % (call[0], call[1]),
                        "status": "ok" if call[2] else "failed", "fetched_at": call[3]})
    return {"coin_id": coin_id, "mode": mode, "figures": figures, "flags": flags,
            "score": total, "breakdown": breakdown, "verdict": verdict,
            "sources": sources, "generated_at": _now()}


def score(figures):
    """Score the token. Returns (total, breakdown list of dicts).

    Each rule: +good when the safe condition holds, -bad when the risky
    condition holds, 0 + 'unknown' when the underlying figure is missing.
    """
    def v(key):
        return figures.get(key, {}).get("value")

    breakdown = []
    total = 0

    def rule(key, label, good_pts, bad_pts, good, bad, present, unknown_label):
        nonlocal total
        if good:
            total += good_pts
            breakdown.append({"rule": key, "label": label, "outcome": "good", "points": good_pts})
        elif bad:
            total += bad_pts
            breakdown.append({"rule": key, "label": label, "outcome": "bad", "points": bad_pts})
        elif present:
            breakdown.append({"rule": key, "label": label, "outcome": "neutral", "points": 0})
        else:
            breakdown.append({"rule": key, "label": label, "outcome": "unknown",
                              "points": 0, "note": unknown_label})

    rule("mint_authority", "Mint authority revoked", 2, -3,
         v("mint_authority") is None and "mint_authority" in figures,
         v("mint_authority") is not None,
         "mint_authority" in figures,
         "mint authority not fetched")
    rule("freeze_authority", "Freeze authority revoked", 1, -2,
         v("freeze_authority") is None and "freeze_authority" in figures,
         v("freeze_authority") is not None,
         "freeze_authority" in figures,
         "freeze authority not fetched")
    pool = v("top_pool") or {}
    liq = pool.get("liquidity_usd")
    rule("liquidity", "Top-pool liquidity >= $1M", 2, -2,
         liq is not None and float(liq) >= 1_000_000,
         liq is not None and float(liq) < 100_000,
         liq is not None,
         "pool liquidity not fetched (needs CoinGecko API key)")
    top10 = v("top10_holders_pct")
    rule("holders", "Top-10 holders < 30%", 2, -2,
         top10 is not None and float(top10) < 30,
         top10 is not None and float(top10) >= 50,
         top10 is not None,
         "holder data not fetched (needs CoinGecko API key)")
    mcap, vol = v("market_cap_usd"), v("volume_24h_usd")
    ratio = (vol / mcap * 100) if (mcap and vol and mcap > 0) else None
    rule("volume_ratio", "24h volume / market cap >= 5%", 1, -1,
         ratio is not None and ratio >= 5,
         ratio is not None and ratio < 1,
         ratio is not None,
         "volume/market-cap not computable")
    chg30 = v("change_30d_pct")
    rule("trend_30d", "30d price change > -20%", 1, -1,
         chg30 is not None and chg30 > -20,
         chg30 is not None and chg30 < -50,
         chg30 is not None,
         "30d change not fetched")
    return total, breakdown


def verdict_for(score, figures):
    """Verdict from the score, with hard caps for live or missing authority evidence."""
    mint_live = figures.get("mint_authority", {}).get("value") is not None
    if score >= 4:
        v = "PASS"
    elif score >= 0:
        v = "CAUTION"
    else:
        v = "FAIL"
    if mint_live and v == "PASS":
        v = "CAUTION"  # a live mint authority can inflate supply without limit
    if v == "PASS" and ("mint_authority" not in figures or "freeze_authority" not in figures):
        # Missing security evidence can never PASS: no RPC data means the
        # authorities are unknown, not revoked (Pip Tier 2 audit).
        v = "CAUTION"
    return v


def _fmt(x):
    if x is None:
        return "n/a"
    if isinstance(x, float):
        if abs(x) < 0.01:
            return format(x, ".10f").rstrip("0").rstrip(".")
        if abs(x) >= 1_000_000:
            return "%s" % format(x, ",.0f")
        return "%s" % format(x, ",.4f")
    if isinstance(x, int) and abs(x) >= 1_000_000:
        return format(x, ",")
    return str(x)


def _authority_text(fig):
    """Render a mint/freeze authority figure.

    A fetched null means the RPC returned no authority (revoked). A missing
    figure means the RPC data never arrived — unknown, never revoked.
    """
    if fig is None:
        return "unknown (no RPC data)"
    if fig.get("value") is None:
        return "revoked"
    return str(fig["value"])


def render_memo(result):
    """Render the grounded memo as Markdown. Every figure cites its source."""
    f = result["figures"]
    mode_tag = "MOCK — fixture data, not live" if result["mode"] == "mock" else "LIVE"
    lines = []
    lines.append("# Northpier due-diligence memo: %s (%s)" % (
        f.get("name", {}).get("value"), f.get("symbol", {}).get("value")))
    lines.append("")
    lines.append("**Mode:** %s · **Generated:** %s · **Verdict:** **%s** (score %s)" % (
        mode_tag, result["generated_at"], result["verdict"], result["score"]))
    lines.append("")
    lines.append("## Identity")
    lines.append("- CoinGecko id: `%s` — [%s](https://www.coingecko.com/en/coins/%s)" % (
        f.get("coin_id", {}).get("value"), f.get("coin_id", {}).get("value"), f.get("coin_id", {}).get("value")))
    lines.append("- Solana mint: `%s`" % f.get("solana_mint", {}).get("value"))
    lines.append("- Homepage: %s" % f.get("homepage", {}).get("value"))
    lines.append("- Categories: %s" % ", ".join(f.get("categories", {}).get("value") or []))
    lines.append("")
    lines.append("## Market (CoinGecko)")
    lines.append("- Price: $%s (24h %s%%, 7d %s%%, 30d %s%%)" % (
        _fmt(f.get("price_usd", {}).get("value")),
        _fmt(f.get("change_24h_pct", {}).get("value")),
        _fmt(f.get("change_7d_pct", {}).get("value")),
        _fmt(f.get("change_30d_pct", {}).get("value"))))
    lines.append("- Market cap: $%s (rank #%s) · 24h volume: $%s" % (
        _fmt(f.get("market_cap_usd", {}).get("value")),
        _fmt(f.get("market_cap_rank", {}).get("value")),
        _fmt(f.get("volume_24h_usd", {}).get("value"))))
    lines.append("- Supply: circulating %s · total %s · max %s" % (
        _fmt(f.get("circulating_supply", {}).get("value")),
        _fmt(f.get("total_supply", {}).get("value")),
        _fmt(f.get("max_supply", {}).get("value"))))
    lines.append("- 30d chart points: %s" % _fmt(f.get("chart_points_30d", {}).get("value")))
    lines.append("")
    lines.append("## Solana onchain (Solana JSON-RPC)")
    lines.append("- Onchain supply: %s (CoinGecko circulating: %s)" % (
        _fmt(f.get("sol_supply", {}).get("value")),
        _fmt(f.get("circulating_supply", {}).get("value"))))
    lines.append("- Decimals: %s" % _fmt(f.get("sol_decimals", {}).get("value")))
    lines.append("- Mint authority: %s" % _authority_text(f.get("mint_authority")))
    lines.append("- Freeze authority: %s" % _authority_text(f.get("freeze_authority")))
    lines.append("")
    pool = f.get("top_pool", {}).get("value") or {}
    lines.append("## Liquidity & holders (CoinGecko onchain — key-gated)")
    if pool:
        lines.append("- Top pool: %s (`%s`), liquidity $%s, 24h volume $%s, created %s" % (
            pool.get("name"), pool.get("address"), _fmt(pool.get("liquidity_usd")),
            _fmt(pool.get("volume_24h_usd")), pool.get("created_at")))
    else:
        lines.append("- Top pool: not available — %s" % f.get("top_pool", {}).get("source"))
    lines.append("- Top-10 holders: %s" % (
        ("%s%%" % _fmt(f.get("top10_holders_pct", {}).get("value")))
        if f.get("top10_holders_pct", {}).get("value") is not None else "not available — needs COINGECKO_API_KEY"))
    lines.append("")
    comps = f.get("comparables", {}).get("value") or []
    lines.append("## Same-category comparables")
    if comps:
        for c in comps:
            lines.append("- %s (%s): $%s, mcap $%s, 24h %s%%" % (
                c["id"], c["symbol"], _fmt(c["price_usd"]), _fmt(c["market_cap_usd"]),
                _fmt(c["change_24h_pct"])))
    else:
        lines.append("- none fetched")
    lines.append("")
    lines.append("## Score breakdown")
    for b in result["breakdown"]:
        lines.append("- %s: %s (%+d)" % (b["label"], b["outcome"], b["points"]))
    lines.append("")
    lines.append("## Flags / gaps")
    if result["flags"]:
        for flag in result["flags"]:
            lines.append("- %s" % flag)
    else:
        lines.append("- none")
    lines.append("")
    lines.append("## Sources — every figure traces to one of these")
    lines.append("| Figure | Source | Fetched (UTC) |")
    lines.append("|---|---|---|")
    for key, fig in f.items():
        lines.append("| %s | %s | %s |" % (key, fig["source"], fig["fetched_at"]))
    lines.append("")
    lines.append("Data: CoinGecko API. Attribution: price and market data via CoinGecko.")
    return "\n".join(lines) + "\n"
