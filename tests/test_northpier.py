"""Northpier tests — stdlib unittest, no external deps.

Run: python3 -m unittest discover -s tests -v
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import northpier.diligence as diligence
from northpier.diligence import gather, render_memo, score, supply_mismatch_flag, verdict_for
from northpier.mcp_server import handle
from northpier.solana_rpc import SolanaRpcClient


def _fig(value):
    return {"value": value, "source": "test", "fetched_at": "2026-12-09T00:00:00Z", "mode": "test"}


def _favorable_figures():
    """All non-authority factors favorable (Pip's offline repro setup)."""
    return {
        "top_pool": _fig({"liquidity_usd": "5000000"}),
        "top10_holders_pct": _fig(20.0),
        "market_cap_usd": _fig(100_000_000), "volume_24h_usd": _fig(10_000_000),
        "change_30d_pct": _fig(5.0),
    }


def _result(figs):
    total, breakdown = score(figs)
    return {"mode": "test", "generated_at": "2026-12-09T00:00:00Z", "figures": figs,
            "score": total, "verdict": verdict_for(total, figs),
            "breakdown": breakdown, "flags": []}


class TestMissingSecurityEvidence(unittest.TestCase):
    """Pip Tier 2 audit: missing RPC security data must never read as revoked
    and must never PASS (blocker missing_rpc_security_data_false_revoked_pass)."""

    def test_missing_authorities_cannot_pass(self):
        # Pip's repro: authorities missing, everything else favorable.
        figs = _favorable_figures()
        total, breakdown = score(figs)
        self.assertEqual(total, 2 + 2 + 1 + 1)  # 6, same as Pip's repro
        unknowns = {b["rule"] for b in breakdown if b["outcome"] == "unknown"}
        self.assertEqual(unknowns, {"mint_authority", "freeze_authority"})
        self.assertEqual(verdict_for(total, figs), "CAUTION")  # gated, never PASS

    def test_missing_freeze_only_cannot_pass(self):
        figs = _favorable_figures()
        figs["mint_authority"] = _fig(None)  # fetched: genuinely revoked
        total, _ = score(figs)
        self.assertEqual(verdict_for(total, figs), "CAUTION")  # freeze unknown gates

    def test_missing_mint_only_cannot_pass(self):
        figs = _favorable_figures()
        figs["freeze_authority"] = _fig(None)  # fetched: genuinely revoked
        total, _ = score(figs)
        self.assertEqual(verdict_for(total, figs), "CAUTION")  # mint unknown gates

    def test_present_null_authority_still_passes(self):
        # Figure present with null value = RPC evidence of revocation: still good.
        figs = _favorable_figures()
        figs["mint_authority"] = _fig(None)
        figs["freeze_authority"] = _fig(None)
        total, _ = score(figs)
        self.assertEqual(total, 2 + 1 + 2 + 2 + 1 + 1)
        self.assertEqual(verdict_for(total, figs), "PASS")

    def test_missing_authority_renders_unknown(self):
        memo = render_memo(_result(_favorable_figures()))
        self.assertIn("- Mint authority: unknown (no RPC data)", memo)
        self.assertIn("- Freeze authority: unknown (no RPC data)", memo)
        # The breakdown labels name the rules; the authority lines must not
        # present the missing data as revoked.
        self.assertNotIn("- Mint authority: revoked", memo)
        self.assertNotIn("- Freeze authority: revoked", memo)

    def test_present_null_authority_renders_revoked(self):
        figs = _favorable_figures()
        figs["mint_authority"] = _fig(None)
        figs["freeze_authority"] = _fig(None)
        memo = render_memo(_result(figs))
        self.assertIn("- Mint authority: revoked", memo)
        self.assertIn("- Freeze authority: revoked", memo)
        self.assertNotIn("unknown (no RPC data)", memo)

    def test_live_authority_renders_address(self):
        figs = _favorable_figures()
        figs["mint_authority"] = _fig("SomeAuthority11111111111111111111111111")
        figs["freeze_authority"] = _fig(None)
        memo = render_memo(_result(figs))
        self.assertIn("- Mint authority: SomeAuthority11111111111111111111111111", memo)
        self.assertIn("- Freeze authority: revoked", memo)

    def test_supply_mismatch_flag(self):
        self.assertIsNone(supply_mismatch_flag(100.0, 100.0))
        self.assertIsNone(supply_mismatch_flag(100.5, 100.0))  # within 1%
        self.assertIsNone(supply_mismatch_flag(None, 100.0))  # missing: unknown, not mismatch
        self.assertIsNone(supply_mismatch_flag(100.0, None))
        flag = supply_mismatch_flag(105.0, 100.0)
        self.assertIn("supply mismatch", flag)
        self.assertIn("5.0%", flag)

    def test_mock_fixtures_have_no_supply_mismatch(self):
        result = gather("bonk", mock=True)
        self.assertFalse([f for f in result["flags"] if "supply mismatch" in f])


class TestMintAccountAuthorityKeys(unittest.TestCase):
    """Pip Tier 2 reaudit (fix2): a missing authority key, or a non-mint
    parsed type, must read as unknown/unavailable — never as revoked
    (finding RPC_AUTHORITY_MISSING_KEYS_AS_REVOKED)."""

    def _client_with(self, parsed):
        client = SolanaRpcClient(endpoints=["https://example.invalid"])
        client._rpc = lambda method, params: {"value": {"data": {"parsed": parsed}}}
        return client

    @staticmethod
    def _mint_parsed(mint_authority=None, freeze_authority=None,
                     parsed_type="mint", drop=()):
        info = {"decimals": 5, "isInitialized": True, "supply": "1000"}
        if "mintAuthority" not in drop:
            info["mintAuthority"] = mint_authority
        if "freezeAuthority" not in drop:
            info["freezeAuthority"] = freeze_authority
        return {"info": info, "type": parsed_type}

    def test_missing_mint_authority_is_unavailable(self):
        info, err = self._client_with(
            self._mint_parsed(freeze_authority=None, drop=("mintAuthority",))
        ).mint_account("Mint11111111111111111111111111111111")
        self.assertIsNone(info)
        self.assertIn("missing", err)

    def test_missing_freeze_authority_is_unavailable(self):
        info, err = self._client_with(
            self._mint_parsed(mint_authority=None, drop=("freezeAuthority",))
        ).mint_account("Mint11111111111111111111111111111111")
        self.assertIsNone(info)
        self.assertIn("missing", err)

    def test_non_mint_parsed_type_is_unavailable(self):
        info, err = self._client_with(
            self._mint_parsed(parsed_type="account")
        ).mint_account("Mint11111111111111111111111111111111")
        self.assertIsNone(info)
        self.assertIn("not mint", err)

    def test_explicit_null_authorities_still_revoked(self):
        info, err = self._client_with(
            self._mint_parsed(mint_authority=None, freeze_authority=None)
        ).mint_account("Mint11111111111111111111111111111111")
        self.assertIsNone(err)
        self.assertIsNone(info["mint_authority"])
        self.assertIsNone(info["freeze_authority"])

    def test_live_authorities_returned(self):
        info, err = self._client_with(
            self._mint_parsed(mint_authority="Auth111", freeze_authority="Auth222")
        ).mint_account("Mint11111111111111111111111111111111")
        self.assertIsNone(err)
        self.assertEqual(info["mint_authority"], "Auth111")
        self.assertEqual(info["freeze_authority"], "Auth222")

    def test_mock_fixture_missing_mint_authority_is_unknown(self):
        # End-to-end through gather(mock=True) with a fixture mint that
        # lacks the mintAuthority key: no authority figure, verdict capped.
        real_load = diligence._load_fixture

        def patched(name):
            data = real_load(name)
            if name == "bonk_solana.json":
                data = dict(data)
                mint = dict(data["mint"])
                mint.pop("mintAuthority", None)
                data["mint"] = mint
            return data

        diligence._load_fixture = patched
        try:
            result = gather("bonk", mock=True)
        finally:
            diligence._load_fixture = real_load
        self.assertNotIn("mint_authority", result["figures"])
        self.assertNotIn("freeze_authority", result["figures"])
        self.assertEqual(result["verdict"], "CAUTION")
        memo = render_memo(result)
        self.assertIn("- Mint authority: unknown (no RPC data)", memo)
        self.assertNotIn("- Mint authority: revoked", memo)


class TestScoring(unittest.TestCase):
    def test_all_good_scores_high(self):
        figs = {
            "mint_authority": _fig(None), "freeze_authority": _fig(None),
            "top_pool": _fig({"liquidity_usd": "5000000"}),
            "top10_holders_pct": _fig(20.0),
            "market_cap_usd": _fig(100_000_000), "volume_24h_usd": _fig(10_000_000),
            "change_30d_pct": _fig(5.0),
        }
        total, breakdown = score(figs)
        self.assertEqual(total, 2 + 1 + 2 + 2 + 1 + 1)
        self.assertEqual(verdict_for(total, figs), "PASS")

    def test_live_mint_authority_caps_pass(self):
        figs = {
            "mint_authority": _fig("SomeAuthority11111111111111111111111111"),
            "freeze_authority": _fig(None),
            "top_pool": _fig({"liquidity_usd": "5000000"}),
            "top10_holders_pct": _fig(20.0),
            "market_cap_usd": _fig(100_000_000), "volume_24h_usd": _fig(10_000_000),
            "change_30d_pct": _fig(5.0),
        }
        total, _ = score(figs)
        self.assertEqual(verdict_for(total, figs), "CAUTION")  # capped, never PASS

    def test_all_bad_scores_negative(self):
        figs = {
            "mint_authority": _fig("Live11111111111111111111111111111111"),
            "freeze_authority": _fig("Live11111111111111111111111111111111"),
            "top_pool": _fig({"liquidity_usd": "50000"}),
            "top10_holders_pct": _fig(65.0),
            "market_cap_usd": _fig(100_000_000), "volume_24h_usd": _fig(100_000),
            "change_30d_pct": _fig(-60.0),
        }
        total, _ = score(figs)
        self.assertEqual(total, -3 - 2 - 2 - 2 - 1 - 1)
        self.assertEqual(verdict_for(total, figs), "FAIL")

    def test_unknown_figures_score_zero(self):
        figs = {"market_cap_usd": _fig(100_000_000), "volume_24h_usd": _fig(10_000_000),
                "change_30d_pct": _fig(0.0)}
        total, breakdown = score(figs)
        unknowns = [b for b in breakdown if b["outcome"] == "unknown"]
        self.assertEqual(len(unknowns), 4)  # mint, freeze, liquidity, holders
        self.assertTrue(all(b["points"] == 0 for b in unknowns))


class TestMockDiligence(unittest.TestCase):
    def test_mock_is_deterministic(self):
        r1 = gather("bonk", mock=True)
        r2 = gather("bonk", mock=True)
        self.assertEqual(r1["score"], r2["score"])
        self.assertEqual(r1["verdict"], r2["verdict"])
        self.assertEqual(r1["mode"], "mock")
        self.assertEqual(r1["figures"]["solana_mint"]["value"],
                         "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263")
        self.assertIsNone(r1["figures"]["mint_authority"]["value"])
        self.assertIsNone(r1["figures"]["freeze_authority"]["value"])

    def test_memo_cites_sources(self):
        result = gather("bonk", mock=True)
        memo = render_memo(result)
        self.assertIn("MOCK", memo)
        self.assertIn("Sources", memo)
        self.assertIn("solana_mint", memo)
        self.assertIn(result["verdict"], memo)
        # every figure key appears in the sources table
        for key in result["figures"]:
            self.assertIn(key, memo)


class TestMcp(unittest.TestCase):
    def test_initialize_and_list(self):
        resp = handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertEqual(resp["result"]["serverInfo"]["name"], "northpier")
        resp = handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = [t["name"] for t in resp["result"]["tools"]]
        self.assertEqual(names, ["diligence", "token_price", "token_pools", "top_holders", "token_security"])

    def test_diligence_tool_mock(self):
        resp = handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                       "params": {"name": "diligence", "arguments": {"query": "bonk", "mock": True}}})
        text = resp["result"]["content"][0]["text"]
        self.assertIn("MOCK", text)
        self.assertIn("Verdict", text)

    def test_unknown_method(self):
        resp = handle({"jsonrpc": "2.0", "id": 4, "method": "bogus/method"})
        self.assertEqual(resp["error"]["code"], -32601)

    def test_unknown_tool(self):
        resp = handle({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                       "params": {"name": "nope", "arguments": {}}})
        self.assertTrue(resp["result"]["isError"])


if __name__ == "__main__":
    unittest.main()
