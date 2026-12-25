"""Train a small policy, reload it and close the loop in one or all teaching tasks."""

import argparse
from pathlib import Path

from compare import load, summarize
from episodes import save_json
from toy import make, run
from train import main as train

TASKS = {"memory": "cue", "intercept": "intercept", "timing": "timing"}


def demo(out, recipes, start=10000, count=24, epochs=24):
    out.mkdir(parents=True, exist_ok=False)
    report = {}
    for recipe in recipes:
        root = out / recipe
        data = root / "data"
        model = root / "fit"
        results = root / "closed-loop.jsonl"
        make(data, TASKS[recipe], 48, 8)
        train(["--data", str(data), "--out", str(model), "--recipe", recipe, "--epochs", str(epochs)])
        run(model / "policy.pt", results, count, start)
        rows = load(results)
        report[recipe] = summarize(rows, rows)
    save_json(out / "synthetic-only.json", report)
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--recipe", choices=["all", *TASKS], default="all")
    cli.add_argument("--start", type=int, default=10000)
    cli.add_argument("--count", type=int, default=24)
    cli.add_argument("--epochs", type=int, default=24, help="memory branch only")
    options = cli.parse_args()
    demo(options.out, list(TASKS) if options.recipe == "all" else [options.recipe],
         options.start, options.count, options.epochs)
