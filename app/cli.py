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
    sim.add_argument("--embedder", choices=["bge-large", "word", "titan"], default="bge-large",
                     help="bge-large: runs locally (default); word: crude offline stand-in; "
                          "titan: Amazon")  # fmt: skip
    sim.add_argument("--budget", type=float, default=DEFAULT_BUDGET,
                     help="stop when the dollars logged in the ledger reach this")  # fmt: skip
    sim.add_argument("--player-model", default=None,
                     help="model for the candidate (default: the interview model)")  # fmt: skip
    ev = sub.add_parser(
        "eval-embeddings", help="compare embedders on the labelled set in evals/embedding_set.yaml"
    )
    ev.add_argument("--embedder", nargs="+", default=["word"],
                    choices=["word", "bge-small", "bge-large", "titan"],
                    help="one or more; bge-* run locally; titan calls Amazon")  # fmt: skip
    ev.add_argument("--details", action="store_true", help="list the lines each one got wrong")
    args = parser.parse_args(argv)
    if args.command == "eval-embeddings":
        return asyncio.run(_eval_embeddings(args.embedder, details=args.details))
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


async def _eval_embeddings(kinds: list[str], *, details: bool) -> int:
    from app.embeddings.local import LOCAL_MODELS, LocalEmbedder
    from app.evals.embedding_eval import format_details, format_reports, run_eval, save_report
    from app.simulate.embed import build_embedder

    reports = []
    for kind in kinds:
        embedder = LocalEmbedder(LOCAL_MODELS[kind]) if kind in LOCAL_MODELS else (
            build_embedder(kind)[0])  # fmt: skip
        report = await run_eval(embedder, kind)
        save_report(report)
        reports.append(report)
    print(format_reports(reports))
    if details:
        for report in reports:
            print(format_details(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
