# Northpier demo script — 3 minutes

Total: ~3:00. All commands run from the repo root, Python 3.10+, no install step.

## 0:00–0:20 — The problem (talk)
"Before you ape into a Solana meme coin you check price, liquidity, holders and whether anyone can still mint or freeze it. That means four tabs and a lot of trust. Northpier does it in one command and shows its work — every number links to the data behind it."

## 0:20–1:20 — Live diligence (run)
```bash
python3 -m northpier diligence bonk
```
Point at, in order:
- **Verdict PASS (score 4)** — then the score breakdown: mint authority revoked (+2), freeze authority revoked (+1), volume/market-cap (+1).
- **Solana onchain** — onchain supply 87,994,262,088,019 matches CoinGecko circulating exactly; mint and freeze authorities both revoked.
- **Same-category comparables** — DOGE, SHIB, PEPE, memecore next to BONK.
- **Flags/gaps** — pools and top holders are honestly marked unavailable: the CoinGecko onchain endpoints need the Analyst key, which is human-pending. Nothing is faked to fill the gap.

## 1:20–2:00 — The honest fallback (run)
```bash
python3 -m northpier diligence bonk --mock
```
"This is the same agent on bundled fixtures — every figure labelled MOCK. A judge can run the full demo offline, and a mock memo can never be mistaken for live data."

## 2:00–2:40 — It is also an MCP tool (run)
```bash
printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"token_security","arguments":{"mint":"DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"}}}' \
  | python3 -m northpier.mcp_server
```
"Five tools: diligence, token_price, token_pools, top_holders, token_security. Any MCP host can call it."

## 2:40–3:00 — Close (talk)
"Grounded, traceable, and it runs from the README with no install. The verdict is only as good as its sources — so the sources are printed on the memo."

## If the network is down
Run the `--mock` half first; it is deterministic and needs no network. The live half degrades gracefully: each failed source is listed in Flags/gaps and its factor scores 'unknown'.
