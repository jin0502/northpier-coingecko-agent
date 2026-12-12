# Northpier — grounded Solana token due-diligence agent

**Track:** Long Tail: AI Agents with CoinGecko Data (Superteam Earn) · **Project:** token due-diligence agent · **Alias:** Northpier

Give Northpier a ticker or token address and it gathers price history, liquidity, holder concentration, security flags and same-category comparables, then writes a short memo in which **every figure links to the data behind it**. Nothing is invented: when a source is unavailable the memo says so and the factor is scored "unknown", never guessed.

## Quick start

```bash
python3 -m northpier diligence bonk            # live memo for BONK
python3 -m northpier diligence bonk --mock     # deterministic demo (bundled fixtures)
python3 -m northpier diligence bonk --json     # raw result JSON
python3 -m northpier diligence bonk --out memo.md
```

Requires Python 3.10+ and nothing else — the agent uses only the standard library, so there is nothing to install. Run the tests with:

```bash
python3 -m unittest discover -s tests -v
```

## MCP server

Northpier also speaks MCP over stdio, so any MCP host can call it as a tool:

```bash
python3 -m northpier.mcp_server
```

Tools: `diligence`, `token_price`, `token_pools`, `top_holders`, `token_security`. Set `NORTHPIER_MOCK=1` to run every tool against the bundled fixtures.

## How CoinGecko API is used

CoinGecko data is the core of the product — every market figure in the memo comes from it, with the endpoint recorded next to the figure:

| What | Endpoint | Key needed |
|---|---|---|
| Coin identity, categories, market data | `GET /coins/{id}` | no |
| Ticker → coin id | `GET /search` | no |
| Current price | `GET /simple/price` | no |
| 30-day price history | `GET /coins/{id}/market_chart` | no |
| Same-category comparables | `GET /coins/markets?category={id}` + `GET /coins/categories/list` | no |
| Token pools, top holders | `GET /onchain/networks/solana/tokens/{mint}` (+ `/pools`) | **yes — Analyst plan** |

The onchain endpoints are key-gated: without a key the agent reports them as unavailable and scores those factors "unknown". Set `COINGECKO_API_KEY` (and `COINGECKO_API_KEY_TYPE=pro` for a Pro/Analyst key, `demo` otherwise) to unlock them. The Analyst key is human-pending (access form); until it arrives the `--mock` fixtures keep the demo deterministic. **Never commit an API key** — `.env.example` shows the shape, no real key is in this repo.

Attribution: price and market data via CoinGecko, attributed wherever shown.

## How Solana is used

Solana onchain data is the security half of the memo, fetched from public Solana JSON-RPC (`getTokenSupply`, `getAccountInfo` with `jsonParsed`):

- **Onchain supply** — cross-checked against CoinGecko's circulating supply; a mismatch is flagged.
- **Mint authority** — `null` means minting is revoked (no one can inflate supply); a live authority is a critical flag and caps the verdict at CAUTION.
- **Freeze authority** — `null` means no one can freeze holders' tokens.
- **Decimals** — from the mint account.

The token itself is a Solana SPL token (the mint address comes from CoinGecko's `platforms.solana`). Public RPC endpoints are flaky, so the client retries across endpoints and reports a failure honestly instead of substituting a value.

## The memo and the score

The memo has: identity, market (CoinGecko), Solana onchain (RPC), liquidity & holders (key-gated, honestly marked when unavailable), same-category comparables, a score breakdown with explicit thresholds, flags/gaps, and a sources table listing the endpoint and fetch time of every figure.

Score (all thresholds shown in the memo):

| Factor | Good | Bad |
|---|---|---|
| Mint authority revoked | +2 | −3 |
| Freeze authority revoked | +1 | −2 |
| Top-pool liquidity ≥ $1M | +2 | −2 (< $100k) |
| Top-10 holders < 30% | +2 | −2 (≥ 50%) |
| 24h volume / market cap ≥ 5% | +1 | −1 (< 1%) |
| 30d price change > −20% | +1 | −1 (< −50%) |

Verdict: ≥ 4 **PASS**, 0–3 **CAUTION**, < 0 **FAIL**. A live mint authority caps the verdict at CAUTION. Unknown factors score 0.

## Screenshots

1. `screenshots/01-cli-diligence.png` — the CLI producing a live memo.
2. `screenshots/02-memo-verdict.png` — the memo's verdict, score breakdown and sources.
3. `screenshots/03-mcp-tools.png` — the MCP server listing its tools and answering `token_security`.

## Demo script (3 minutes)

See `DEMO.md`. The short version: `diligence bonk` live, point at the verdict and the sources table, then `diligence bonk --mock` to show the deterministic fallback, then one MCP `tools/call` for `token_security`.

## Repo layout

```
northpier/            # the agent (stdlib only)
  coingecko.py        # CoinGecko client (free + key-gated onchain)
  solana_rpc.py       # Solana public JSON-RPC client
  diligence.py        # gather / score / render the grounded memo
  cli.py              # CLI: diligence, price, pools, holders
  mcp_server.py       # minimal MCP server over stdio
  fixtures/           # mock data (labelled MOCK; live mode never uses it)
tests/                # 25 unit tests (scoring, mock determinism, MCP)
run_output/           # recorded live + mock runs (this build)
screenshots/          # rendered screenshots of the runs
DEMO.md               # 3-minute demo script
MANIFEST.json         # file manifest with sha256
```

Built fresh for this hackathon (December 2026). No prior project, no pre-existing code.
