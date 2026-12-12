"""Northpier CLI: `python -m northpier diligence <ticker|coin-id>`.

Commands:
  diligence <query> [--mock] [--json] [--out FILE]
  price <coin-id> [--mock]
  pools <mint> [--mock]
  holders <mint> [--mock]
Exit code 0 on success, 1 on a data error, 2 on bad usage.
"""

import argparse
import json
import sys

from .coingecko import CoinGeckoClient, CoinGeckoError
from .diligence import gather, render_memo


def cmd_diligence(args):
    result = gather(args.query, mock=args.mock)
    if args.json:
        print(json.dumps(result, indent=2, default=str))
    else:
        print(render_memo(result))
    if args.out:
        with open(args.out, "w") as f:
            f.write(render_memo(result))
        print("memo written to %s" % args.out, file=sys.stderr)
    return 0


def cmd_price(args):
    cg = CoinGeckoClient()
    data = cg.simple_price([args.coin_id])
    print(json.dumps(data, indent=2))
    return 0


def cmd_pools(args):
    cg = CoinGeckoClient()
    if args.mock:
        from .diligence import _load_fixture
        print(json.dumps(_load_fixture("bonk_pools.json"), indent=2))
        return 0
    data = cg.onchain_token_pools("solana", args.mint)
    print(json.dumps(data, indent=2))
    return 0


def cmd_holders(args):
    cg = CoinGeckoClient()
    if args.mock:
        from .diligence import _load_fixture
        print(json.dumps(_load_fixture("bonk_holders.json"), indent=2))
        return 0
    data = cg.onchain_token("solana", args.mint)
    print(json.dumps(data, indent=2))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="northpier",
                                description="Northpier — grounded Solana token due-diligence agent")
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("diligence", help="due-diligence memo for a ticker or CoinGecko id")
    d.add_argument("query")
    d.add_argument("--mock", action="store_true", help="use bundled fixtures (deterministic demo)")
    d.add_argument("--json", action="store_true", help="print the raw result JSON")
    d.add_argument("--out", help="also write the memo to this file")
    d.set_defaults(func=cmd_diligence)

    pr = sub.add_parser("price", help="current price for a CoinGecko id")
    pr.add_argument("coin_id")
    pr.add_argument("--mock", action="store_true")
    pr.set_defaults(func=cmd_price)

    po = sub.add_parser("pools", help="onchain pools for a Solana mint (needs COINGECKO_API_KEY)")
    po.add_argument("mint")
    po.add_argument("--mock", action="store_true")
    po.set_defaults(func=cmd_pools)

    ho = sub.add_parser("holders", help="onchain token info for a Solana mint (needs COINGECKO_API_KEY)")
    ho.add_argument("mint")
    ho.add_argument("--mock", action="store_true")
    ho.set_defaults(func=cmd_holders)

    args = p.parse_args(argv)
    try:
        return args.func(args)
    except CoinGeckoError as e:
        print("northpier: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
