"""Command line tools. `python -m app.cli simulate <persona>` runs a simulated candidate."""

import argparse
import asyncio
import sys

from app.simulate.database import SimulationRefused
from app.simulate.runner import DEFAULT_BUDGET, BudgetExhausted, all_slugs, simulate


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sim = sub.add_parser("simulate", help="interview a simulated candidate and score the result")
    sim.add_argument("persona", nargs="?", help="a sheet name in tests/personas, such as injector")
    sim.add_argument("--all", action="store_true", help="run every persona, one after another")
    sim.add_argument("--embedder", choices=["word", "titan"], default="word",
                     help="word: offline and deterministic (default); titan: Amazon")  # fmt: skip
    sim.add_argument("--budget", type=float, default=DEFAULT_BUDGET,
                     help="stop when the dollars logged in the ledger reach this")  # fmt: skip
    sim.add_argument("--player-model", default=None,
                     help="model for the candidate (default: the interview model)")  # fmt: skip
    args = parser.parse_args(argv)
    if args.all == bool(args.persona):
        parser.error("give a persona name, or --all")
    slugs = all_slugs() if args.all else [args.persona]
    try:
        asyncio.run(
            simulate(slugs, embedder_kind=args.embedder, budget=args.budget,
                     player_model=args.player_model)  # fmt: skip
        )
    except (SimulationRefused, BudgetExhausted, LookupError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
