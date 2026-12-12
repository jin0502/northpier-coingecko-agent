"""Solana public JSON-RPC client. Stdlib only.

Best-effort: public endpoints are rate-limited and flaky, so the client
tries each endpoint in turn with a short timeout and returns None (with
the reason recorded) instead of raising, so a diligence run never dies
because one RPC call failed. A figure is only reported when the RPC
actually returned it.
"""

import json
import time
import urllib.error
import urllib.request

DEFAULT_ENDPOINTS = [
    "https://api.mainnet-beta.solana.com",
    "https://solana-rpc.publicnode.com",
    "https://rpc.ankr.com/solana",
]


class SolanaRpcClient:
    def __init__(self, endpoints=None, timeout=15):
        self.endpoints = endpoints or DEFAULT_ENDPOINTS
        self.timeout = timeout
        self.calls = []  # audit log: (method, endpoint, ok, fetched_at)

    def _rpc(self, method, params):
        payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
        last_err = None
        # Two passes: public RPCs are flaky/rate-limited, so retry the
        # primary endpoint once after a short pause before giving up.
        for attempt in range(2):
            for ep in self.endpoints:
                try:
                    req = urllib.request.Request(ep, data=payload,
                                                 headers={"Content-Type": "application/json"})
                    with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                        body = json.load(resp)
                    if body.get("error"):
                        last_err = body["error"].get("message", "rpc error")
                        self.calls.append((method, ep, False, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
                        continue
                    self.calls.append((method, ep, True, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
                    return body.get("result")
                except Exception as e:  # noqa: BLE001 - best-effort fallback
                    last_err = "%s: %s" % (type(e).__name__, str(e)[:80])
                    self.calls.append((method, ep, False, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
            if attempt == 0:
                time.sleep(3)
        return None, last_err

    def token_supply(self, mint):
        res = self._rpc("getTokenSupply", [mint])
        if isinstance(res, tuple):
            return None, res[1]
        if not res or not res.get("value"):
            return None, "no supply returned"
        v = res["value"]
        return {"amount": v["amount"], "decimals": v["decimals"],
                "ui_amount": v.get("uiAmount"), "ui_amount_string": v.get("uiAmountString")}, None

    def mint_account(self, mint):
        """Return mint authority / freeze authority / decimals, or (None, reason).

        An explicit null authority counts as revoked ONLY when the account
        parsed as a mint AND both authority keys are present in the RPC
        data. A missing key, or a non-mint parsed type, means the authority
        is unknown — never revoked — so return (None, reason) and let the
        caller record no authority figure (Pip Tier 2 audit
        RPC_AUTHORITY_MISSING_KEYS_AS_REVOKED).
        """
        res = self._rpc("getAccountInfo", [mint, {"encoding": "jsonParsed"}])
        if isinstance(res, tuple):
            return None, res[1]
        if not res or not res.get("value"):
            return None, "mint account not found"
        try:
            parsed = res["value"]["data"]["parsed"]
            info = parsed["info"]
        except (KeyError, TypeError, AttributeError):
            return None, "mint account not parseable"
        if not isinstance(parsed, dict) or not isinstance(info, dict):
            return None, "mint account not parseable"
        if parsed.get("type") != "mint":
            return None, "parsed type is not mint: %s" % parsed.get("type")
        if "mintAuthority" not in info or "freezeAuthority" not in info:
            return None, "mint authority keys missing from mint account"
        return {"decimals": info.get("decimals"),
                "mint_authority": info.get("mintAuthority"),
                "freeze_authority": info.get("freezeAuthority"),
                "is_initialized": info.get("isInitialized"),
                "supply": info.get("supply")}, None
