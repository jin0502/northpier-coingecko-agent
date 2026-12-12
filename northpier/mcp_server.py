"""Northpier MCP server (minimal, stdio, JSON-RPC 2.0).

Speaks MCP over stdin/stdout, one JSON object per line:
  initialize, notifications/initialized, tools/list, tools/call, ping.
Tools: diligence, token_price, token_pools, top_holders, token_security.
Set NORTHPIER_MOCK=1 to run every tool against bundled fixtures.
"""

import json
import os
import sys

from .coingecko import CoinGeckoClient, CoinGeckoError, resolve_coin_id
from .diligence import gather, render_memo

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "northpier", "version": "0.1.0"}

TOOLS = [
    {"name": "diligence", "description": "Due-diligence memo for a Solana token (ticker or CoinGecko id). Every figure cites its CoinGecko / Solana source.",
     "inputSchema": {"type": "object", "properties": {
         "query": {"type": "string", "description": "ticker, CoinGecko id, e.g. 'bonk'"},
         "mock": {"type": "boolean", "description": "use bundled fixtures instead of live data"}},
      "required": ["query"]}},
    {"name": "token_price", "description": "Current USD price + 24h change for a CoinGecko id.",
     "inputSchema": {"type": "object", "properties": {
         "coin_id": {"type": "string"}}, "required": ["coin_id"]}},
    {"name": "token_pools", "description": "Onchain pools for a Solana mint (needs COINGECKO_API_KEY; --mock fixtures otherwise).",
     "inputSchema": {"type": "object", "properties": {
         "mint": {"type": "string"},
         "mock": {"type": "boolean"}}, "required": ["mint"]}},
    {"name": "top_holders", "description": "Onchain token info incl. top-holder share for a Solana mint (needs COINGECKO_API_KEY).",
     "inputSchema": {"type": "object", "properties": {
         "mint": {"type": "string"},
         "mock": {"type": "boolean"}}, "required": ["mint"]}},
    {"name": "token_security", "description": "Solana mint/freeze authority + supply for a Solana mint (public Solana RPC).",
     "inputSchema": {"type": "object", "properties": {
         "mint": {"type": "string"}}, "required": ["mint"]}},
]


def _mock():
    return os.environ.get("NORTHPIER_MOCK") == "1"


def _text(content):
    return {"content": [{"type": "text", "text": content}]}


def _tool_call(name, args):
    mock = bool(args.get("mock")) or _mock()
    if name == "diligence":
        result = gather(args["query"], mock=mock)
        return _text(render_memo(result))
    if name == "token_price":
        cg = CoinGeckoClient()
        return _text(json.dumps(cg.simple_price([args["coin_id"]]), indent=2))
    if name == "token_pools":
        if mock:
            from .diligence import _load_fixture
            return _text(json.dumps(_load_fixture("bonk_pools.json"), indent=2))
        cg = CoinGeckoClient()
        return _text(json.dumps(cg.onchain_token_pools("solana", args["mint"]), indent=2))
    if name == "top_holders":
        if mock:
            from .diligence import _load_fixture
            return _text(json.dumps(_load_fixture("bonk_holders.json"), indent=2))
        cg = CoinGeckoClient()
        return _text(json.dumps(cg.onchain_token("solana", args["mint"]), indent=2))
    if name == "token_security":
        from .solana_rpc import SolanaRpcClient
        rpc = SolanaRpcClient()
        supply, err1 = rpc.token_supply(args["mint"])
        mint, err2 = rpc.mint_account(args["mint"])
        return _text(json.dumps({"supply": supply, "supply_error": err1,
                                 "mint": mint, "mint_error": err2}, indent=2))
    raise ValueError("unknown tool: %s" % name)


def handle(msg):
    method = msg.get("method")
    mid = msg.get("id")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO}}
    if method in ("notifications/initialized", "notifications/cancelled"):
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = msg.get("params", {})
        try:
            result = _tool_call(params["name"], params.get("arguments", {}))
            return {"jsonrpc": "2.0", "id": mid, "result": result}
        except (CoinGeckoError, ValueError, KeyError) as e:
            return {"jsonrpc": "2.0", "id": mid, "result": {
                "content": [{"type": "text", "text": "error: %s" % e}], "isError": True}}
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found: %s" % method}}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = handle(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
